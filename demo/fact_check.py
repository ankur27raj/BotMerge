"""Score the production profile stage on fixed synthetic development passages."""

import argparse
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from google.adk.models import Gemini as AdkModel
from pydantic import ValidationError

from botmerge.discovery import Page
from botmerge.inference import PROMPTS, understand
from botmerge.orchestration import AdkGeneration, configure_agent_logging
from demo.workspace import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    configure_agent_logging()
    dataset = (ROOT / "eval/datasets/profile-facts.json").read_bytes()
    live = AdkModel.generate_content_async
    report: dict = {
        "dataset_sha256": hashlib.sha256(dataset).hexdigest(),
        "prompt_sha256": hashlib.sha256((PROMPTS / "profile.txt").read_bytes()).hexdigest(),
        "cases": [],
    }
    with args.output.open("x") as out:
        for case in json.loads(dataset):
            observed: dict[str, bool] = {}

            async def inspect(model, llm_request, stream=False, *, observed=observed):
                async for response in live(model, llm_request, stream=stream):
                    if response.content and response.content.parts:
                        try:
                            obj = json.loads("".join(p.text or "" for p in response.content.parts))
                            if isinstance(obj, dict):
                                observed["facts_key_on_wire"] = "facts" in obj
                                observed["profile_sections_on_wire"] = {
                                    "domain",
                                    "terminology",
                                } <= obj.keys()
                        except ValueError:
                            pass
                    yield response

            result = {"case": case["id"], "expected": len(case["required"])}
            g = AdkGeneration()
            try:
                with patch.object(AdkModel, "generate_content_async", inspect):
                    profile = understand(
                        g,
                        Page("Fixture", tuple(case["passages"]), "", "fixture"),
                        case["description"],
                    )
                facts = profile.facts
                covered = sum(
                    any(
                        f.passage == label["passage"]
                        and all(t.casefold() in f.quote.casefold() for t in label["phrases"])
                        for f in facts
                    )
                    for label in case["required"]
                )
                result.update(
                    facts=[f.model_dump() for f in facts],
                    domain_fields=sorted(profile.domain.model_dump(exclude_defaults=True)),
                    term_count=len(profile.terminology),
                    covered=covered,
                    passed=covered == len(case["required"])
                    and (bool(case["required"]) or not facts),
                )
            except (RuntimeError, ValueError) as error:
                result.update(passed=False, error=type(error).__name__)
                if isinstance(error, ValidationError):
                    result["invalid_fields"] = [
                        [item["loc"], item["type"]] for item in error.errors(include_input=False)
                    ]
                elif str(error) in {
                    "Unverified profile citation",
                    "Unverified terminology",
                    "Unverified condition",
                    "Unverified policy link",
                    "Unknown detail passage",
                }:
                    result["check"] = str(error)
            finally:
                g.close()
            r = g.usage[0]
            result.update(
                observed,
                **{k: r[k] for k in ("http_status", "category", "error_type") if k in r},
                model=r["model"],
                ms=r["latency_ms"],
                tokens=(r.get("usage") or {}).get("total_token_count"),
                outcome=r["outcome"],
            )
            report["cases"].append(result)
            if r.get("outcome") == "provider_error":
                break
        json.dump(report, out, indent=2)
        out.write("\n")
    print([(r["case"], r.get("covered"), r["passed"], r["tokens"]) for r in report["cases"]])
    return int(not all(r["passed"] for r in report["cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
