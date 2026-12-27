"""Opt-in synthetic configuration-time evaluation. No SDK tools execute automatically."""

from __future__ import annotations

import json
import os
from pathlib import Path
from time import perf_counter
from typing import Literal, Protocol, TypeVar, get_args

from pydantic import BaseModel, ConfigDict, Field

from .contracts import MAX_PROJECTION, canonical_fields, deref, selector_query
from .discovery import Page, Proposal, words
from .settings import gemini_key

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


class Domain(Strict):
    name: str = Field(default="", max_length=100)
    industry: str = Field(default="", max_length=80)
    purpose: str = Field(default="", max_length=240)
    audience: str = Field(default="", max_length=120)
    offerings: list[str] = Field(default_factory=list, max_length=6)


class Term(Strict):
    entity: str = Field(min_length=1, max_length=60)
    meaning: str = Field(min_length=1, max_length=140)
    passage: int = Field(ge=0)


class Statement(Strict):
    condition: str = Field(default="", max_length=200)
    topic: str = Field(min_length=1, max_length=80)
    passage: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=500)


class Fact(Statement):
    kind: Literal["fact", "rule", "exception", "restriction"] = "fact"
    # Stored profile index. The model never has to compute this offset.
    rule: int = Field(default=-1, ge=-1)


class Qualification(Statement):
    kind: Literal["exception", "restriction"]


class FactGroup(Statement):
    kind: Literal["fact", "rule", "exception", "restriction"]
    qualifications: list[Qualification] = Field(max_length=15)


class ProfileContext(Strict):
    domain: Domain = Field(default_factory=Domain)
    terminology: list[Term] = Field(default_factory=list, max_length=8)
    journeys: list[Journey] = Field(max_length=12)
    gaps: list[str] = Field(max_length=8)


class Profile(ProfileContext):
    facts: list[Fact] = Field(default_factory=list, max_length=16)


class ExtractedProfile(Profile):
    """New inferences must report an extraction result. Archived profiles may omit it."""

    facts: list[Fact] = Field(max_length=16)


Detail = Literal["skip", "description", "definition", "relationship", "operations", "quantity"]


class ProfileDraft(ProfileContext):
    """Express qualification links by containment, then validate the flat profile as usual."""

    details: dict[str, Detail] = Field(default_factory=dict, max_length=16)
    facts: list[FactGroup] = Field(max_length=16)

    def flatten(self) -> ExtractedProfile:
        facts: list[Fact] = []
        for group in self.facts:
            parent = len(facts)
            statement = group.model_dump(exclude={"qualifications"})
            if group.qualifications:
                if group.kind not in {"fact", "rule"}:
                    raise ValueError("Unverified policy link")
                # A statement with explicit exceptions is a rule by construction.
                statement["kind"] = "rule"
            facts.append(Fact(**statement))
            for child in group.qualifications:
                if child.passage == group.passage and child.quote == group.quote:
                    raise ValueError("Unverified policy link")
                facts.append(Fact(**child.model_dump(), rule=parent))
        return ExtractedProfile(**self.model_dump(exclude={"facts", "details"}), facts=facts)


class Mapping(Strict):
    path: str
    status: Literal["candidate", "clarify", "excluded"]
    reason: str = Field(min_length=1, max_length=500)
    journey: int = Field(ge=-1)
    fields: list[str]
    use_when: str = Field(default="", max_length=200)
    avoid_when: str = Field(default="", max_length=160)
    optional_inputs: list[str] = Field(default_factory=list, max_length=8)


class Mappings(Strict):
    operations: list[Mapping] = Field(max_length=32)


def generation_schema(stage, schema, payload):
    """Ask for explicit empty fields on the wire. Retain older stored JSON defaults."""
    wire = schema.model_json_schema()
    if stage == "profile":
        if schema is ProfileDraft:
            # Repeating both array bounds in the constrained decoder expands
            # the nested grammar multiplicatively. Enforce them on parsing
            # and the total on flattening. Keep discovery-only facts disabled.
            wire["properties"]["facts"].pop("maxItems")
            # Ask for a decision at each explicit source ID. Do not make the
            # model copy a full passage or infer offsets from response order.
            if keys := payload.get("detail_slots"):
                wire["properties"]["details"] = {
                    "type": "object",
                    "properties": {
                        k: {"type": "string", "enum": list(get_args(Detail))} for k in keys
                    },
                    "required": list(keys),
                    "additionalProperties": False,
                }
            else:
                wire["properties"].pop("details")
            wire["$defs"]["FactGroup"]["properties"]["qualifications"].pop("maxItems")
        if payload.get("discovery_only") and len(payload["discovery_only"]) == len(
            payload["passages"]
        ):
            wire["properties"]["facts"]["maxItems"] = 0
        for obj in [wire, *wire["$defs"].values()]:
            obj["required"] = list(obj["properties"])
            for field in obj["properties"].values():
                field.pop("default", None)
    elif stage == "mapping":
        # Avoid expanding the decoder to the global operation ceiling.
        wire["properties"]["operations"]["maxItems"] = len(payload["operations"])
        if any(op.get("field_selectors") for op in payload["operations"]):
            wire["$defs"]["Mapping"]["properties"]["fields"]["maxItems"] = 8
    return wire


class Gemini:
    """One small manually started run, with a fixed call ceiling and no paid fallback."""

    def __init__(self, *, workspace_key: str | None = None) -> None:
        from google import genai
        from google.genai import types

        key = workspace_key or gemini_key()
        if not key:
            raise ValueError("Set BOTMERGE_GEMINI_API_KEY locally for the billing-disabled project")
        self.model = os.getenv("BOTMERGE_GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.mapping_model = os.getenv("BOTMERGE_MAPPING_MODEL", self.model)
        if not {self.model, self.mapping_model} <= {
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
        model = self.mapping_model if stage == "mapping" else self.model
        prompt = (PROMPTS / f"{stage}.txt").read_text()
        self.attempts += 1
        receipt = {
            "stage": stage,
            "model": model,
            "attempt": self.attempts,
            "usage": None,
            "outcome": "provider_error",
        }
        self.usage.append(receipt)
        started = perf_counter()
        try:
            response = self.client.models.generate_content(
                model=model,
                contents=encoded,
                config=types.GenerateContentConfig(
                    system_instruction=prompt,
                    response_mime_type="application/json",
                    response_json_schema=generation_schema(stage, schema, payload),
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
        receipt["model"] = response.model_version or model
        if response.usage_metadata:
            receipt["usage"] = response.usage_metadata.model_dump(exclude_none=True)
        receipt["outcome"] = "invalid_structured_output"
        value = schema.model_validate_json(response.text or "")
        receipt["outcome"] = "structured_response"
        return value


def understand(generator: Generator, page: Page, description: str = "") -> Profile:
    # Bound indexing-time inference while preserving full source-backed passages.
    size = 0
    # Round-robin by source, then restore document order and original citation IDs.
    groups: dict[str, list[int]] = {}
    for i in range(len(page.passages)):
        groups.setdefault(page.citations[i] if page.citations else page.url, []).append(i)
    ids = []
    while groups:
        for source in list(groups):
            i = groups[source].pop(0)
            if not groups[source]:
                del groups[source]
            if size + len(page.passages[i]) <= 12000:
                ids.append(i)
                size += len(page.passages[i])
    # Bound the schema and share slots across sources in sampling order.
    short = [
        i
        for i in ids
        if 0 < len(page.passages[i].strip())
        and len(page.passages[i]) <= 500
        and not (page.citations and page.citations[i].startswith("API documentation · "))
    ][:16]
    ids.sort()
    selected = [page.passages[i] for i in ids]
    payload: dict = {"passages": selected}
    discovery_only = [
        i
        for i, original in enumerate(ids)
        if page.citations and page.citations[original].startswith("API documentation · ")
    ]
    if discovery_only:
        payload["discovery_only"] = discovery_only
    slots = {f"p{i}": i for i, original in enumerate(ids) if original in short}
    if slots:
        payload["detail_slots"] = list(slots)
    if description:
        payload["owner_description"] = description
    draft = generator.generate("profile", payload, ProfileDraft)
    # Scripted providers and archived profiles may already use the stored representation.
    profile: Profile = draft.flatten() if isinstance(draft, ProfileDraft) else draft
    if isinstance(draft, ProfileDraft):
        if draft.details.keys() - slots.keys():
            raise ValueError("Unknown detail passage")
        # Linked policies and exact excerpts take priority. Never promote
        # metadata, omitted slots or rejected passages to facts.
        occupied = {fact.passage for fact in profile.facts}
        for key, i in slots.items():
            topic = draft.details.get(key, "skip")
            if topic != "skip" and i not in occupied and len(profile.facts) < 16:
                profile.facts.append(Fact(passage=i, quote=selected[i], topic=topic))
    evidence: list[Journey | Fact] = [*profile.journeys, *profile.facts]
    for journey in evidence:
        if (
            journey.passage >= len(selected)
            or not journey.quote.strip()
            or journey.quote not in selected[journey.passage]
        ):
            raise ValueError("Unverified profile citation")
    for term in profile.terminology:
        if (
            term.passage >= len(ids)
            or term.entity.casefold() not in selected[term.passage].casefold()
        ):
            raise ValueError("Unverified terminology")
    for fact in profile.facts:
        if fact.passage in discovery_only:
            raise ValueError("Operation documentation cannot establish a business fact")
        if fact.condition and fact.condition not in fact.quote:
            raise ValueError("Unverified condition")
        if fact.rule != -1 and (
            fact.kind not in {"exception", "restriction"}
            or fact.rule >= len(profile.facts)
            or profile.facts[fact.rule].kind != "rule"
        ):
            raise ValueError("Unverified policy link")
    if any(len(value) > 120 for value in profile.domain.offerings) or any(
        len(value) > 400 for value in profile.gaps
    ):
        raise ValueError("Profile exceeds field limits")
    normalized = profile.model_copy(deep=True)
    if normalized.domain.name.casefold() not in " ".join(selected).casefold():
        normalized.domain.name = ""
    claims: list[Journey | Fact | Term] = [
        *normalized.journeys,
        *normalized.facts,
        *normalized.terminology,
    ]
    for item in claims:
        item.passage = ids[item.passage]
    return normalized


def default_projection(manifest: dict, operation: dict) -> list[str]:
    """Rank the entire eligible contract before building the bounded model packet."""
    fields = manifest["response_fields"]
    links = manifest.get("field_selectors", {})
    selectors = manifest.get("selectors", {})
    inputs = manifest["parameters"]
    intent = words(" ".join(str(operation.get(k) or "") for k in ("summary", "description")))

    def rank(field):
        return (
            field not in inputs,
            "[]" in field,
            -len(words(field) & intent),
            field.count("."),
            field,
        )

    groups: dict[str, list[str]] = {}
    for field in sorted(fields, key=rank):
        name = links[field]["parameter"] if field in links else ""
        groups.setdefault(name, []).append(field)

    unit_labels = set(manifest.get("unit_sources", {}).values())
    base = [f for f in groups.pop("", []) if f not in unit_labels]
    if not groups:
        return base[:MAX_PROJECTION]

    def priority(name):
        return (not (words(name) & intent), rank(groups[name][0]), name)

    # Reserve space for primary results even when there are many metadata
    # fields. Keep context that also appears as an input ahead of other leaves.
    reserved = min(sum(f in inputs for f in base), MAX_PROJECTION // 3)
    selected: list[str] = []
    for name in sorted(groups, key=priority):
        options = groups[name]
        if selected and "[]" in options[0] and not (words(name) & intent):
            continue
        rule = selectors[name]
        count = min(len(options), rule["maximum"], MAX_PROJECTION - reserved - len(selected))
        if count >= rule["minimum"]:
            selected.extend(options[:count])
    context = [f for f in base if "[]" not in f or not selected or words(f) & intent]
    return context[: MAX_PROJECTION - len(selected)] + selected


def map_candidates(
    generator: Generator, profile: Profile, proposals: list[Proposal], spec: dict
) -> list[Proposal]:
    allowed = {p.path: p for p in proposals if p.manifest or p.status == "clarify"}
    if len(allowed) > 5:
        # Normalize every operation; send only the closest reads to semantic review.
        terms = words(" ".join(j.task + " " + j.quote for j in profile.journeys))
        ranked = sorted(
            allowed,
            key=lambda k: len(
                terms
                & words(
                    k.replace("/", " ")
                    + " "
                    + str((allowed[k].manifest or {}).get("description", ""))
                )
            ),
            reverse=True,
        )
        keep = set(ranked[:5])
        proposals = [
            Proposal(
                p.source,
                p.path,
                "pending",
                "Awaiting the next review batch",
                method=p.method,
            )
            if p.path in allowed and p.path not in keep and p.status != "excluded"
            else p
            for p in proposals
        ]
        allowed = {k: p for k, p in allowed.items() if k in keep}
    if not allowed:
        return proposals

    def packet(path, proposal):
        manifest = proposal.manifest or {}
        links = manifest.get("field_selectors", {})
        item = deref(spec, spec["paths"][path])
        op = item["get"]
        planned = "response_fields" in manifest
        ranked = (
            default_projection(manifest, op)
            if planned
            else sorted(manifest.get("schema", {}).get("properties", {}))[:MAX_PROJECTION]
        )
        dependencies: dict[str, dict[str, str]] = {}
        for field in ranked:
            if field in links:
                link = links[field]
                dependencies.setdefault(link["parameter"], {})[field] = link["value"]
        notes = {}
        if dependencies:
            for entry in [*item.get("parameters", []), *op.get("parameters", [])]:
                param = deref(spec, entry)
                if param["in"] == "query" and param["name"] in dependencies:
                    notes[param["name"]] = str(param.get("description", ""))[:140]
        params = manifest.get("parameters", {})
        return {
            "path": path,
            "summary": str(op.get("summary") or "")[:320],
            "description": str(op.get("description") or "")[:560],
            "required_inputs": [k for k, v in params.items() if v["required"]],
            "optional_inputs": [k for k, v in params.items() if not v["required"]][:32],
            "response_fields": ranked,
            "fixed_projection": planned,
            **(
                {"field_selectors": dependencies, "selector_descriptions": notes}
                if dependencies
                else {}
            ),
            "needs_owner_evidence": proposal.status == "clarify",
        }

    packets = [packet(path, p) for path, p in allowed.items()]
    presented = {packet["path"]: packet for packet in packets}
    context = profile.model_dump(include={"domain", "terminology", "journeys"})
    # A compact profile can omit a service. Keep the operation's own documented task
    # as a separate evidence option for that public read only.
    for path, proposal in allowed.items():
        config = proposal.manifest or {}
        if (
            presented[path]["fixed_projection"]
            and config.get("description", "").strip()
            and not config.get("delegated")
            and not config.get("service")
        ):
            presented[path]["documented_journey"] = len(context["journeys"])
            context["journeys"].append({"task": config["description"][:320], "operation": path})
    selection = generator.generate("mapping", {**context, "operations": packets}, Mappings)
    choices = {m.path: m for m in selection.operations}
    if len(choices) != len(selection.operations) or choices.keys() != allowed.keys():
        raise ValueError("Mapping must identify each supplied operation exactly once")
    result = []
    for p in proposals:
        if p.status in {"excluded", "pending"}:
            result.append(p)
            continue
        m = choices[p.path]
        if p.status == "clarify" and m.status != "clarify":
            raise ValueError("Missing owner evidence cannot be resolved by inference")
        if m.status == "clarify" and not m.reason.strip().endswith("?"):
            raise ValueError("Clarification requires a question for the owner")
        manifest = None
        if m.status == "candidate":
            available = presented[p.path]["response_fields"]
            evidence_fields = canonical_fields(available, m.fields)
            if (
                not p.manifest
                or not (
                    0 <= m.journey < len(profile.journeys)
                    or m.journey == presented[p.path].get("documented_journey")
                )
                or not m.fields
                or not set(evidence_fields) <= set(available)
            ):
                raise ValueError(
                    "Unsupported field, selection outside bounds or invalid evidence reference"
                )
            manifest = {
                **p.manifest,
                "proposed_fields": (
                    presented[p.path]["response_fields"]
                    if presented[p.path]["fixed_projection"]
                    else list(dict.fromkeys(evidence_fields))
                ),
                "journey": m.journey if m.journey < len(profile.journeys) else None,
            }
            if manifest.get("selectors"):
                manifest["fixed_query"] = selector_query(manifest, manifest["proposed_fields"])
            use_when = (
                m.use_when.strip().rstrip(".") or context["journeys"][m.journey]["task"][:200]
            )
            avoid_when = m.avoid_when.strip().rstrip(".") or "Unrelated requests or state changes"
            manifest["usage"] = {"use_when": use_when, "avoid_when": avoid_when}
            manifest["description"] = (
                f"{manifest['description'][:500]} | Use for: {use_when}. Avoid: {avoid_when}."
            )
            if "response_fields" in manifest:
                manifest["operation_summary"] = p.manifest["description"][:500]
                manifest["description"] += (
                    " Returns " + ", ".join(manifest["proposed_fields"]) + "."
                )
            if "parameters" in manifest:
                # Suggestions explain the journey. Keep the full supported input inventory for review.
                extras = set(m.optional_inputs) - set(presented[p.path]["required_inputs"])
                if not extras <= set(presented[p.path]["optional_inputs"]):
                    raise ValueError("Unknown optional input")
                manifest["suggested_inputs"] = sorted(extras)

        result.append(Proposal(p.source, p.path, m.status, m.reason, manifest))
    return result
