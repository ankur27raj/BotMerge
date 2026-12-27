"""Opt-in live first-exposure runner. No product code or prompts are modified."""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from botmerge.settings import gemini_key
from botmerge.transport import Origin
from botmerge.workspace import Site
from demo.run import endpoint
from demo.workspace import ROOT, platform, private_value
from fixtures.education.business import application


def verify(candidate=False):
    name = "phase2-candidate" if candidate else "phase2-freeze"
    manifest = json.loads((ROOT / f"evidence/{name}.json").read_text())
    labels = json.loads((ROOT / "eval/education-inputs.json").read_text())
    for path, digest in (manifest["sha256"] | labels).items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen input changed: {path}")
    return manifest


def observe(w):
    with w.connect() as db:
        row = db.execute(
            "SELECT page, profile, stage, published_revision FROM bm_workspace ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        receipts = [
            i["receipt"] for i in db.execute("SELECT receipt FROM bm_inference ORDER BY created_at")
        ]
        count = db.execute("SELECT coalesce(sum(attempts),0) AS n FROM bm_model_budget").fetchone()[
            "n"
        ]
        sessions = 0
        if db.execute("SELECT to_regclass('events') AS t").fetchone()["t"]:
            sessions = db.execute("SELECT count(distinct session_id) AS n FROM events").fetchone()[
                "n"
            ]
    return {
        "snapshot": row,
        "attempts": receipts,
        "reservations": count,
        "sessions": sessions,
        "publication_misses": w._published.cache_info().misses,
        "manifest_misses": w.registry._manifests.cache_info().misses,
    }


def run(data, port, resume, api_only, candidate=False, *, benchmark=None):
    manifest = benchmark.verify() if benchmark else verify(candidate)
    allowance = min(24, manifest.get("allowance", 24))
    if not gemini_key():
        raise SystemExit("Missing dedicated project credential")
    if resume and not (data / "owner-password").exists():
        raise SystemExit("Missing previous workspace")
    data.mkdir(mode=0o700, parents=True, exist_ok=bool(resume))
    marker = data / "engine-revision"
    if resume:
        prior_revision = (
            marker.read_text()
            if marker.exists()
            else json.loads((ROOT / "evidence/phase2-freeze.json").read_text())["commit"]
        )
        if prior_revision != manifest["commit"]:
            raise SystemExit("Refusing to mix engine revisions in a single workspace")
    else:
        marker.write_text(manifest["commit"])
    os.environ["BOTMERGE_GEMINI_MODEL"] = os.environ["BOTMERGE_MAPPING_MODEL"] = manifest["model"]
    os.environ.pop("BOTMERGE_OWNER_PASSWORD", None)
    password = private_value(data / "owner-password")
    base, site = f"http://127.0.0.1:{port}", f"http://localhost:{port + 3}"
    labels = (
        benchmark.labels()
        if benchmark
        else json.loads((ROOT / "eval/datasets/education-v1.json").read_text())
    )
    host = f"http://localhost:{port + 4}"
    portal = FastAPI(openapi_url=None)
    installed = data / "portal.html"

    @portal.get("/", response_class=HTMLResponse)
    def home():
        script = installed.read_text() if installed.is_file() else ""
        return f"<html><body><h1>Course directory</h1>{script}</body></html>"

    intro = {
        "portal": host if api_only else None,
        "password": password,
        "base": base,
        "site": site,
        "resume": resume,
        "questions": [
            r[:2]
            for r in labels["cases"]
            if (not api_only or (r[0][0] in "cw" and r[2] != "static"))
        ],
        "permissions": {k: v for k, v in labels["operations"].items() if v},
    }
    business = benchmark.application if benchmark else application
    db_path = data / "directory.db"
    calls: list[dict] = []
    events: list[dict] = []
    output = data / f"run-{1 + len(list(data.glob('run-*.json')))}.json"
    errors: list[str] = []

    def diagnostic(frame, event, arg):
        # Only record the location and type of a rejected step, never model text.
        if frame.f_code.co_name in {
            "_step",
            "understand",
            "map_candidates",
        } and frame.f_globals.get("__name__") in {"botmerge.inference", "botmerge.workspace"}:
            if event == "exception":
                errors.append(f"{frame.f_code.co_name}:{frame.f_lineno}:{arg[0].__name__}")
                if frame.f_code.co_name == "understand" and str(arg[1]) == "Unverified policy link":
                    fact = frame.f_locals.get("fact")
                    profile = frame.f_locals.get("profile")
                    if fact and profile:
                        kinds = [f.kind for f in profile.facts]
                        errors.append(f"{fact.kind} points to {fact.rule} among {kinds}")
            return diagnostic
        return None

    if resume or benchmark:
        threading.settrace(diagnostic)
    with (
        platform(data, port) as (app, w),
        endpoint(business(db_path, base, calls), port + 3),
        endpoint(portal, port + 4),
    ):
        # Same isolated local transport registration as the development businesses.
        w.sites[site] = Site(Origin(site, True), {})
        w.sites[host] = Site(Origin(host, True), {})
        prior = observe(w)["reservations"]
        if benchmark:
            # Limit every provider attempt, including retries inside one UI step.
            benchmark.limit(w, prior, allowance)
        if prior >= allowance:
            raise SystemExit("Evaluation allowance spent")
        with (
            endpoint(app, port),
            subprocess.Popen(
                ["node", str(ROOT / "eval/education.mjs")],
                text=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith("BOTMERGE_") or k == "BOTMERGE_CHROME_PATH"
                },
            ) as proc,
        ):
            assert proc.stdin and proc.stdout
            print(json.dumps(intro), file=proc.stdin, flush=True)
            cursor = 0
            last = 0.0
            try:
                for line in proc.stdout:
                    e = json.loads(line)
                    state = observe(w)
                    e["n"] = state["reservations"]
                    kind = e["event"]
                    ok = (e["n"] < allowance or kind in {"turn", "done"}) and not any(
                        a.get("http_status") in (400, 401, 403, 429)
                        for a in state["attempts"][prior:]
                    )
                    if kind == "install":
                        snippet = e.pop("snippet")
                        if (
                            not snippet.startswith(f'<script defer src="{base}/embed.js"')
                            or "invite" in snippet
                        ):
                            raise ValueError("Unexpected embed markup")
                        installed.write_text(snippet)
                    if kind == "before":
                        cursor = len(calls)
                        if e["id"] == labels["update"]["before"] and ok:
                            change = labels["update"]
                            with closing(sqlite3.connect(db_path)) as db, db:
                                if benchmark and benchmark.update:
                                    e["changed_rows"] = benchmark.update(db, change)
                                else:
                                    e["changed_rows"] = db.execute(
                                        "UPDATE cohorts SET places=? WHERE id=? AND places=?",
                                        (change["new"], change["cohort"], change["old"]),
                                    ).rowcount
                        time.sleep(max(0.0, 8.2 - (time.monotonic() - last)))
                        last = time.monotonic()
                    if kind == "turn":
                        e["calls"] = calls[cursor:]
                    events.append(e)
                    output.write_text(
                        json.dumps(
                            {
                                "engine": manifest["commit"],
                                "events": events,
                                "upstream": calls,
                                "prior": prior,
                                "diagnostics": errors,
                                **state,
                            },
                            indent=2,
                        )
                    )
                    print(
                        output.name,
                        kind,
                        e.get("id", e.get("stage", "")),
                        e.get("status", ""),
                        e.get("kind", ""),
                        e["n"],
                        [
                            a.get("http_status")
                            for a in state["attempts"][prior:]
                            if a.get("http_status")
                        ],
                        flush=True,
                    )
                    if kind == "stopped":
                        break
                    print(json.dumps({"ok": ok}), file=proc.stdin, flush=True)
                return proc.wait(timeout=12)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                threading.settrace(None)
                benchmark.verify() if benchmark else verify(candidate)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true", required=True)
    p.add_argument("--port", type=int, default=18680)
    p.add_argument("--data", required=True, type=Path)
    p.add_argument("--resume", choices=["basic", "import", "mapping", "connected", "warm", "api"])
    p.add_argument("--api-only", action="store_true", help="Separate diagnostic with contract only")
    p.add_argument(
        "--candidate", action="store_true", help="Use separately pinned remediation build"
    )
    args = p.parse_args()
    root = args.data.resolve()
    if not root.is_relative_to(ROOT / ".evidence-raw"):
        p.error("Use a private subdirectory of .evidence-raw")
    if args.resume == "api" and not args.api_only:
        p.error("Use --api-only with --resume api")
    raise SystemExit(run(root, args.port, args.resume, args.api_only, args.candidate))
