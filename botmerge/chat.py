from __future__ import annotations

import secrets
from typing import Literal
from uuid import UUID

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .discovery import words
from .inference import Strict
from .knowledge import index_passages, knowledge_selection
from .policy import Denied
from .replies import render_live, select_fields
from .transport import LiveReadError


class Route(Strict):
    kind: Literal["passage", "tool", "abstain"]
    reference: str
    answer_fields: list[str] | None = None


def choose(workspace, scope, page, tools, question):
    # Only previously ingested synthetic vocabulary can leave the local widget.
    selected, conflicts = knowledge_selection(page, question)
    if conflicts:
        return Route(kind="abstain", reference="")
    index = page.index if page.index is not None else index_passages(page.passages)
    query = words(question)
    tool_terms = words(" ".join(t.description or "" for t in tools))
    keywords = sorted(w for w in query if w in index or w in tool_terms)
    if not keywords:
        return Route(kind="abstain", reference="")
    entries = workspace.registry.shared_tools(scope) if tools else {}
    with workspace.inference(scope) as generator:
        route = generator.generate(
            "route",
            {
                "keywords": keywords,
                "passages": tuple(page.passages[i] for i in selected),
                **(
                    {"passage_ids": selected} if selected != list(range(len(page.passages))) else {}
                ),
                "tools": [
                    {
                        "name": t.name,
                        "description": t.description,
                        "fields": entries[t.name][1]["fields"],
                    }
                    for t in tools
                    if t.name in entries
                ],
            },
            Route,
        )
    if route.kind == "passage" and route.reference not in {str(i) for i in selected}:
        return Route(kind="abstain", reference="")
    return route


async def answer(
    workspace, scope, question, mcp_url, credentials, origins, viewer, confirmation=""
):
    import asyncio

    publication = workspace.publication(scope)
    page = publication["page"]
    if workspace.runtime:
        return await workspace.runtime.answer(
            workspace,
            scope,
            page,
            publication,
            question,
            mcp_url,
            credentials,
            origins,
            viewer,
            confirmation,
        )
    auth = "Bearer " + secrets.token_urlsafe(32)
    for _, cfg in workspace.registry.shared_tools(scope).values():
        if "origin" in cfg:
            origins[scope, cfg["source"]] = workspace.public_origin(cfg["origin"])
        else:
            site = workspace.sites_for(scope.tenant)[publication["website"]]
            origins[scope, cfg["source"]] = site.sources[cfg["source"]].origin
    credentials[auth] = scope
    result = {
        "answer": "The published sources do not establish an answer.",
        "kind": "abstain",
        "citations": [],
    }
    grant = None
    try:
        async with (
            httpx.AsyncClient(
                headers={"Authorization": auth}, trust_env=False, timeout=8
            ) as client,
            streamable_http_client(mcp_url, http_client=client) as (reader, writer, _),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = (await session.list_tools()).tools
            route = await asyncio.to_thread(choose, workspace, scope, page, tools, question)
            if route.kind == "tool" and route.reference in {t.name for t in tools}:
                expected, cfg = workspace.registry.shared_tools(scope)[route.reference]
                fields = select_fields(cfg, route.answer_fields)
                if not fields:
                    return (
                        {
                            "kind": "clarify",
                            "answer": "Which detail would you like me to look up?",
                            "citations": [],
                        },
                        publication["revision"],
                        None,
                    )
                reply = await session.call_tool(route.reference, {})
                if reply.isError or not reply.structuredContent:
                    if (reply.structuredContent or {}).get("code") == "access_denied":
                        raise Denied("Access denied")
                    raise LiveReadError()
                grant = UUID(reply.structuredContent["grant"])
                if expected != grant:
                    raise Denied("Grant changed")
                result = {
                    "answer": render_live(
                        cfg,
                        fields,
                        reply.structuredContent["data"],
                        reply.structuredContent.get("units"),
                    ),
                    "citations": [route.reference],
                    "kind": "live",
                }
            elif route.kind == "passage" and route.reference in {
                str(i) for i in range(len(page.passages))
            }:
                result = {
                    "answer": page.passages[int(route.reference)],
                    "citations": [
                        page.citations[int(route.reference)] if page.citations else page.url
                    ],
                    "kind": "static",
                }
    finally:
        credentials.pop(auth, None)
    return result, publication["revision"], grant
