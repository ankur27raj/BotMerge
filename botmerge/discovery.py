"""Conservative single-document prototype for parameterless, public JSON GETs."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from uuid import UUID

from bs4 import BeautifulSoup
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

from .contracts import compile_read, deref, selector_query
from .policy import Registry, Scope
from .transport import Origin, check_path, fetch

# Common restricted operation terms. Keep these words visible in sanitized
# visitor requests too, so an instruction cannot turn into a noun-only query.
RESTRICTED_TERMS = frozenset(
    {"cancel", "reserve", "reset", "export", "delete", "admin", "hold", "increment", "increments"}
)
_RESTRICTED = re.compile(r"\b(?:" + "|".join(sorted(RESTRICTED_TERMS)) + r")\b")


def words(text: str) -> set[str]:
    stop = {
        "about",
        "what",
        "when",
        "where",
        "which",
        "with",
        "does",
        "this",
        "your",
        "from",
        "that",
        "have",
        "show",
        "please",
        "are",
        "the",
        "how",
        "and",
        "can",
    }
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in stop}


@dataclass(frozen=True)
class Page:
    title: str
    passages: tuple[str, ...]
    url: str
    digest: str
    citations: tuple[str, ...] = ()
    index: dict[str, list[int]] | None = None
    conflicts: tuple[dict, ...] = ()
    policies: tuple[tuple[int, ...], ...] = ()

    def answer(self, question: str) -> dict:
        query = words(question)
        ranked = sorted(((len(query & words(p)), p) for p in self.passages), reverse=True)
        if not query or not ranked or ranked[0][0] < max(1, len(query) * 0.6):
            return {"answer": "The supplied page does not establish an answer.", "citations": []}
        return {"answer": ranked[0][1], "citations": [self.url]}


def read_verified_fixture(origin: Origin, challenge: bytes) -> Page:
    if not origin.local_fixture or len(challenge) < 24:
        raise ValueError("This local demo requires a provisioned fixture challenge")
    if fetch(origin, "/.well-known/botmerge", "text/plain") != challenge:
        raise ValueError("Website challenge failed")
    raw = fetch(origin, "/", "text/html")
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "template"]):
        tag.decompose()
    paragraphs = tuple(p.get_text(" ", strip=True) for p in soup.select("main p"))
    return Page(
        soup.title.get_text(strip=True) if soup.title else "",
        paragraphs,
        origin.url + "/",
        hashlib.sha256(raw).hexdigest(),
    )


@dataclass(frozen=True)
class Proposal:
    source: str
    path: str
    status: str
    reason: str
    manifest: dict | None = None
    method: str = "GET"


def discover(
    page: Page,
    source: str,
    spec: dict,
    *,
    semantic_review: bool = False,
    registered_origin: Origin | None = None,
    delegated: dict | None = None,
    service: dict | None = None,
    public_reads: dict[str, set[str]] | None = None,
) -> list[Proposal]:
    """Deterministic baseline. A proposal is evidence for owner review only."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", source):
        raise ValueError("Invalid source name")
    if (registered_origin is None and spec.get("openapi") != "3.1.0") or not isinstance(
        spec.get("paths"), dict
    ):
        raise ValueError("This milestone supports OpenAPI 3.1.0 JSON")

    def inspect(value: object, depth: int = 0) -> None:
        if depth > 24:
            raise ValueError("Specification is too deeply nested")
        if isinstance(value, dict):
            if any(
                k in value
                for k in ("$ref", "$dynamicRef", "$id", "$schema", "operationRef", "externalValue")
            ):
                raise ValueError("This milestone requires inline schemas and operations")
            for child in value.values():
                inspect(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                inspect(child, depth + 1)

    if registered_origin is None:
        inspect(spec)
    validate(spec)
    domain = words(" ".join(page.passages))
    result = []
    for path, item in spec["paths"].items():
        if registered_origin:
            item = deref(spec, item)
        for method, op in item.items():
            if method not in {"get", "post", "put", "patch", "delete", "options", "head", "trace"}:
                continue

            def excluded(reason: str, path: str = path, verb: str = method) -> Proposal:
                return Proposal(source, path, "excluded", reason, method=verb.upper())

            if method != "get":
                result.append(excluded("Only verified GET reads can be published"))
                continue
            summary = op.get("summary", "")
            description = op.get("description", "")
            text = f"{path} {summary} {description}".lower()
            if _RESTRICTED.search(text):
                result.append(
                    excluded("Documented operation indicates restricted or changing behavior")
                )
                continue
            if registered_origin is not None:
                try:
                    manifest = compile_read(
                        spec,
                        registered_origin,
                        path,
                        item,
                        op,
                        source,
                        delegated=delegated,
                        service=service,
                        public_reads=public_reads,
                    )
                except (KeyError, TypeError, ValueError, StopIteration):
                    result.append(excluded("Unsupported request or response contract"))
                    continue
                if not description and not summary:
                    result.append(
                        Proposal(
                            source, path, "clarify", "Which customer task does this read support?"
                        )
                    )
                    continue
                manifest.update(
                    profile_hash=page.digest,
                    spec_hash=hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(),
                )
                result.append(
                    Proposal(
                        source,
                        path,
                        "candidate",
                        "Documented read for semantic and owner review",
                        manifest,
                    )
                )
                continue
            if (
                not re.fullmatch(r"/[A-Za-z0-9_/-]+", path)
                or op.get("parameters")
                or item.get("parameters")
                or op.get("security", spec.get("security", []))
                or op.get("requestBody")
                or spec.get("servers")
                or item.get("servers")
                or op.get("servers")
            ):
                result.append(excluded("Unsupported routing, arguments or authentication"))
                continue
            check_path(path)
            overlap = sorted(words(summary) & domain)
            if not description or (not overlap and not semantic_review):
                result.append(
                    Proposal(
                        source,
                        path,
                        "clarify",
                        f"What customer task does {path} support, and does it change state?",
                    )
                )
                continue
            schema = (
                op.get("responses", {})
                .get("200", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema", {})
            )
            props = schema.get("properties", {}) if isinstance(schema, dict) else {}
            if (
                not isinstance(schema, dict)
                or set(schema) - {"type", "properties", "required", "additionalProperties"}
                or schema.get("type") != "object"
                or not props
                or any(
                    not isinstance(field, dict)
                    or set(field) != {"type"}
                    or field["type"] not in {"integer", "string", "boolean"}
                    for field in props.values()
                )
                or not isinstance(op.get("operationId"), str)
                or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", op["operationId"])
            ):
                result.append(
                    excluded("A supported operation ID and flat JSON response schema are required")
                )
                continue
            Draft202012Validator.check_schema(schema)
            manifest = {
                "source": source,
                "name": f"{source}_{op['operationId']}",
                "path": path,
                "description": summary,
                "schema": {**schema, "additionalProperties": False},
                "profile_hash": page.digest,
                "spec_hash": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(),
            }
            result.append(
                Proposal(
                    source,
                    path,
                    "candidate",
                    "Customer terms present in both sources: " + ", ".join(overlap),
                    manifest,
                )
            )
    return result


def approve(
    registry: Registry,
    scope: Scope,
    proposal: Proposal,
    fields: list[str],
    *,
    read_only_public_attestation: bool,
) -> UUID:
    config = approved_config(proposal, fields, read_only_public_attestation)
    return registry.publish(scope, config["name"], config)


def approved_config(
    proposal: Proposal, fields: list[str], read_only_public_attestation: bool
) -> dict:
    if (
        not read_only_public_attestation
        or proposal.method != "GET"
        or proposal.status != "candidate"
        or not proposal.manifest
    ):
        raise ValueError("An owner-approved public read is required")
    manifest = proposal.manifest
    available = manifest.get("response_fields") or manifest["schema"]["properties"]
    proposed = set(manifest.get("proposed_fields", available))
    if not fields or not set(fields) <= proposed & available.keys():
        raise ValueError("Explicit field selection is required")
    config = {**manifest, "fields": sorted(set(fields))}
    if "unit_sources" in manifest:
        config["unit_sources"] = {k: v for k, v in manifest["unit_sources"].items() if k in fields}
    if "selectors" in manifest:
        config["fixed_query"] = selector_query(manifest, fields)
    return config
