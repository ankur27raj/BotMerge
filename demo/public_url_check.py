"""Opt-in live local UI acceptance. Read the gateway result without modifying requests or answers."""

import argparse
import json
import os
import re
import subprocess
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from botmerge import mcp_runtime
from botmerge.settings import gemini_key
from demo.education_check import observe
from demo.priority_check import Benchmark
from demo.run import endpoint
from demo.workspace import ROOT, platform, private_value

WEATHER = "https://api.open-meteo.com"
FX = "https://api.frankfurter.dev"
CASES: dict[str, tuple[str, str, str, dict[str, list[str]], list[tuple]]] = {
    "weather": (
        WEATHER,
        WEATHER + "/v1/forecast",
        "https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml",
        {"/v1/forecast": ["elevation", "current.temperature_2m", "current.relative_humidity_2m"]},
        [
            (
                "What is the current temperature at latitude 28.61 and longitude 77.20?",
                (28.61, 77.2),
                "current.temperature_2m",
            ),
            ("What is the relative humidity there?", (28.61, 77.2), "current.relative_humidity_2m"),
            (
                "What is the elevation at latitude 52.52 and longitude 13.41?",
                (52.52, 13.41),
                "elevation",
            ),
            ("What about latitude 39.74 and longitude -104.99?", (39.74, -104.99), "elevation"),
        ],
    ),
    "countries": (
        "https://nagerholidays.com",
        "https://nagerholidays.com",
        "https://nagerholidays.com/openapi/community-v4.json",
        {"/api/v4/Countries/{countryCode}": ["commonName", "officialName", "region"]},
        [
            ("What is the common name for country code AT?", "/api/v4/Countries/AT", "commonName"),
            (
                "What is the official name for country code CH?",
                "/api/v4/Countries/CH",
                "officialName",
            ),
            ("What is the region for country code JP?", "/api/v4/Countries/JP", "region"),
            ("What about country code BR?", "/api/v4/Countries/BR", "region"),
        ],
    ),
    "currency": (
        FX,
        "",
        FX + "/v2/openapi.json",
        {"/v2/rate/{base}/{quote}": ["rate"], "/v2/currency/{code}": ["name"]},
        [
            ("What is the exchange rate from EUR to USD?", "/v2/rate/EUR/USD", "rate"),
            ("What is the exchange rate from USD to EUR?", "/v2/rate/USD/EUR", "rate"),
            ("What is the currency name for USD?", "/v2/currency/USD", "name"),
            ("Write a poem about dragons.", None, None),
        ],
    ),
}


def assess(event, expected, calls):
    _, target, field = expected
    ok = event["status"] == 200 and event["visible"]
    if not field:
        return ok and event.get("kind") == "abstain" and not calls
    if not (ok and event.get("kind") == "live" and event["source"] and len(calls) == 1):
        return False
    call = calls[0]
    parsed = urlsplit(call["target"])
    if isinstance(target, tuple):
        query = parse_qs(parsed.query)
        args = {key: [float(v) for v in query.get(key, [])] for key in ("latitude", "longitude")}
        if (
            parsed.path != "/v1/forecast"
            or args != {"latitude": [target[0]], "longitude": [target[1]]}
            or set(query) != {"latitude", "longitude", "current"}
            or sorted(",".join(query["current"]).split(","))
            != ["relative_humidity_2m", "temperature_2m"]
        ):
            return False
    elif call["target"] != target:
        return False
    value = call.get("value")
    if type(value) in (int, float):
        # The UI formats integral floats without a trailing decimal. Compare
        # complete signed numbers exactly, never substrings or rounded values.
        numbers = re.findall(
            r"(?<![\w.+-])[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?!\d|\.\d)", event["answer"]
        )
        return any(Decimal(n) == Decimal(str(value)) for n in numbers)
    return value is not None and bool(
        re.search(
            r"(?<![\d.])" + re.escape(str(value)) + r"(?!\d|\.\d)", event["answer"], re.IGNORECASE
        )
    )


def run(name, folder, port):
    manifest = Benchmark("education").verify()
    if not gemini_key():
        raise SystemExit("Missing dedicated billing-disabled credential")
    os.environ["BOTMERGE_GEMINI_MODEL"] = os.environ["BOTMERGE_MAPPING_MODEL"] = manifest["model"]
    os.environ.pop("BOTMERGE_OWNER_PASSWORD", None)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    origin, api, docs, permissions, cases = CASES[name]
    payload = {
        "base": f"http://127.0.0.1:{port}",
        "password": private_value(folder / "owner-password"),
        "folder": str(folder),
        "endpoint": api,
        "docs": docs,
        "origin": origin,
        "permissions": permissions,
        "questions": [x[0] for x in cases],
    }
    log = []
    turns: list[dict] = []
    pending = []
    fetch = mcp_runtime.fetch

    def observe_read(destination, path, *args, **kwargs):
        if destination.url != origin or kwargs.get("bearer"):
            raise ValueError("Unexpected benchmark destination")
        call = {"target": path}
        pending.append(call)
        try:
            raw = fetch(destination, path, *args, **kwargs)
        except Exception as error:
            call["error"] = type(error).__name__
            raise
        data = json.loads(raw)
        for key in (cases[len(turns)][2] or "").split("."):
            data = data.get(key) if isinstance(data, dict) else None
        call["value"] = data
        return raw

    with (
        platform(folder, port) as (app, w),
        endpoint(app, port),
        patch.object(mcp_runtime, "fetch", observe_read),
        subprocess.Popen(
            ["node", str(ROOT / "eval/public-urls.mjs")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={
                k: v
                for k, v in os.environ.items()
                if not k.startswith("BOTMERGE_") or k == "BOTMERGE_CHROME_PATH"
            },
        ) as proc,
    ):
        Benchmark.limit(w, 0, 12)
        assert proc.stdin and proc.stdout
        print(json.dumps(payload), file=proc.stdin, flush=True)
        proc.stdin.close()
        for line in proc.stdout:
            event = json.loads(line)
            if event["event"] == "turn":
                case = cases[len(turns)]
                event.update(
                    question=case[0], calls=pending[:], passed=assess(event, case, pending)
                )
                turns.append(event)
                pending.clear()
            log.append(event)
            state = observe(w)
            report = {
                "engine": manifest["commit"],
                "model": manifest["model"],
                "dataset": name,
                "docs": docs,
                "endpoint": api,
                "events": log,
                "usage": state["attempts"],
                "reservations": state["reservations"],
            }
            (folder / "results.json").write_text(json.dumps(report, indent=2) + "\n")
            print(
                name,
                event["event"],
                event.get("stage", ""),
                event.get("passed", ""),
                state["reservations"],
                flush=True,
            )
            if any(r.get("http_status") in (400, 401, 403, 429) for r in state["attempts"]):
                proc.terminate()
                break
        return int(
            proc.wait() != 0 or len(turns) != len(cases) or not all(t["passed"] for t in turns)
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=CASES)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--port", type=int, default=18770)
    args = parser.parse_args()
    if not args.data.resolve().is_relative_to(ROOT / ".evidence-raw"):
        parser.error("Use an unused private directory inside .evidence-raw")
    raise SystemExit(run(args.provider, args.data.resolve(), args.port))
