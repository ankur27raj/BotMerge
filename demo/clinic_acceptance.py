"""Measure live owner and viewer acceptance in Chrome with synthetic clinic inputs."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

from botmerge.settings import gemini_key
from demo.run import endpoint
from demo.workspace import ROOT, platform, private_value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--port", type=int, default=18640)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue a previous private evaluator workspace on the same port",
    )
    parser.add_argument(
        "--replay-policy-cases",
        action="store_true",
        help="Replay only the combined and standalone document turns",
    )
    args = parser.parse_args()
    if not gemini_key():
        parser.exit(2, "Dedicated Gemini credential missing\n")
    if args.resume and not (args.data / "owner-password").is_file():
        parser.exit(2, "Missing private evaluator workspace")
    args.data.mkdir(mode=0o700, exist_ok=args.resume)
    password = private_value(args.data / "owner-password")
    with (
        patch.dict(
            os.environ,
            BOTMERGE_OWNER_PASSWORD=password,
            BOTMERGE_GEMINI_MODEL="gemini-3.5-flash-lite",
        ),
        platform(args.data, args.port, clinic=True) as (app, workspace),
        endpoint(app, args.port),
    ):
        with workspace.connect() as db:
            prior = db.execute("SELECT count(*) AS n FROM bm_inference").fetchone()["n"]
        try:
            process = subprocess.run(
                ["node", str(ROOT / "web/clinic-acceptance.mjs")],
                input=json.dumps(
                    {
                        "port": args.port,
                        "password": password,
                        "resume": args.resume,
                        "replayPolicyCases": args.replay_policy_cases,
                    }
                ),
                capture_output=True,
                check=False,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith("BOTMERGE_") or k == "BOTMERGE_CHROME_PATH"
                },
                text=True,
                timeout=360,
            )
            output, exit_code = process.stdout, process.returncode
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or b"").decode("utf-8", errors="replace")
            exit_code = 124
        browser = [json.loads(line) for line in output.splitlines() if line.endswith("}")]
        if exit_code == 124:
            browser.append({"stopped_at": "browser verification timeout"})
        with workspace.connect() as db:
            attempts = [
                r["receipt"]
                for r in db.execute(
                    "SELECT receipt FROM bm_inference ORDER BY created_at OFFSET %s", (prior,)
                )
            ]
            row = db.execute(
                "SELECT page,profile,published_revision,stage FROM bm_workspace"
            ).fetchone()
            sessions = db.execute("SELECT to_regclass('events') AS table_name").fetchone()
            count = (
                db.execute("SELECT count(distinct session_id) AS n FROM events").fetchone()["n"]
                if sessions["table_name"]
                else 0
            )
        report = {
            "mode": "live Gemini in Chrome",
            "browser": browser,
            "workspace_stage": row["stage"] if row else None,
            "published": bool(row and row["published_revision"]),
            "passages": len((row["page"] or {}).get("passages", [])) if row else 0,
            "journeys": len((row["profile"] or {}).get("journeys", [])) if row else 0,
            "adk_viewer_sessions_in_workspace": count,
            "prior_receipts": prior,
            "extracted_facts": len((row["profile"] or {}).get("facts", [])) if row else 0,
            "publication_cache_misses": workspace._published.cache_info().misses,
            "manifest_cache_misses": workspace.registry._manifests.cache_info().misses,
            "attempts": [
                {
                    k: r[k]
                    for k in ("stage", "model", "outcome", "latency_ms", "category", "http_status")
                    if k in r
                }
                | {"tokens": (r.get("usage") or {}).get("total_token_count")}
                for r in attempts
            ],
        }
        out = (
            args.data / f"measurements-{len(list(args.data.glob('measurements-*.json'))) + 1}.json"
        )
        out.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
        return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
