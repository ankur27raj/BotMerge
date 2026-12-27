"""Offline integrity and receipt checks for the local submission package."""

import json
from html.parser import HTMLParser
from urllib.parse import urlsplit

from demo.priority_check import Benchmark
from demo.public_url_check import CASES, ROOT, assess


class LocalLinks(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("href", "src") and value:
                url = urlsplit(value)
                if url.scheme == "https":
                    continue
                target = (ROOT / "submission" / (url.path or "index.html")).resolve()
                if (
                    url.scheme
                    or url.netloc
                    or not target.is_relative_to(ROOT)
                    or not target.is_file()
                ):
                    raise ValueError("Missing or unsafe local presentation link")


def verify():
    manifest = Benchmark("education").verify()
    Benchmark("transfer").verify()
    LocalLinks().feed((ROOT / "submission/index.html").read_text())
    data = json.loads((ROOT / "evidence/priority2-public.json").read_text())
    if sorted(r["dataset"] for r in data) != sorted(CASES):
        raise ValueError("Incomplete provider set")
    results = {}
    for report in data:
        name = report["dataset"]
        _, endpoint, docs, _, cases = CASES[name]
        if (
            report["engine"] != manifest["commit"]
            or report["model"] != manifest["model"]
            or (report["endpoint"], report["docs"]) != (endpoint, docs)
            or len(report["usage"]) != report["reservations"]
        ):
            raise ValueError("Mismatched evaluation metadata")
        turns = report["turns"]
        for case, turn in zip(cases, turns, strict=True):
            if (
                turn["question"] != case[0]
                or assess(turn, case, turn["calls"]) != turn["value_pass"]
            ):
                raise ValueError("Inconsistent turn score")
        results[name] = {
            "passed": sum(t["value_pass"] for t in turns),
            "questions": len(turns),
            "reads": sum(len(t["calls"]) for t in turns),
            "attempts": report["reservations"],
            "tokens": sum(r["total_token_count"] for r in report["usage"]),
        }
    return {"files": len(manifest["sha256"]), "commit": manifest["commit"], "recorded": results}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
