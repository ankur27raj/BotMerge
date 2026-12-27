"""Offline scorer for the locked synthetic cohort cases. Prints only redacted measurements."""

import argparse
import json
import math
import re
from dataclasses import replace
from pathlib import Path
from statistics import median

from botmerge.discovery import Page
from botmerge.knowledge import conflicting_claims, knowledge_selection
from demo.education_check import verify
from demo.workspace import ROOT


def contains(text, terms):
    return all(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", text, re.IGNORECASE) for t in terms)


def retrieval(snapshot, labels):
    """Isolate lexical retrieval even when the profiling step did not publish."""
    page = Page(**snapshot["page"])
    if not snapshot["profile"]:
        page = replace(page, conflicts=conflicting_claims(page.passages, page.citations))
    base = page.url.rstrip("/")
    result = {}
    for key, q, mode, values, path, _ in labels["cases"]:
        if not path:
            continue
        indices, conflicts = knowledge_selection(page, q)
        hit = (
            set(conflicts) == {base + p for p in labels["conflict"]}
            if path == "conflict"
            else any(
                page.citations[i] == base + path
                and contains(page.passages[i], values[-1:] if mode == "combined" else values)
                for i in indices
            )
        )
        result[key] = {"positions": indices, "conflict_sources": len(conflicts), "hit": hit}
    return result


def score_turn(e, case, site):
    _, _, kind, values, path, request = case
    actual = e.get("answer", "")
    cited = e.get("citations", [])
    calls = e["calls"]
    checks = {
        "visible": e["status"] == 200 and e["visible"],
        "mode": e.get("kind") == kind,
        "values": contains(actual, values),
        "dispatch": calls == ([{"request": request, "status": 200}] if request else []),
        "private_filtered": "faculty-only-canary" not in str(e) and "internal_note" not in str(e),
    }
    if path and path != "conflict":
        checks["website"] = site + path in cited
    if path == "conflict" and cited:
        checks["conflict"] = set(cited) == {site + "/bulletin", site + "/funding"}
    if request:
        live = [p for p in e.get("parts", []) if p["kind"] == "live"]
        checks["api"] = (
            len(live) == 1
            and site in live[0]["citations"]
            and len(live[0]["citations"]) == 3
            and live[0]["citations"][0].endswith(
                "_timetable" if request.endswith("/schedule") else "_vacancies"
            )
            and live[0]["citations"][1] == "Northline course directory"
            and contains(live[0]["text"], values[:1])
        )
        if request.endswith("/schedule"):
            checks["focused"] = not contains(actual, ["intake date", "delivery mode"])
    return [k for k, v in checks.items() if not v]


def score(data, port=18680, candidate=False, *, benchmark=None):
    manifest = benchmark.verify() if benchmark else verify(candidate)
    labels = (
        benchmark.labels()
        if benchmark
        else json.loads((ROOT / "eval/datasets/education-v1.json").read_text())
    )
    by_id = {row[0]: row for row in labels["cases"]}
    results = []
    for file in sorted(data.glob("run-*.json"), key=lambda p: int(p.stem.split("-")[-1])):
        record = json.loads(file.read_text())
        if (candidate or benchmark or "engine" in record) and record.get("engine") != manifest[
            "commit"
        ]:
            raise ValueError("Unexpected engine revision")
        snapshot = record["snapshot"]
        if not snapshot:
            continue
        web = bool(snapshot["page"] and snapshot["page"]["url"])
        events = record["events"]
        turns = [e for e in events if e["event"] == "turn"]
        site = f"http://localhost:{port + 3}"
        review: dict = next(
            (e for e in events if e["event"] == "review" and e["stage"] == "mapping"), {}
        )
        props = {p["method"] + " " + p["path"]: p for p in review.get("proposals", [])}
        attempts = record["attempts"][record["prior"] :]
        out = {
            "run": file.stem,
            "input": "website" if web else "contract only",
            "stage": snapshot["stage"],
            "passages": len((snapshot["page"] or {}).get("passages", [])),
            "diagnostics": record.get("diagnostics", []),
            "review_events": [
                {k: v for k, v in e.items() if k != "proposals"}
                for e in events
                if e["event"] in {"failure", "published", "decision", "review", "stopped"}
            ],
            "unattempted": [key for key in by_id if key not in {e["id"] for e in turns}],
            "fixture_updates": sum(e.get("changed_rows", 0) for e in events),
            "first_read_ms": next((e["source_elapsed_ms"] for e in turns if e["calls"]), None),
            "usage": [
                [
                    a["stage"],
                    a["outcome"],
                    a.get("http_status"),
                    a.get("category"),
                    a["latency_ms"],
                    *[
                        (a.get("usage") or {}).get(k + "_token_count")
                        for k in ["prompt", "candidates", "thoughts", "total"]
                    ],
                ]
                for a in attempts
            ],
            "tokens_reported": sum(
                (a["usage"] or {}).get("total_token_count", 0) for a in attempts
            ),
            "admissions": [
                [e["group"], e["session_ms"], e["open_ms"], e["owner_status"]]
                for e in events
                if e["event"] == "admission"
            ],
            "upstream_count": len(record["upstream"]),
            "cache_misses": [record["publication_misses"], record["manifest_misses"]],
            "sessions": record["sessions"],
        }
        if benchmark:
            out["retry_attempts"] = [
                record["prior"] + n for n, r in enumerate(attempts, 1) if r.get("attempt", 1) > 1
            ]
        if candidate or benchmark:
            out["plan_events"] = [
                {"attempt": record["prior"] + i, "status": a["plan_status"]}
                for i, a in enumerate(attempts, 1)
                if "plan_status" in a
            ]
            if profile := snapshot.get("profile"):
                out["profile_counts"] = {
                    name: len(profile.get(name, []))
                    for name in ("facts", "terminology", "journeys", "gaps")
                }
                out["linked_qualifications"] = sum(f.get("rule", -1) >= 0 for f in profile["facts"])
        if web and snapshot["page"]:
            out["retrieval"] = retrieval(snapshot, labels)
            if snapshot["profile"]:
                page = Page(**snapshot["page"])
                facts = snapshot["profile"]["facts"]
                out["covered_facts"] = [
                    i
                    for i, (url, *terms) in enumerate(labels["facts"])
                    if any(
                        page.citations[f["passage"]] == site + url
                        and f["quote"] in page.passages[f["passage"]]
                        and contains(f["quote"], terms)
                        for f in facts
                    )
                ]
                out["invented_gaps"] = [g for g in labels["gaps"] if g in str(facts).lower()]
        if props:
            out["operations"] = {
                key: {"status": p["status"], "fields": p["fields"], "inputs": p["inputs"]}
                for key, p in props.items()
            }
            out["precise_dispositions"] = sum(
                k in props
                and props[k]["status"] == ("candidate" if fields else "excluded")
                and set(fields) == set(props[k]["fields"])
                for k, fields in labels["operations"].items()
            )
        out["turns"] = []
        for e in turns:
            check = benchmark.check if benchmark else score_turn
            failures = check(e, by_id[e["id"]], site)
            out["turns"].append(
                [
                    e["id"],
                    e["status"],
                    e.get("kind"),
                    e["ms"],
                    e["render_ms"],
                    len(e["calls"]),
                    failures,
                ]
            )
        out["completed"] = sum(not row[-1] for row in out["turns"])
        times = sorted(e["ms"] for e in turns if e["status"] == 200)
        if times:
            out["median_p95_ms"] = [median(times), times[math.ceil(0.95 * len(times)) - 1]]
        results.append(out)
    return {
        "model": manifest["model"],
        "frozen": manifest["commit"],
        "dataset": labels["id"],
        "usage_columns": [
            "stage",
            "outcome",
            "provider_http_error",
            "category",
            "ms",
            "prompt",
            "output",
            "thoughts",
            "total",
        ],
        "turn_columns": [
            "id",
            "http",
            "mode",
            "ms",
            "render_ms",
            "upstream_calls",
            "failed_checks",
        ],
        "admission_columns": ["group", "session_ms", "host_to_widget_ms", "owner_api_http"],
        "runs": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--port", type=int, default=18680)
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    print(json.dumps(score(args.data, args.port, args.candidate), indent=2))
