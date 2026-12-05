"""Use a published bot's native ADK/MCP toolset without exposing result values to ADK."""

import asyncio
import hashlib
import hmac
import re
from contextlib import asynccontextmanager
from uuid import UUID

from google.adk.sessions import DatabaseSessionService
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import URL

from .contracts import iso_date
from .discovery import words
from .inference import PROMPTS
from .knowledge import knowledge_selection
from .policy import DelegatedRelease, Denied, TurnAccess, ViewerAccess

_TERM = re.compile(
    r"(?<![\w.-])(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|-?\d{1,5}(?:\.\d{1,6})?)(?![\w-]|\.\d)|[A-Za-z][A-Za-z0-9_-]*"
)


def permitted_terms(question, vocabulary, entries):
    accepts_date = any(
        parameter["schema"].get("format") == "date"
        for _, cfg in entries.values()
        for parameter in cfg.get("parameters", {}).values()
    )
    choices = {
        str(value).casefold(): str(value)
        for _, cfg in entries.values()
        for parameter in cfg.get("parameters", {}).values()
        for value in parameter["schema"].get("enum", [])
    }
    terms = []
    supplied = set()
    for match in _TERM.finditer(question):
        token = match.group()
        value = choices.get(token.casefold())
        if value is None and (token[0].isdigit() or token.startswith("-")):
            if "-" in token[1:] and not (accepts_date and iso_date(token)):
                continue
            value = token
        if value is not None:
            supplied.add(value)
            terms.append(value)
        elif token.casefold() in vocabulary:
            terms.append(token.casefold())
    return terms, supplied


class Runtime:
    def __init__(self, dsn):
        self.bots = {}
        self.lock = asyncio.Lock()
        self.inflight = set()
        self.tool_users: dict = {}
        self.retired: set = set()
        self.headers: dict[str, str] = {}
        db = {k: str(v) for k, v in conninfo_to_dict(dsn).items() if v is not None}
        url = URL.create(
            "postgresql+psycopg",
            username=db.get("user"),
            password=db.get("password"),
            database=db.get("dbname", "postgres"),
            query={k: v for k, v in db.items() if k in ("host", "port", "sslmode")},
        )
        self.sessions = DatabaseSessionService(db_url=url.render_as_string(hide_password=False))

    @asynccontextmanager
    async def turn(self, viewer):
        if viewer in self.inflight:
            raise Denied("A turn is already in progress")
        self.inflight.add(viewer)
        try:
            yield
        finally:
            self.inflight.discard(viewer)

    async def close(self):
        for _, toolset in self.bots.values():
            await toolset.close()
        self.bots.clear()
        await self.sessions.close()

    async def tools(self, workspace, scope, revision, entries, url, origins):
        key = (revision, tuple((name, str(grant)) for name, (grant, _) in entries.items()))
        previous = self.bots.get(scope)
        if previous and previous[0] == key:
            return previous[1]
        if previous:
            if self.tool_users.get(previous[1], 0):
                self.retired.add(previous[1])
            else:
                await previous[1].close()
        for _, cfg in entries.values():
            if "origin" in cfg:
                origins[scope, cfg["source"]] = workspace.public_origin(cfg["origin"])
            else:
                site = workspace.sites[workspace.publication(scope)["website"]]
                origins[scope, cfg["source"]] = site.sources[cfg["source"]].origin
        toolset = McpToolset(
            connection_params=StreamableHTTPConnectionParams(url=url),
            header_provider=lambda context: {"Authorization": self.headers[context.session.id]},
            tool_list_cache_ttl_seconds=300,
        )
        self.bots[scope] = (key, toolset)
        return toolset

    @asynccontextmanager
    async def use_tools(self, workspace, scope, revision, entries, url, origins):
        async with self.lock:
            toolset = await self.tools(workspace, scope, revision, entries, url, origins)
            self.tool_users[toolset] = self.tool_users.get(toolset, 0) + 1
        try:
            yield toolset
        finally:
            async with self.lock:
                self.tool_users[toolset] -= 1
                if self.tool_users[toolset] == 0:
                    del self.tool_users[toolset]
                    if toolset in self.retired:
                        self.retired.remove(toolset)
                        await toolset.close()

    async def answer(
        self, workspace, scope, page, publication, question, url, credentials, origins, viewer
    ):
        revision = publication["revision"]
        all_entries = workspace.registry.shared_tools(scope)
        access = ViewerAccess(scope, bytes.fromhex(viewer), revision)
        bindings = workspace.registry.broker.snapshot(access)
        entries = {
            name: (grant, cfg)
            for name, (grant, cfg) in all_entries.items()
            if not cfg.get("delegated") or grant in bindings
        }
        selected, conflicts = knowledge_selection(page, question)
        query_words = words(question)
        vocabulary = {w for w in query_words if w in (page.index or {})}
        vocabulary |= words(
            " ".join(
                cfg["description"] + " " + " ".join(cfg.get("parameters", {}))
                for _, cfg in entries.values()
            )
        )
        keywords = sorted(query_words & vocabulary)
        result = {
            "kind": "abstain",
            "answer": "The published sources do not establish an answer.",
            "citations": [],
        }
        if question.strip().casefold() in {"hi", "hello", "hey"}:
            return (
                {
                    "kind": "direct",
                    "answer": "Hello! What would you like to know about this business?",
                    "citations": [],
                },
                revision,
                None,
            )
        if conflicts:
            result.update(
                answer="The published sources disagree on this policy.", citations=conflicts
            )
            return result, revision, None
        if not keywords:
            return result, revision, None
        # Only source vocabulary, bounded numerical inputs and exact declared enum choices leave the host.
        terms, supplied = permitted_terms(question, vocabulary, entries)
        packet = {
            "terms_in_order": terms,
            "unmatched_content_terms": len(query_words - set(keywords)),
            "business_tasks": [
                j["task"] for j in publication["snapshot"]["profile"]["journeys"][:4]
            ],
            "evidence": [
                {
                    "id": i,
                    "text": page.passages[i],
                    "source_type": "owner document"
                    if page.citations and page.citations[i].startswith("Document · ")
                    else "website",
                }
                for i in selected
            ],
        }
        grant: UUID | DelegatedRelease | None = None
        used: set[str] = set()
        citations = []
        answers = []

        def cite(passage: int) -> dict:
            """Use a relevant source passage in the answer. Supply its numbered evidence ID."""
            if passage not in selected:
                raise Denied("Unknown evidence")
            citations.append(page.citations[passage] if page.citations else page.url)
            answers.append(page.passages[passage])
            return {"completed": True}

        def clarify(parameter: str) -> dict:
            """Ask the visitor for a missing required API argument, using its documented name."""
            if not any(
                parameter in cfg.get("input_schema", {}).get("required", [])
                for _, cfg in entries.values()
            ):
                raise Denied("Unknown parameter")
            result.update(kind="clarify", answer=f"Which {parameter} should I use?")
            return {"completed": True}

        def before(tool, args, tool_context):
            category = "live" if tool.name in entries else "local"
            if category in used or len(used) >= 2:
                raise Denied("Turn limit reached")
            used.add(category)
            if category == "live" and any(
                str(v) not in supplied and str(v).lower() not in keywords for v in args.values()
            ):
                raise Denied("Argument was not supplied by the visitor")

        def after(tool, args, tool_context, tool_response):
            nonlocal grant
            tool_context.actions.skip_summarization = True
            if tool.name in entries:
                if tool_response.get("isError") or not tool_response.get("structuredContent"):
                    if (tool_response.get("structuredContent") or {}).get(
                        "code"
                    ) == "access_denied":
                        raise Denied("API authorization denied")
                    raise Denied("Read unavailable")
                data = tool_response["structuredContent"]
                grant = UUID(data["grant"])
                if grant != entries[tool.name][0]:
                    raise Denied("Grant changed")
                if entries[tool.name][1].get("delegated"):
                    grant = DelegatedRelease(grant, data["binding"])
                citations.append(tool.name)
                cfg = entries[tool.name][1]
                if cfg.get("attribution"):
                    citations.append(
                        " · ".join(filter(None, [cfg["attribution"], cfg.get("license")]))
                    )
                    citations.append(cfg["origin"])
                answers.append(
                    " · ".join(
                        f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in data["data"].items()
                    )
                )
            return {"completed": True}

        generation = hashlib.sha256(
            repr([(name, str(g), bindings.get(g)) for name, (g, _) in entries.items()]).encode()
        ).hexdigest()[:16]
        conversation = (
            self.sessions,
            f"{scope.tenant}_{scope.bot}",
            f"{viewer}_{revision}_{generation}",
        )
        async with (
            self.turn(viewer),
            self.use_tools(workspace, scope, revision, all_entries, url, origins) as toolset,
        ):
            auth = (
                "Bearer "
                + hmac.digest(
                    workspace.invite_key, ("private-mcp-v1|" + conversation[2]).encode(), "sha256"
                ).hex()
            )
            credentials[auth] = TurnAccess(access, bindings)
            self.headers[conversation[2]] = auth
            try:
                with workspace.inference(scope) as generator:
                    await generator.run(
                        "chat",
                        packet,
                        (PROMPTS / "chat.txt").read_text(),
                        tools=[toolset, cite, clarify],
                        conversation=conversation,
                        before_tool=before,
                        after_tool=after,
                    )
            finally:
                self.headers.pop(conversation[2], None)
                credentials.pop(auth, None)
        if answers:
            result.update(
                kind="combined"
                if grant and "local" in used and len(answers) > 1
                else "live"
                if grant
                else "static",
                answer=" ".join(answers),
                citations=citations,
            )
        return result, revision, grant
