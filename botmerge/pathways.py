"""Reviewed public field transfers. No destinations or raw query text from a model."""

import asyncio
import math
import re
import secrets
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .contracts import build_target
from .policy import Denied, TurnAccess, ViewerAccess
from .replies import render_live, select_fields
from .transport import LiveReadError

if TYPE_CHECKING:
    from .planning import Plan


@dataclass(frozen=True)
class ChainRelease:
    grants: tuple[UUID, ...]


def _public(config):
    return (
        config.get("method") == "GET"
        and config.get("origin")
        and not config.get("delegated")
        and not config.get("service")
        and config.get("response_fields")
    )


def _leaf(field):
    return re.sub("[-_]", "", field.rsplit(".", 1)[-1]).casefold()


def suggestions(mapped):
    """Structural candidates only. An owner must attest meaning and compatible units."""
    configs = [
        p["manifest"]
        for items in mapped.values()
        for p in items
        if p["decision"] == "approved" and p["manifest"] and _public(p["manifest"])
    ]
    routes: dict[str, dict] = {}
    for src in configs:
        required = src["input_schema"]["required"]
        if len(required) != 1:
            continue
        key = required[0]
        param = src["parameters"][key]
        if param["in"] != "query" or param["schema"] != {"type": "string"}:
            continue
        groups: dict[str, dict[str, list[str]]] = {}
        for field in src["proposed_fields"]:
            prefix, marker, leaf = field.rpartition("[].")
            if marker and "[]" not in prefix and "." not in leaf and "[]" not in leaf:
                groups.setdefault(prefix, {}).setdefault(_leaf(field), []).append(field)
        for fields in groups.values():
            labels = fields.get(_leaf(key), [])
            if len(labels) != 1 or src["response_fields"][labels[0]]["type"] != "string":
                continue
            for dst in configs:
                needs = dst["input_schema"]["required"]
                if src["name"] == dst["name"] or not needs or len(needs) > 8:
                    continue
                links = {}
                for arg in needs:
                    options = fields.get(_leaf(arg), [])
                    if len(options) != 1 or options[0] == labels[0]:
                        break
                    field = options[0]
                    kind = src["response_fields"][field]["type"]
                    expected = dst["parameters"][arg]["schema"]["type"]
                    if kind != expected and (kind, expected) not in {
                        ("integer", "number"),
                        ("integer", "string"),
                        ("number", "string"),
                    }:
                        break
                    links[arg] = field
                if len(links) != len(needs) or len(set(links.values())) != len(needs):
                    continue
                route = {
                    "lookup": src["name"],
                    "target": dst["name"],
                    "input": key,
                    "match": labels[0],
                    "qualifiers": sorted(
                        f
                        for group in fields.values()
                        for f in group
                        if f != labels[0]
                        and f not in links.values()
                        and src["response_fields"][f]["type"] == "string"
                    )[:8],
                    "transfer": links,
                    "from_origin": src["origin"],
                    "to_origin": dst["origin"],
                    "types": {
                        k: src["response_fields"][v]["type"]
                        + " → "
                        + dst["parameters"][k]["schema"]["type"]
                        for k, v in links.items()
                    },
                }
                routes["route_" + str(len(routes) + 1)] = route
                if len(routes) >= 32:
                    return routes
    return routes


def active_routes(snapshot, entries):
    return {
        key: route
        for key, route in snapshot.get("routes", {}).items()
        if all(
            name in entries
            and _public(entries[name][1])
            and str(entries[name][0]) == snapshot["grants"].get(name)
            for name in (route["lookup"], route["target"])
        )
    }


def references(question, known):
    """Only opaque references leave the host. Never admit addresses, numbers or URLs."""
    spans: list[tuple[int, int]] = []
    for match in re.finditer(
        r"(?<![\w@./:+-])[^\W\d_]+(?:-[^\W\d_]+)*(?![\w@/:+-]|\.\w)", question
    ):
        if match.group().casefold() in known or len(match.group()) < 2:
            continue
        start, end = match.span()
        if spans and question[spans[-1][1] : start] in {" ", ", ", ","}:
            start, _ = spans.pop()
        spans.append((start, end))
    return {
        f"ref{i + 1}": (start, end, question[start:end])
        for i, (start, end) in enumerate(spans[:6])
        if end - start <= 60
        and len(question[start:end].split()) <= 4
        and question[start:end].count(",") <= 1
    }


@dataclass(frozen=True)
class Pending:
    token: str
    access: ViewerAccess
    question_digest: bytes
    route: str
    reference: str
    fields: list[str]
    expires: float
    plan: "Plan | None" = None

    def verify(self, access, digest, token):
        if (
            self.token != token
            or self.access != access
            or self.question_digest != digest
            or time.monotonic() >= self.expires
        ):
            raise Denied("Invalid or expired public lookup")
        return self.route, self.reference, self.fields


def resolve(route, term, data, qualifier=""):
    matches = [
        i
        for i, text in enumerate(data[route["match"]])
        if text.casefold() == term.casefold()
        and (
            not qualifier
            or any(
                data[k][i] and data[k][i].casefold() == qualifier.casefold()
                for k in route.get("qualifiers", [])
            )
        )
    ]
    if len(matches) != 1:
        return None
    return {arg: data[field][matches[0]] for arg, field in route["transfer"].items()}


async def _read(
    url,
    credentials,
    access,
    dependencies,
    name,
    expected,
    fields,
    args,
    attempts,
    optional=(),
    *,
    search=None,
    dynamic=False,
):
    auth = "Bearer " + secrets.token_urlsafe(32)
    credentials[auth] = TurnAccess(
        access, {}, expected, tuple(fields), dependencies, tuple(optional), search, dynamic
    )
    try:
        async with (
            httpx.AsyncClient(
                headers={"Authorization": auth}, trust_env=False, timeout=9 if search else 6
            ) as client,
            streamable_http_client(url, http_client=client) as (reader, writer, _),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            reply = await session.call_tool(name, args)
    finally:
        credentials.pop(auth, None)
    result = reply.structuredContent or {}
    attempts.extend(result.get("read_attempts", []))
    if result.get("code") == "access_denied":
        raise Denied("API authorization denied")
    if reply.isError or not result:
        raise LiveReadError()
    if result["grant"] != str(expected) or (
        not (search and not result["data"]) and set(result["data"]) != set(fields)
    ):
        raise Denied("Grant changed")
    return result


async def execute(route, term, fields, entries, access, url, credentials, attempts):
    source, target = route["lookup"], route["target"]
    first, src = entries[source]
    last, dst = entries[target]
    if (
        not _public(src)
        or not _public(dst)
        or first == last
        or not select_fields(dst, fields)
        or src["origin"] != route["from_origin"]
        or dst["origin"] != route["to_origin"]
    ):
        raise Denied("Invalid route")
    term, _, qualifier = term.partition(",")
    qualifier = qualifier.strip()
    optional = route.get("qualifiers", []) if qualifier else []
    required = [route["match"], *route["transfer"].values(), *optional]
    if not set(required) <= set(src["fields"]):
        raise Denied("Unapproved lookup fields")
    dependencies = (first, last)
    release = ChainRelease(dependencies)
    async with asyncio.timeout(12):
        lookup = await _read(
            url,
            credentials,
            access,
            dependencies,
            source,
            first,
            required,
            {route["input"]: term},
            attempts,
            optional,
        )
        args = resolve(route, term, lookup["data"], qualifier)
        if args is None:
            return {
                "kind": "clarify",
                "answer": "I couldn’t verify one exact match. "
                + (
                    "Please repeat the question with a comma and one more identifying detail, or provide "
                    if route.get("qualifiers")
                    else "Please provide "
                )
                + " and ".join(route["transfer"])
                + ".",
                "citations": [],
            }, release
        try:
            for name, value in args.items():
                if isinstance(value, float) and not math.isfinite(value):
                    raise ValueError("Not a finite number")
                if (
                    type(value) in (float, int)
                    and dst["parameters"][name]["schema"]["type"] == "string"
                ):
                    args[name] = str(value)
            build_target(dst, args)
        except ValueError as error:
            raise LiveReadError() from error
        result = await _read(
            url, credentials, access, dependencies, target, last, fields, args, attempts
        )
    sources = []
    for name, cfg in ((source, src), (target, dst)):
        sources.append(name)
        if cfg.get("attribution"):
            sources.append(" · ".join(filter(None, [cfg["attribution"], cfg.get("license")])))
        sources.append(cfg["origin"])
    sources = list(dict.fromkeys(sources))
    return {
        "kind": "live",
        "answer": render_live(dst, fields, result["data"], result.get("units")),
        "citations": sources,
    }, release
