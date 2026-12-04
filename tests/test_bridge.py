import asyncio
import tempfile
from pathlib import Path

from demo.bridge_check import evaluate


def test_two_host_identities_through_native_adk_and_mcp():
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-bridge-") as tmp:
        report = asyncio.run(evaluate(Path(tmp)))
    assert [case["upstream"] for case in report["cases"]] == [200, 403, 403, 200]
    assert report["model_calls_observed"] == 6
