"""Opt-in synthetic configuration-time evaluation. No SDK tools execute automatically."""

from __future__ import annotations

import json
import os
from pathlib import Path
from time import perf_counter
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from .discovery import Page, Proposal

PROMPTS = Path(__file__).resolve().parents[1] / "config" / "prompts"
T = TypeVar("T", bound=BaseModel)


class Generator(Protocol):
    def generate(self, stage: str, payload: dict, schema: type[T]) -> T: ...


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Journey(Strict):
    task: str = Field(min_length=1, max_length=400)
    passage: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=500)


class Profile(Strict):
    journeys: list[Journey] = Field(min_length=1, max_length=12)
    gaps: list[str] = Field(max_length=8)


class Mapping(Strict):
    path: str
    status: Literal["candidate", "clarify", "excluded"]
    reason: str = Field(min_length=1, max_length=500)
    journey: int = Field(ge=-1)
    fields: list[str]


class Mappings(Strict):
    operations: list[Mapping] = Field(max_length=32)


class Gemini:
    """One small manually started run, with a fixed call ceiling and no paid fallback."""

    def __init__(self) -> None:
        from google import genai
        from google.genai import types

        key = os.getenv("BOTMERGE_GEMINI_API_KEY")
        if not key:
            raise ValueError("Set BOTMERGE_GEMINI_API_KEY locally for the billing-disabled project")
        self.model = os.getenv("BOTMERGE_GEMINI_MODEL", "gemini-3.5-flash-lite")
        if self.model not in {
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-3.8-flash",
            "gemini-4-hydrogen",
        }:
            raise ValueError("Model outside the approved evaluation set")
        self.client = genai.Client(
            vertexai=False,
            api_key=key,
            http_options=types.HttpOptions(
                base_url="https://generativelanguage.googleapis.com",
                timeout=20000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        self.attempts = 0
        self.usage: list[dict] = []

    def close(self) -> None:
        self.client.close()

    def generate(self, stage: str, payload: dict, schema: type[T]) -> T:
        from google.genai import types

        encoded = json.dumps(payload)
        if (
            stage not in {"profile", "mapping", "route"}
            or self.attempts >= 3
            or len(encoded) > 24000
        ):
            raise ValueError("Evaluation budget exceeded")
        prompt = (PROMPTS / f"{stage}.txt").read_text()
        self.attempts += 1
        receipt = {
            "stage": stage,
            "model": self.model,
            "attempt": self.attempts,
            "usage": None,
            "outcome": "provider_error",
        }
        self.usage.append(receipt)
        started = perf_counter()
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=encoded,
                config=types.GenerateContentConfig(
                    system_instruction=prompt,
                    response_mime_type="application/json",
                    response_json_schema=schema.model_json_schema(),
                    max_output_tokens=2048,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                ),
            )
        except Exception as exc:  # noqa: BLE001 -- record only class and numeric provider code
            receipt["error_type"] = type(exc).__name__
            code = getattr(exc, "code", None)
            if isinstance(code, int):
                receipt["http_status"] = code
            raise RuntimeError(
                "Gemini request failed. Check model access and project quota."
            ) from None
        finally:
            receipt["latency_ms"] = round((perf_counter() - started) * 1000)
        receipt["model"] = response.model_version or self.model
        if response.usage_metadata:
            receipt["usage"] = response.usage_metadata.model_dump(exclude_none=True)
        receipt["outcome"] = "invalid_structured_output"
        value = schema.model_validate_json(response.text or "")
        receipt["outcome"] = "structured_response"
        return value


def understand(generator: Generator, page: Page) -> Profile:
    profile = generator.generate("profile", {"passages": page.passages}, Profile)
    for journey in profile.journeys:
        if (
            journey.passage >= len(page.passages)
            or journey.quote not in page.passages[journey.passage]
        ):
            raise ValueError("Unverified profile citation")
    return profile


def map_candidates(
    generator: Generator, profile: Profile, proposals: list[Proposal], spec: dict
) -> list[Proposal]:
    allowed = {p.path: p for p in proposals if p.manifest or p.status == "clarify"}
    if not allowed:
        return proposals
    packets = [
        {
            "path": path,
            "summary": spec["paths"][path]["get"].get("summary"),
            "description": spec["paths"][path]["get"].get("description"),
            "response_fields": list(p.manifest["schema"]["properties"]) if p.manifest else [],
            "needs_owner_evidence": p.status == "clarify",
        }
        for path, p in allowed.items()
    ]
    selection = generator.generate(
        "mapping", {"journeys": profile.model_dump()["journeys"], "operations": packets}, Mappings
    )
    choices = {m.path: m for m in selection.operations}
    if len(choices) != len(selection.operations) or choices.keys() != allowed.keys():
        raise ValueError("Mapping must identify each supplied operation exactly once")
    result = []
    for p in proposals:
        if p.status == "excluded":
            result.append(p)
            continue
        m = choices[p.path]
        if p.status == "clarify" and m.status != "clarify":
            raise ValueError("Missing owner evidence cannot be resolved by inference")
        if m.status == "clarify" and not m.reason.strip().endswith("?"):
            raise ValueError("Clarification requires a question for the owner")
        manifest = None
        if m.status == "candidate":
            if (
                not p.manifest
                or not 0 <= m.journey < len(profile.journeys)
                or not m.fields
                or not set(m.fields) <= p.manifest["schema"]["properties"].keys()
            ):
                raise ValueError("Unsupported field or evidence reference")
            manifest = {**p.manifest, "proposed_fields": m.fields, "journey": m.journey}
        result.append(Proposal(p.source, p.path, m.status, m.reason, manifest))
    return result
