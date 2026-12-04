"""Score three retrieval strategies on a fixed synthetic non-held-out dataset."""

import argparse
import hashlib
import json
import math
import resource
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import pgserver
import psycopg
from google.genai import types

from botmerge.discovery import Page
from botmerge.inference import Gemini
from botmerge.knowledge import index_passages, relevant


def evaluate(dataset, embeddings=False):
    raw = dataset.read_bytes()
    data = json.loads(raw)
    passages, cases = data["passages"], data["cases"]
    digest = hashlib.sha256(raw).hexdigest()
    page = Page("Fixture", tuple(passages), "", digest, index=index_passages(passages))
    report: dict = {
        "dataset_sha256": digest,
        "passages": len(passages),
        "queries": len(cases),
        "embedding_calls": 0,
        "rankings": {},
    }

    def score(name, ranks, elapsed):
        report["rankings"][name] = {
            "top1": sum(r[:1] == [label] for r, (_, label) in zip(ranks, cases, strict=True)),
            "recall_at_3": sum(label in r[:3] for r, (_, label) in zip(ranks, cases, strict=True)),
            "total_ms": round(elapsed * 1000, 2),
        }

    t = perf_counter()
    lexical = [relevant(page, q) for q, _ in cases]
    score("published_index", lexical, perf_counter() - t)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-fts-") as tmp:
        pg = pgserver.get_server(Path(tmp) / "pg")
        try:
            with psycopg.connect(pg.get_uri()) as db:
                db.execute("create temp table doc (id int, terms tsvector)")
                for i, p in enumerate(passages):
                    db.execute("insert into doc values(%s,to_tsvector('english',%s))", (i, p))
                ranks = []
                t = perf_counter()
                for q, _ in cases:
                    rows = db.execute(
                        """with q as (select to_tsquery('english',string_agg(quote_literal(term),' | ')) as query
                        from unnest(tsvector_to_array(to_tsvector('english',%s))) term)
                        select id from doc,q where terms @@ query order by ts_rank(terms,query) desc,id limit 3""",
                        (q,),
                    )
                    ranks.append([r[0] for r in rows])
                score("postgres_english", ranks, perf_counter() - t)
        finally:
            pg.cleanup()
    if embeddings:
        model = Gemini()
        try:
            texts = [*passages, *(q for q, _ in cases)]
            t = perf_counter()
            report.update(embedding_calls=1, embedding_model="gemini-embedding-2")
            response = model.client.models.embed_content(
                model=report["embedding_model"],
                contents=[types.Content(parts=[types.Part.from_text(text=s)]) for s in texts],
                config=types.EmbedContentConfig(output_dimensionality=768),
            )
            vectors = [e.values for e in response.embeddings or [] if e.values]
            if len(vectors) != len(texts) or any(not v for v in vectors):
                raise ValueError("Embedding cardinality")
            report["embedding_ms"] = round((perf_counter() - t) * 1000)
            stats = [e.statistics for e in response.embeddings or []]
            report["embedding_tokens"] = (
                sum(stat.token_count or 0 for stat in stats if stat) if all(stats) else None
            )
            for i, vector in enumerate(vectors):
                norm = math.sqrt(sum(x * x for x in vector))
                vectors[i] = [x / norm for x in vector]
            t = perf_counter()
            semantic = [
                sorted(
                    range(len(passages)),
                    key=lambda i: -sum(a * b for a, b in zip(vectors[i], query, strict=True)),
                )
                for query in vectors[len(passages) :]
            ]
            score("embedding", semantic, perf_counter() - t)
            t = perf_counter()
            hybrid = []
            for fts, ordering in zip(ranks, semantic, strict=True):
                weights = {i: 1 / (60 + r + 1) for r, i in enumerate(ordering)}
                for r, i in enumerate(fts):
                    weights[i] += 1 / (60 + r + 1)
                hybrid.append(sorted(weights, key=lambda i: -weights[i]))
            score("hybrid", hybrid, perf_counter() - t)
        except Exception as exc:  # noqa: BLE001 -- retain only the redacted provider status
            report["embedding_error"] = type(exc).__name__
            report["embedding_status"] = getattr(exc, "code", None)
        finally:
            model.close()
    report["process_peak_mib"] = round(
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        / (1048576 if sys.platform == "darwin" else 1024),
        1,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embeddings", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            evaluate(
                Path(__file__).resolve().parents[1] / "eval/datasets/retrieval-commerce.json",
                args.embeddings,
            ),
            indent=2,
        )
    )
