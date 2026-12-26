"""Use a published bot's native ADK/MCP toolset without exposing result values to ADK."""

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from contextlib import asynccontextmanager
from uuid import UUID

from google.adk.sessions import DatabaseSessionService
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
from google.genai import types
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import URL

from . import pathways, planning, public_search
from .contracts import iso_date
from .discovery import RESTRICTED_TERMS, words
from .inference import PROMPTS
from .knowledge import knowledge_selection
from .policy import DelegatedRelease, Denied, TurnAccess, ViewerAccess
from .replies import declare_selections, focus_fields, render_live, selection_key
from .transport import LiveReadError

_TERM = re.compile(
    r"(?<![\w.-])(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|-?\d{1,5}(?:\.\d{1,6})?)(?![\w-]|\.\d)|[A-Za-z][A-Za-z0-9_-]*"
)


# Common grammatical and referential words preserve intent while unknown visitor
# text stays private. This vocabulary never selects tools or authorizes arguments.
_SYNTAX = (
    frozenset(
        "a an the i me my you it there here all that this those these them they and or but not also "  # noqa: SIM905
        "same another other instead with without change keep switch back again repeat "
        "previous earlier last latest first second latter former one ones both either neither "
        "next now then only except for from to as at in of on what about how which when "
        "where why who whose does did do much many request requests option options "
        "can could would should is was are were show use please create submit update remove send modify add".split()
    )
    | RESTRICTED_TERMS
)


def _turn_calls(parts, entries):
    """Check the complete ADK response before it can dispatch concurrent tools.

    Duplicates are identical requests only. Keep the original part (including its
    ADK ID and any thought signature). Consent flows remain exclusive.
    """
    unique: dict[str, types.Part] = {}
    for part in parts:
        call = part.function_call
        if call is None:
            continue
        key = json.dumps([call.name, call.args], sort_keys=True)
        unique.setdefault(key, part)
    calls = list(unique.values())
    if len(calls) <= 1:
        return calls
    names = [part.function_call.name for part in calls if part.function_call is not None]
    if len(names) == 2 and "cite" in names and sum(n in entries for n in names) == 1:
        return calls
    return None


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
        for value in [
            *parameter["schema"].get("enum", []),
            *([parameter["example"]] if "example" in parameter else []),
        ]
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


def validate_turn_arguments(name, arguments, supplied, keywords, history, terms=()):
    """Return False for ambiguous provenance. Reject unwitnessed values outright."""
    inherited = {
        key: value
        for key, value in arguments.items()
        if str(value) not in supplied and str(value).lower() not in keywords
    }
    if not inherited:
        return True
    if supplied - {str(value) for value in arguments.values()}:
        raise Denied("Argument was not supplied by the visitor")

    reads = [turn for turn in history if turn.get("read", {}).get("name") == name]

    def matches(turn):
        prior = turn["read"]["arguments"]
        return all(
            key in prior and type(prior[key]) is type(value) and prior[key] == value
            for key, value in inherited.items()
        )

    if not any(matches(turn) for turn in reads):
        raise Denied("Argument was not supplied by the visitor")
    if all(matches(turn) for turn in reads):
        return True

    # ADK has already selected the intent, operation and arguments. An ordinal,
    # an immediate singular reference or a uniquely named prior subject can
    # witness which earlier argument set the visitor actually referred to.
    positions = {"first": 0, "second": 1, "last": -1, "latest": -1, "previous": -1}
    anchors = [positions[word] for word in terms if word in positions]
    if anchors:
        return all(-len(reads) <= i < len(reads) and matches(reads[i]) for i in anchors)
    identified = [
        turn
        for turn in reads
        if any(
            str(value) in supplied and turn["read"]["arguments"].get(key) == value
            for key, value in arguments.items()
        )
    ]
    if identified and all(matches(turn) for turn in identified):
        return True
    named = [turn for turn in reads if set(keywords).intersection(turn.get("terms", []))]
    if named and all(matches(turn) for turn in named):
        return True
    singular = {"it", "again", "same", "there"}
    return bool(set(terms) & singular and history[-1] is reads[-1] and matches(reads[-1]))


class Runtime:
    def __init__(self, dsn):
        self.bots = {}
        self.lock = asyncio.Lock()
        self.inflight = set()
        self.pending: dict[str, pathways.Pending] = {}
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
        self,
        workspace,
        scope,
        page,
        publication,
        question,
        url,
        credentials,
        origins,
        viewer,
        confirmation="",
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
        routes = pathways.active_routes(publication["snapshot"], entries)
        dynamic = planning.catalog(publication["snapshot"], entries)
        selected, conflicts = knowledge_selection(page, question)
        query_words = words(question)
        vocabulary = {w for w in query_words if w in (page.index or {})}
        vocabulary |= words(
            " ".join(
                cfg["description"] + " " + " ".join(cfg.get("parameters", {}))
                for _, cfg in entries.values()
            )
        )
        # A unique prefix of a published term can convey the visitor's abbreviated
        # intent without disclosing other unknown text or choosing a route.
        if routes or dynamic:
            vocabulary |= {
                word
                for word in query_words
                if len(word) >= 4 and sum(term.startswith(word) for term in vocabulary) == 1
            }
        keywords = sorted(query_words & vocabulary)
        result: dict = {
            "kind": "abstain",
            "answer": "The published sources do not establish an answer.",
            "citations": [],
        }
        if not confirmation and viewer not in self.inflight:
            self.pending.pop(viewer, None)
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
        # Retain conversational syntax alongside approved source vocabulary. This list
        # controls disclosure only. No token selects a route or grants an argument.
        terms, supplied = permitted_terms(question, vocabulary | _SYNTAX, entries)
        matched = sorted(set(keywords) - _SYNTAX)
        withheld = len(query_words - set(keywords) - _SYNTAX)
        refs = (
            pathways.references(question, vocabulary | _SYNTAX | {v.casefold() for v in supplied})
            if routes or dynamic
            else {}
        )
        inputs = {f"arg{i}": value for i, value in enumerate(sorted(supplied), 1)}
        if confirmation:
            async with self.turn(viewer):
                pending = self.pending.pop(viewer, None)
                if pending is None:
                    raise Denied("No current lookup")
                key, ref, fields = pending.verify(access, workspace.digest(question), confirmation)
                attempts: list[str] = []
                if pending.plan:
                    plan = planning.validate(pending.plan.steps, dynamic, refs, inputs)
                    if plan != pending.plan:
                        raise Denied("Plan changed")
                    started = time.monotonic()
                    outcome = "denied"
                    try:
                        reply, release = await planning.execute(
                            plan, dynamic, refs, inputs, access, url, credentials, attempts
                        )
                        outcome = "completed"
                        return reply, revision, release
                    except (LiveReadError, TimeoutError, ValueError, ExceptionGroup):
                        outcome = "unverified"
                        missing = list(
                            dict.fromkeys(
                                k
                                for step in plan.steps
                                if step.tool in dynamic
                                for k in dynamic[step.tool][1]["input_schema"]["required"]
                            )
                        )
                        detail = (
                            " Please provide " + " and ".join(missing) + " directly."
                            if missing
                            else " Please clarify the request."
                        )
                        result.update(
                            kind="clarify",
                            answer="I couldn’t verify a unique result for this request." + detail,
                        )
                        return result, revision, pathways.ChainRelease(plan.dependencies)
                    finally:
                        with workspace.connect() as db:
                            workspace.event(
                                db,
                                scope,
                                revision,
                                "widget",
                                "public_plan",
                                {
                                    "steps": len(plan.steps),
                                    "outcome": outcome,
                                    "attempts": attempts,
                                    "latency_ms": round((time.monotonic() - started) * 1000),
                                },
                            )
                if key not in routes or ref not in refs:
                    raise Denied("Lookup unavailable")
                try:
                    reply, release = await pathways.execute(
                        routes[key],
                        refs[ref][2],
                        fields,
                        entries,
                        access,
                        url,
                        credentials,
                        attempts,
                    )
                except (TimeoutError, ExceptionGroup) as error:
                    raise LiveReadError() from error
                return reply, revision, release
        if refs:
            # Rebuild the visible token order with placeholders where private spans occurred.
            terms = []
            position = 0
            for ref, (start, end, _) in refs.items():
                terms.extend(
                    permitted_terms(question[position:start], vocabulary | _SYNTAX, entries)[0]
                )
                terms.append(ref)
                position = end
            terms.extend(permitted_terms(question[position:], vocabulary | _SYNTAX, entries)[0])
        record: dict = {"terms": terms}
        history: list[dict] = []
        state_key = "recent_requests"

        def prepare(callback_context, llm_request):
            # ADK session state contains only completed request descriptors. Keep earlier
            # knowledge text, provider prose, credentials and tool results out of context.
            history.extend(callback_context.state.get(state_key, [])[-3:])
            for turn in reversed(history):
                passage = turn.get("passage")
                if len(selected) < 3 and passage is not None and passage not in selected:
                    selected.append(passage)
            declare_selections(llm_request, entries, matched, selected)
            packet = {
                "terms_in_order": terms,
                "matched_business_terms": matched,
                "unmatched_content_terms": withheld,
                "request_history": history,
                "bot_profile": publication["snapshot"]["prompt"]["context"],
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
            if dynamic:
                indirect = planning.declare(llm_request, dynamic, refs, inputs, history, matched)
                packet["public_plan"] = {
                    "tools": {
                        k: {
                            **(
                                {
                                    "description": v[1].get("operation_summary")
                                    or v[1]["description"],
                                    "answer_fields": planning.answer_choices(v[1], matched),
                                }
                                if k in indirect
                                else {}
                            ),
                            "required_inputs": v[1]["input_schema"]["required"],
                            "input_examples": {
                                param: rule["example"]
                                for param, rule in v[1]["parameters"].items()
                                if rule["required"] and rule.get("example")
                            },
                        }
                        for k, v in dynamic.items()
                    },
                    "supplied": inputs,
                    "search_fields": {
                        k: v.get("unit", "code") for k, v in public_search.FIELDS.items()
                    }
                    if refs
                    else {},
                }
            if refs:
                packet["public_references"] = list(refs)
            if routes and refs:
                packet["lookup_routes"] = {
                    key: {k: route[k] for k in ("lookup", "target", "input", "transfer")}
                    for key, route in routes.items()
                }
            llm_request.contents = [
                types.Content(role="user", parts=[types.Part.from_text(text=json.dumps(packet))])
            ]

        companion: int | None = None

        def check_plan(callback_context, llm_response):
            content = llm_response.content
            if llm_response.partial or not content or not content.parts:
                return None
            calls = _turn_calls(content.parts, entries)
            if calls is None:
                # Never execute a prefix of an incompatible plan, even if the
                # first read is valid. Leave the existing release guard intact.
                if any(
                    p.function_call and p.function_call.name == "decline" for p in content.parts
                ):
                    decline()
                else:
                    result.update(kind="clarify", answer="Please ask for one lookup at a time.")
                generator.usage[-1]["plan_status"] = "incompatible_actions"
                return llm_response.model_copy(
                    update={
                        "content": types.Content(
                            role="model", parts=[types.Part.from_text(text=result["answer"])]
                        )
                    }
                )
            if len(calls) < sum(p.function_call is not None for p in content.parts):
                generator.usage[-1]["plan_status"] = "duplicate_removed"
                return llm_response.model_copy(
                    update={"content": content.model_copy(update={"parts": calls})}
                )
            return None

        def remember(callback_context):
            if record.get("ambiguous_reference"):
                record.pop("passage", None)
            callback_context.state[state_key] = [*history[-2:], record]

        grant: UUID | DelegatedRelease | pathways.ChainRelease | None = None
        used: set[str] = set()
        parts: list[dict] = []

        def cite(passage: int, quote: str) -> dict:
            """Add knowledge that answers a requested detail. Provide its evidence ID and exact
            supporting words. A passage that merely describes a read cannot supply its result.
            """
            if passage not in selected or not quote.strip() or quote not in page.passages[passage]:
                raise Denied("Unknown evidence")
            ids = {passage}
            for group in page.policies:
                if passage in group:
                    ids.update(group)
            if not ids.issubset(selected):
                # A linked qualification fell outside the safe retrieval window.
                return {"completed": False}
            record["passage"] = passage
            evidence_ids = sorted(ids)
            sources = [page.citations[i] for i in evidence_ids] if page.citations else [page.url]
            parts.append(
                {
                    "kind": "knowledge",
                    "text": " ".join(page.passages[i] for i in evidence_ids),
                    "citations": list(dict.fromkeys(sources)),
                }
            )
            return {"completed": True}

        pending_lookups: list[pathways.Pending] = []

        def plan_reads(steps: list[planning.Step]) -> dict:
            """Plan 2-4 ordered public reads, with web_search only for missing inputs.
            Each step has tool, inputs (parameter=source bindings), and fields (exact names).
            Only reference public_references, supplied IDs or earlier step fields.
            """
            nonlocal grant
            try:
                plan = planning.prepare(steps, dynamic, refs, inputs, matched, withheld, terms)
            except (Denied, ValueError, TypeError):
                result.update(
                    kind="clarify",
                    answer="I couldn’t verify how to resolve the inputs. Please provide them directly.",
                )
                return {"completed": True}
            grant = pathways.ChainRelease(plan.dependencies)
            last = plan.steps[-1]
            record["lookup_request"] = {"target": last.tool, "fields": last.fields}
            token = secrets.token_urlsafe(32)
            pending_lookups.append(
                pathways.Pending(
                    token,
                    access,
                    workspace.digest(question),
                    route="",
                    reference="",
                    fields=[],
                    expires=time.monotonic() + 120,
                    plan=plan,
                )
            )
            result.update(
                kind="clarify",
                answer="May I use these public sources? "
                + plan.disclosure
                + " Only confirm if these inputs are public.",
                confirmation=token,
            )
            return {"completed": True}

        def web_search_then_read(
            target: str, bindings: list[str], answer_fields: list[str]
        ) -> dict:
            """Search to fill required inputs for a named subject. Pick one binding per input.
            Use parameter=ref1.search_field for missing inputs, parameter=arg1 for a supplied value.
            answer_fields must answer the visitor question. Never return search inputs as answers.
            """
            return plan_reads(planning.expand(target, bindings, answer_fields))

        def lookup_then_read(route_id: str, reference: str, answer_fields: list[str]) -> dict:
            """Resolve one public reference via a listed lookup route and read the target.
            Use the route ID, an opaque reference from this turn and only target answer fields.
            """
            nonlocal grant
            if route_id not in routes or reference not in refs:
                raise Denied("Invalid lookup plan")
            route = routes[route_id]
            cfg = entries[route["target"]][1]
            fields = focus_fields(
                cfg,
                answer_fields,
                previous=None,
                arguments={},
                matched=matched,
                withheld=withheld,
                terms=terms,
            )
            if not fields:
                result.update(kind="clarify", answer="Which detail would you like me to look up?")
                return {"completed": True}
            term = refs[reference][2]
            grant = pathways.ChainRelease(
                (entries[route["lookup"]][0], entries[route["target"]][0])
            )
            record["lookup_request"] = {"target": route["target"], "fields": fields}
            query, _, qualifier = term.partition(",")
            token = secrets.token_urlsafe(32)
            pending_lookups.append(
                pathways.Pending(
                    token,
                    access,
                    workspace.digest(question),
                    route_id,
                    reference,
                    fields,
                    time.monotonic() + 120,
                )
            )
            detail = f" I’ll check “{qualifier.strip()}” locally." if qualifier else ""
            result.update(
                kind="clarify",
                answer=f"May I send “{query}” to {route['from_origin']} as a public search and use the match at {route['to_origin']}?{detail} Only confirm if the term is public.",
                confirmation=token,
            )
            return {"completed": True}

        def clarify(parameter: str) -> dict:
            """Ask only for a required input that no available public lookup or search can resolve."""
            if not any(
                parameter in cfg.get("input_schema", {}).get("required", [])
                for _, cfg in entries.values()
            ):
                raise Denied("Unknown parameter")
            record["missing_parameter"] = parameter
            result.update(kind="clarify", answer=f"Which {parameter} should I use?")
            return {"completed": True}

        def decline() -> dict:
            """Decline an unrelated or prohibited task. Do not combine with other actions."""
            result.update(
                answer="I can only answer questions about this business and its approved read-only services."
            )
            return {"completed": True}

        def clarify_reference() -> dict:
            """Ask the visitor to identify the earlier request or option they mean."""
            record["ambiguous_reference"] = True
            result.update(kind="clarify", answer="Which earlier request or option do you mean?")
            return {"completed": True}

        ambiguous = False
        answer_fields: list[str] = []

        def before(tool, args, tool_context):
            nonlocal ambiguous, companion
            if tool.name not in entries and tool.name not in {
                "cite",
                "lookup_then_read",
                "plan_reads",
                "web_search_then_read",
                "clarify",
                "clarify_reference",
                "decline",
            }:
                raise Denied("Unknown tool")
            # History cannot authorize a new read or citation when every new
            # content term was withheld. A fresh public subject can only start
            # another explicit confirmation, never a replay of the previous read.
            new_subject = (
                tool.name in {"lookup_then_read", "plan_reads", "web_search_then_read"}
                and refs
                and history
                and history[-1].get("lookup_request")
            )
            if withheld and not matched and not supplied and not new_subject:
                ambiguous = True
                tool_context.actions.skip_summarization = True
                return decline()
            category = "live" if tool.name in entries else "local"
            if tool.name in {
                "decline",
                "clarify",
                "clarify_reference",
                "lookup_then_read",
                "plan_reads",
                "web_search_then_read",
            }:
                if used:
                    raise Denied("Turn limit reached")
                used.add("live")
            if category in used or len(used) >= 2:
                raise Denied("Turn limit reached")
            used.add(category)
            if category == "live":
                config = entries[tool.name][1]
                # This turn-local presentation choice must never reach an MCP
                # argument, a future request descriptor or the upstream API.
                source = args.pop(selection_key(config, "also_cite"), "none")
                if source != "none":
                    companion = next((i for i in selected if str(i) == source), None)
                    if companion is None:
                        raise Denied("Unknown evidence")
                if any(isinstance(v, str) and v in refs for v in args.values()):
                    ambiguous = True
                    result.update(
                        kind="clarify",
                        answer="I need verified inputs for this read. Please provide "
                        + " and ".join(config["input_schema"]["required"])
                        + ".",
                    )
                    tool_context.actions.skip_summarization = True
                    return {"completed": True}
                # This presentation argument has no authority over MCP or upstream requests.
                requested = args.pop(selection_key(config), None)
                previous = history[-1].get("read") if history else None
                answer_fields.extend(
                    focus_fields(
                        config,
                        requested,
                        previous=previous if previous and previous["name"] == tool.name else None,
                        arguments=args,
                        matched=matched,
                        withheld=withheld,
                        terms=terms,
                    )
                )
                if not answer_fields:
                    ambiguous = True
                    result.update(
                        kind="clarify", answer="Which detail would you like me to look up?"
                    )
                    tool_context.actions.skip_summarization = True
                    return {"completed": True}
            if category == "live" and not validate_turn_arguments(
                tool.name, args, supplied, keywords, history, terms
            ):
                ambiguous = True
                clarify_reference()
                tool_context.actions.skip_summarization = True
                return {"completed": True}  # A callback result bypasses MCP dispatch.
            if category == "live":
                credentials[auth] = TurnAccess(
                    access, bindings, entries[tool.name][0], tuple(answer_fields)
                )
            return None

        def after(tool, args, tool_context, tool_response):
            nonlocal grant
            tool_context.actions.skip_summarization = True
            if ambiguous:
                return {"completed": True}
            if tool.name in entries:
                data = tool_response.get("structuredContent") or {}
                attempts = data.get("read_attempts", [])
                if attempts:
                    generator.usage[-1]["read_attempts"] = attempts
                if tool_response.get("isError") or not data:
                    if data.get("code") == "access_denied":
                        raise Denied("API authorization denied")
                    raise LiveReadError()
                grant = UUID(data["grant"])
                if grant != entries[tool.name][0]:
                    raise Denied("Grant changed")
                if entries[tool.name][1].get("delegated"):
                    grant = DelegatedRelease(grant, data["binding"])
                record["read"] = {
                    "name": tool.name,
                    "arguments": dict(args),
                    "fields": answer_fields,
                }
                sources = [tool.name]
                cfg = entries[tool.name][1]
                if cfg.get("attribution"):
                    sources.append(
                        " · ".join(filter(None, [cfg["attribution"], cfg.get("license")]))
                    )
                    sources.append(cfg["origin"])
                text = render_live(cfg, answer_fields, data["data"], data.get("units"))
                parts.append({"kind": "live", "text": text, "citations": sources})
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
                        {"terms_in_order": terms},
                        (PROMPTS / "chat.txt").read_text(),
                        tools=[
                            toolset,
                            cite,
                            clarify,
                            clarify_reference,
                            decline,
                            *([lookup_then_read] if refs and routes else []),
                            *([plan_reads] if dynamic else []),
                            *([web_search_then_read] if dynamic and refs else []),
                        ],
                        before_model=prepare,
                        after_model=check_plan,
                        after_agent=remember,
                        conversation=conversation,
                        before_tool=before,
                        after_tool=after,
                    )
                if "confirmation" in result:
                    if len(self.pending) >= 256:
                        self.pending.pop(next(iter(self.pending)))
                    self.pending[viewer] = pending_lookups[0]
            finally:
                self.headers.pop(conversation[2], None)
                credentials.pop(auth, None)
        if ambiguous:
            return result, revision, None
        if grant and companion is not None and "local" not in used:
            # Reuse the same policy expansion and provenance as an explicit
            # citation. The model selects an ID. Only the server supplies text.
            cite(companion, page.passages[companion])
        if parts:
            result.update(
                kind="combined" if len(parts) == 2 else "live" if grant else "static",
                answer=" ".join(part["text"] for part in parts),
                citations=[source for part in parts for source in part["citations"]],
                parts=parts,
            )
        return result, revision, grant
