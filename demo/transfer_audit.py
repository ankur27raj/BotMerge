"""Supplement the frozen score with a separate audit of named query arguments."""

import json
import sys
from pathlib import Path

from demo.priority_check import Benchmark


def comparable(request):
    # Preserve raw encoding, duplicate keys, path, method and values. This fixture
    # binds unique named scalar keys. Do not generalize to ordered parameters.
    target, separator, pairs = request.partition("?")
    return target, separator, sorted(pairs.split("&"))


def audit(root):
    benchmark = Benchmark("transfer")
    revision = benchmark.verify()["commit"]
    if (root / "dataset").read_text() != benchmark.name:
        raise ValueError("Wrong benchmark")
    cases = {c[0]: c for c in benchmark.labels()["cases"]}
    observed = {}
    for path in root.glob("run-*.json"):
        data = json.loads(path.read_text())
        if data["engine"] != revision:
            raise ValueError("Different revision")
        for event in data["events"]:
            if event["event"] != "turn":
                continue
            key = event["id"]
            if key in observed:
                raise ValueError("Duplicate case")
            expected = cases[key][-1]
            calls = event["calls"]
            result = "mismatch"
            if not expected and not calls:
                result = "no_call"
            elif expected and len(calls) == 1 and calls[0]["status"] == 200:
                actual = calls[0]["request"]
                if actual == expected:
                    result = "identical"
                elif comparable(actual) == comparable(expected):
                    result = "query_order_only"
            observed[key] = result
    return {k: observed.get(k, "unattempted") for k in cases}


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), indent=2))
