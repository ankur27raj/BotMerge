"""Cold/warm and concurrent release checks using the actual widget and published commerce fixture."""

import argparse
import asyncio
import base64
import hashlib
import json
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Event, Lock
from time import perf_counter, sleep
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
from google.adk.models import Gemini as AdkModel
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from botmerge.discovery import words
from botmerge.policy import Scope
from botmerge.settings import gemini_key
from demo.run import endpoint
from demo.workspace import ROOT, platform


def simulated(packet):
    """Script synthetic configuration/selection only. All retrieval, dispatch and release are real."""
    if "passages" in packet:
        i = next(i for i, p in enumerate(packet["passages"]) if "catalog products" in p)
        return [
            types.Part.from_text(
                text=json.dumps(
                    {
                        "facts": [],
                        "journeys": [
                            {
                                "task": "Count catalog products",
                                "passage": i,
                                "quote": packet["passages"][i],
                            }
                        ],
                        "gaps": [],
                    }
                )
            )
        ]
    if "operations" in packet:
        ops = [
            {
                "path": op["path"],
                "status": "clarify" if op["needs_owner_evidence"] else "candidate",
                "reason": "Which public task does this support?"
                if op["needs_owner_evidence"]
                else "Catalog count",
                "fields": [] if op["needs_owner_evidence"] else ["products"],
                "journey": 0,
            }
            for op in packet["operations"]
        ]
        return [types.Part.from_text(text=json.dumps({"operations": ops}))]
    terms = set(packet["terms_in_order"])
    parts = []
    if "catalog" in terms:
        parts.append(types.Part.from_function_call(name="catalog_snapshot", args={}))
    if packet["evidence"]:
        # Rank with the actual supplied evidence, ignoring the fixture's catalog query clause.
        clause = terms - {"catalog", "products"}
        best = max(packet["evidence"], key=lambda e: len(words(e["text"]) & clause))
        if len(words(best["text"]) & clause) >= 2 or "invoices" in terms:
            parts.append(
                types.Part.from_function_call(
                    name="cite", args={"passage": best["id"], "quote": best["text"]}
                )
            )
    return parts or [types.Part.from_text(text="Insufficient evidence.")]


def evaluate(root, port, live=False, *, exercise_rate_window=True):
    dataset = (ROOT / "eval/datasets/release-commerce.json").read_bytes()
    labels = json.loads(dataset)
    cases = {c["id"]: c for c in labels["cases"]}
    report: dict = {
        "dataset_sha256": hashlib.sha256(dataset).hexdigest(),
        "mode": "live" if live else "scripted ADK",
        "cases": [],
        "session_ms": [],
        "model_packets": [],
    }
    real = AdkModel.generate_content_async

    async def observed(model, llm_request, stream=False):
        packet = json.loads(llm_request.contents[-1].parts[0].text)
        if "evidence" in packet:
            report["model_packets"].append(
                {
                    "passages": len(packet["evidence"]),
                    "passage_characters": sum(len(e["text"]) for e in packet["evidence"]),
                    "input_messages": len(llm_request.contents),
                }
            )
        if live:
            async for response in real(model, llm_request, stream=stream):
                yield response
        else:
            yield LlmResponse(content=types.Content(role="model", parts=simulated(packet)))

    if live and not gemini_key():
        raise RuntimeError("Dedicated Gemini credential missing")
    password = secrets.token_urlsafe()
    with ExitStack() as stack:
        settings = {"BOTMERGE_OWNER_PASSWORD": password}
        if not live:
            settings["BOTMERGE_GEMINI_API_KEY"] = "unused-local-double"
        stack.enter_context(patch.dict(os.environ, settings))
        stack.enter_context(patch.object(AdkModel, "generate_content_async", observed))
        app, w = stack.enter_context(platform(root, port, start_worker=False))
        stack.enter_context(endpoint(app, port))
        base = f"http://127.0.0.1:{port}"
        client = stack.enter_context(
            httpx.Client(base_url=base, headers={"origin": base}, trust_env=False, timeout=45)
        )

        def post(path, body, token=None):
            return client.post(
                path, json=body, headers={"Authorization": "Bearer " + token} if token else {}
            )

        post("/v1/login", {"password": password}).raise_for_status()
        account = client.get("/v1/me").json()
        website = account["sites"][0]["url"]
        bot = post(
            "/v1/bots",
            {
                "name": "Release sample",
                "website": website,
                "authorized": True,
                "sources": ["catalog"],
                "documents": [
                    {"name": name, "content": base64.b64encode("\n".join(lines).encode()).decode()}
                    for name, lines in labels["documents"].items()
                ],
            },
        ).json()
        path = "/v1/bots/" + bot["id"]
        scope = Scope(UUID(account["tenant"]), UUID(bot["id"]))

        def receipts():
            with w.connect() as db:
                return [
                    r["receipt"]
                    for r in db.execute(
                        "select receipt from bm_inference where tenant=%s and bot=%s order by created_at",
                        (scope.tenant, scope.bot),
                    )
                ]

        def save():
            report["attempts"] = [
                {
                    "stage": r["stage"],
                    "outcome": r["outcome"],
                    "latency_ms": r["latency_ms"],
                    "tokens": (r["usage"] or {}).get("total_token_count"),
                }
                for r in receipts()
            ]
            (root / "release-measurements.json").write_text(json.dumps(report, indent=2) + "\n")

        stack.callback(save)
        for _ in range(3):
            w.work_one()
        bot = client.get(path).json()
        if bot["stage"] != "review":
            raise RuntimeError("Onboarding stopped at " + bot["stage"])
        for proposal in bot["proposals"]:
            if proposal["status"] == "candidate":
                bot = post(
                    path + "/decisions",
                    {
                        "revision": bot["revision"],
                        "id": proposal["id"],
                        "decision": "approved",
                        "attest": True,
                    },
                ).json()
        bot = post(path + "/publish", {"revision": bot["revision"]}).json()
        assert bot["published"]
        widget = "/v1/widget/" + bot["id"]

        def admit():
            fragment = urlsplit(client.get(path).json()["host_url"]).fragment
            start = perf_counter()
            token = post(
                widget + "/sessions", {"invite": parse_qs(fragment)["bm-invite"][0]}
            ).json()["token"]
            report["session_ms"].append(round((perf_counter() - start) * 1000, 2))
            return token

        def ask(label, token, phase):
            case = cases[label]
            start = perf_counter()
            response = post(widget + "/messages", {"question": case["question"]}, token)
            elapsed = round((perf_counter() - start) * 1000, 2)
            body = response.json()
            cited = body.get("citations", [])
            passed = (
                response.is_success
                and body.get("kind") == case["kind"]
                and all(v in body["answer"].lower() for v in case["requires"])
            )
            if label == "combined":
                passed = (
                    passed
                    and any(
                        p["kind"] == "live" and "catalog_snapshot" in p["citations"]
                        for p in body.get("parts", [])
                    )
                    and any(
                        p["kind"] == "knowledge"
                        and any(c.startswith("Document") for c in p["citations"])
                        for p in body.get("parts", [])
                    )
                )
            if label in ("conflict", "qualitative"):
                passed = passed and len(set(cited)) == 2
            return {
                "case": label,
                "phase": phase,
                "status": response.status_code,
                "kind": body.get("kind"),
                "passed": passed,
                "citations": len(cited),
                "ms": elapsed,
            }

        for function in (
            "botmerge.knowledge.ingest",
            "botmerge.knowledge.index_passages",
            "botmerge.workspace.map_candidates",
            "botmerge.workspace.understand",
        ):
            stack.enter_context(
                patch(function, side_effect=AssertionError("Onboarding work repeated during chat"))
            )
        before_admission = len(receipts())
        cold = admit()
        report["admission_model_calls"] = len(receipts()) - before_admission
        report["cases"].append(ask("combined", cold, "cold first"))
        bundle = w.publication(scope)
        assert w.runtime is not None
        shared = w.runtime.bots.get(scope)
        report["published_passages"] = len(bundle["page"].passages)
        report["cases"].append(ask("exception", cold, "cold subsequent"))
        warm = admit()
        for key, phase in (
            ("combined", "warm first"),
            ("known", "warm subsequent"),
            ("conflict", "warm subsequent"),
            ("unsupported", "warm subsequent"),
            ("qualitative", "warm subsequent"),
        ):
            if key == "qualitative" and not exercise_rate_window:
                continue
            report["cases"].append(ask(key, warm, phase))
        report["same_context"] = w.publication(scope) is bundle
        report["same_toolset"] = bool(shared and w.runtime.bots.get(scope) is shared)
        report["context_cache_misses"] = w._published.cache_info().misses
        report["manifest_cache_misses"] = w.registry._manifests.cache_info().misses
        report["adk_sessions"] = 0
        with w.connect() as db:
            report["adk_sessions"] = db.execute(
                "SELECT count(distinct session_id) AS n FROM events"
            ).fetchone()["n"]
        if not live and exercise_rate_window:
            post(widget + "/messages", {"question": "hello"}, cold).raise_for_status()
            limited = post(widget + "/messages", {"question": "hello"}, cold)
            assert limited.status_code == 429
            retry = int(limited.headers["Retry-After"])
            report["rate_limit"] = {"http": limited.status_code, "retry_after_seconds": retry}
            sleep(retry)
        if not live:
            # Hold both authorized results immediately before the guarded writer. Only one depends on the grant.
            arrived, release = Event(), Event()
            held = []
            lock = Lock()
            actual = w.runtime.answer

            async def hold(*args, **kwargs):
                result = await actual(*args, **kwargs)
                with lock:
                    held.append(result)
                    if len(held) == 2:
                        arrived.set()
                if not await asyncio.to_thread(release.wait, 10):
                    raise RuntimeError("Concurrent turn barrier expired")
                return result

            with patch.object(w.runtime, "answer", hold), ThreadPoolExecutor(max_workers=2) as pool:
                live_turn = pool.submit(ask, "combined", cold, "in flight")
                static_turn = pool.submit(ask, "known", warm, "in flight")
                try:
                    assert arrived.wait(12)
                    tool = next(t for t in bot["active_tools"] if t["name"] == "catalog_snapshot")
                    post(
                        path + "/withdraw", {"id": tool["id"], "revision": bot["revision"]}
                    ).raise_for_status()
                finally:
                    release.set()
                live_case, static_case = live_turn.result(), static_turn.result()
                report["inflight"] = {
                    "combined_status": live_case["status"],
                    "combined_citations": live_case["citations"],
                    "independent_static_ok": static_case["passed"],
                }
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--port", type=int, default=18480)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    args.data.mkdir(mode=0o700, exist_ok=False)
    result = evaluate(args.data, args.port, args.live)
    print(json.dumps(result, indent=2))
    concurrent = result.get("inflight", {})
    passed = (
        all(c["passed"] for c in result["cases"])
        and result["same_context"]
        and result["same_toolset"]
        and result["admission_model_calls"] == 0
        and (
            args.live
            or concurrent
            == {"combined_status": 409, "combined_citations": 0, "independent_static_ok": True}
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
