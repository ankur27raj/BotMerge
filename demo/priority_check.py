"""Run or score the pinned local UI benchmarks. No live inference unless requested."""

import argparse
import hashlib
import json
from pathlib import Path
from threading import Lock

from botmerge.workspace import Conflict
from demo.education_check import ROOT, application, run
from demo.education_score import score, score_turn


class Benchmark:
    def __init__(self, name):
        self.name = name
        self.application = application
        self.check = score_turn
        self.update = None
        if name == "transfer":
            from demo.transfer_score import check, update
            from fixtures.transfer import business

            self.application, self.check, self.update = business.application, check, update

    def verify(self):
        manifest = json.loads((ROOT / "evidence/priority1-freeze.json").read_text())
        inputs = json.loads((ROOT / f"eval/{self.name}-inputs.json").read_text())
        for path, digest in {**manifest["sha256"], **inputs}.items():
            if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
                raise ValueError(f"Changed pinned input: {path}")
        return manifest

    def labels(self):
        return json.loads((ROOT / f"eval/datasets/{self.name}-v1.json").read_text())

    @staticmethod
    def limit(workspace, prior, allowance):
        # Extra test-only ceiling shared by UI actions and their provider retries.
        reserve = workspace.reserve_generation
        lock = Lock()
        remaining = allowance - prior

        def bounded(tenant=None):
            nonlocal remaining
            with lock:
                if remaining <= 0:
                    raise Conflict("Evaluation allowance reached")
                reserve(tenant)
                remaining -= 1

        workspace.reserve_generation = bounded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=["education", "transfer"])
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--resume", choices=["basic", "mapping", "import", "connected", "warm"])
    parser.add_argument("--data", required=True, type=Path)
    args = parser.parse_args()
    bench = Benchmark(args.dataset)
    root = args.data.resolve()
    marker = root / "dataset"
    if not root.is_relative_to(ROOT / ".evidence-raw"):
        parser.error("Use a fresh private directory under .evidence-raw")
    bench.verify()
    if (args.resume or not args.live) and marker.read_text() != args.dataset:
        parser.error("Different benchmark workspace")
    if args.live and not args.resume and root.exists():
        parser.error("Choose an unused workspace")
    if args.live:
        try:
            return run(root, 18680, args.resume, False, benchmark=bench)
        finally:
            if (root / "engine-revision").exists() and not marker.exists():
                marker.write_text(args.dataset)
    print(json.dumps(score(root, benchmark=bench), indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
