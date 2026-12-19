"""Evaluate two independently developed APIs through a running local owner's normal HTTP UI API."""

import argparse
import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

# Evaluation labels and expected answers deliberately live outside the platform.
CASES = [
    (
        "forecast",
        "https://api.open-meteo.com",
        "/v1/forecast",
        [
            "What is the grid elevation at latitude 52.52 longitude 13.41?",
            "What is the grid elevation at latitude 39.74 longitude -104.99?",
        ],
    ),
    (
        "offices",
        "https://api.weather.gov",
        "/offices/{officeId}",
        ["What is the forecast office name for LOT?", "What is the forecast office name for TOP?"],
    ),
]


def matches_request(name, index, value):
    if name == "offices":
        return ("Chicago", "Topeka")[index].casefold() in value.casefold()
    expected = [(52.52, 13.41), (39.74, -104.99)][index]
    for label, coordinate in zip(("Latitude", "Longitude"), expected, strict=True):
        match = re.search(rf"\b{label}: (-?\d+(?:\.\d+)?)", value, flags=re.IGNORECASE)
        if not match or abs(float(match[1]) - coordinate) > 0.3:
            return False
    return True


def evaluate(client, base, paths, resume, only=None):
    def write(path, body):
        response = client.post(path, json=body)
        if not response.is_success:
            raise RuntimeError(
                f"Owner action {path.rsplit('/', 1)[-1]} returned {response.status_code}"
            )
        return response.json()

    site = client.get("/v1/me").json()["sites"][0]["url"]
    if resume:
        bot = client.get("/v1/bots/" + resume).json()
    else:
        registered = client.get("/v1/me").json()["sites"][0]["sources"]
        for (name, origin, _, _), path in zip(CASES, paths, strict=True):
            raw = path.read_bytes()
            print(
                json.dumps(
                    {"source": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                ),
                flush=True,
            )
            if name not in registered:
                write(
                    "/v1/sources",
                    {
                        "website": site,
                        "source": name,
                        "origin": origin,
                        "spec": raw.decode(),
                        "authorized": True,
                    },
                )
        description = "A synthetic travel desk answers visitor questions about local grid elevation from latitude and longitude and the official name of a forecast office from its three-letter code."
        bot = write(
            "/v1/bots",
            {
                "name": "Weather reference",
                "website": site,
                "description": description,
                "authorized": True,
                "sources": [c[0] for c in CASES],
                "documents": [
                    {
                        "name": "visitor-guide.txt",
                        "content": base64.b64encode(description.encode()).decode(),
                    }
                ],
            },
        )
    path = "/v1/bots/" + bot["id"]
    print(json.dumps({"bot": bot["id"]}), flush=True)
    if resume and bot["stage"] == "failed":
        bot = write(path + "/retry", {"revision": bot["revision"]})
    until = time.monotonic() + 120
    while bot["stage"] in ("queued", "mapping", "understanding") and time.monotonic() < until:
        time.sleep(0.5)
        bot = client.get(path).json()
    if bot["stage"] == "review":
        selected = {(c[0], c[2]) for c in CASES}
        candidates = [p for p in bot["proposals"] if p["status"] == "candidate"]
        print(
            json.dumps({"candidates": [[p["source"], p["path"], p["fields"]] for p in candidates]}),
            flush=True,
        )
        for p in candidates:
            approve = (p["source"], p["path"]) in selected
            if p["decision"] is None:
                bot = write(
                    path + "/decisions",
                    {
                        "id": p["id"],
                        "revision": bot["revision"],
                        "decision": "approved" if approve else "rejected",
                        "attest": approve,
                    },
                )
        if not selected <= {(p["source"], p["path"]) for p in candidates}:
            raise RuntimeError("Independent API selection missed an expected operation")
        bot = write(path + "/publish", {"revision": bot["revision"]})
    if bot["stage"] != "published":
        raise RuntimeError("Onboarding stopped at " + bot["stage"])
    outcomes = []
    with httpx.Client(
        base_url=base, headers={"origin": base}, trust_env=False, timeout=45
    ) as viewer:
        for name, _, _, questions in CASES:
            bot = client.get(path).json()
            invite = parse_qs(urlsplit(bot["host_url"]).fragment)["bm-invite"][0]
            widget = "/v1/widget/" + bot["id"]
            t0 = time.monotonic()
            session = viewer.post(widget + "/sessions", json={"invite": invite}).json()["token"]
            print(
                json.dumps({"viewer_for": name, "init_ms": round((time.monotonic() - t0) * 1000)}),
                flush=True,
            )
            for index, question in enumerate(questions):
                if only and only != f"{name}-{index}":
                    continue
                t0 = time.monotonic()
                r = viewer.post(
                    widget + "/messages",
                    json={"question": question},
                    headers={"authorization": "Bearer " + session},
                )
                data = r.json()
                # Public provider data remains local. Evidence records only outcome and timings.
                value = data.get("answer", "")
                outcomes.append(
                    (
                        name,
                        index,
                        r.status_code,
                        data.get("kind"),
                        data.get("citations", []),
                        matches_request(name, index, value),
                        hashlib.sha256(value.encode()).hexdigest()[:12],
                    )
                )
                print(
                    json.dumps(
                        {"case": outcomes[-1], "elapsed_ms": round((time.monotonic() - t0) * 1000)}
                    ),
                    flush=True,
                )
    for name, *_ in CASES:
        pair = [o for o in outcomes if o[0] == name]
        if not pair:
            continue
        if (
            not all(
                o[2] == 200
                and o[3] == "live"
                and o[5]
                and any(c.startswith(name + "_") for c in o[4])
                for o in pair
            )
            or len(pair) == 2
            and pair[0][-1] == pair[1][-1]
        ):
            raise RuntimeError("Dynamic argument acceptance incomplete for " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--resume")
    parser.add_argument(
        "--case", choices=[f"{n}-{i}" for n, _, _, qs in CASES for i in range(len(qs))]
    )
    parser.add_argument("forecast", type=Path)
    parser.add_argument("offices", type=Path)
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    with httpx.Client(
        base_url=base, headers={"origin": base}, trust_env=False, timeout=45
    ) as client:
        account = client.get("/v1/me")
        if account.status_code == 401:
            password = os.environ["BOTMERGE_OWNER_PASSWORD"]
            if not client.post("/v1/login", json={"password": password}).is_success:
                raise RuntimeError("Sign in failed")
        else:
            account.raise_for_status()
        evaluate(client, base, [args.forecast, args.offices], args.resume, args.case)


if __name__ == "__main__":
    main()
