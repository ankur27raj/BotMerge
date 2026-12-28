"""Local owner and admitted widget HTTP interfaces."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import Headers, MutableHeaders

from . import installation, settings, source_admin
from .chat import answer
from .contracts import MAX_PROJECTION
from .pathways import ChainRelease, suggestions
from .policy import DelegatedRelease, Denied, Scope, ViewerAccess
from .transport import LiveReadError
from .workspace import Conflict, Missing, RateLimited, Workspace


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Input):
    password: str = Field(min_length=1, max_length=256, repr=False)
    username: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$")


class Signup(Input):
    username: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$")
    password: str = Field(min_length=12, max_length=256, repr=False)


class ProviderKey(Input):
    key: str | None = Field(max_length=512, repr=False)
    billing_disabled: Literal[True]


class Password(Input):
    password: str = Field(min_length=12, max_length=256)


class ChangePassword(Password):
    current: str = Field(min_length=1, max_length=256)


class Document(Input):
    name: str = Field(max_length=120)
    content: str = Field(max_length=699052)


class Website(Input):
    website: str = Field(max_length=300)


class SourceRegistration(Website):
    expected_version: int | None = Field(default=None, ge=1)
    validation: str | None = Field(default=None, max_length=6000)
    source: str = Field(max_length=32)
    origin: str = Field(max_length=300)
    spec: str = Field(max_length=1048576)
    authorized: Literal[True]


class Create(Input):
    description: str = Field(default="", max_length=500)
    documents: list[Document] = Field(default_factory=list, max_length=3)
    name: str = Field(min_length=1, max_length=80)
    website: str = Field(default="", max_length=300)
    endpoint: str = Field(default="", max_length=500)
    docs_url: str = Field(default="", max_length=500)
    lookup_endpoint: str = Field(default="", max_length=500)
    lookup_docs_url: str = Field(default="", max_length=500)
    spec: str = Field(default="", max_length=1048576)
    source_name: str = Field(default="api", max_length=32)
    sources: list[str] = Field(default_factory=list, max_length=8)
    authorized: Literal[True]
    request_id: str | None = Field(default=None, max_length=36)


class Revision(Input):
    revision: int = Field(ge=1)


class Installation(Revision):
    action: Literal["start", "verify", "disconnect"]
    origin: str = Field(default="", max_length=300)


class Publication(Revision):
    dynamic_reads: bool = False
    routes: list[str] = Field(default_factory=list, max_length=8)


class Rollback(Revision):
    target: int = Field(ge=1)


class KnowledgeUpdate(Revision):
    documents: list[Document] | None = Field(default=None, max_length=3)


class Capability(Revision):
    id: str = Field(max_length=100)


class Decision(Capability):
    decision: Literal["approved", "rejected"]
    fields: list[str] | None = Field(default=None, min_length=1, max_length=MAX_PROJECTION)
    attest: bool
    clarification: str = Field(default="", max_length=500)


class AddSource(Revision):
    source: str = Field(max_length=64)
    authorized: Literal[True]


class SourceEdit(Revision):
    action: Literal["add", "replace", "remove"]
    source: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    authorized: Literal[True]
    endpoint: str = Field(default="", max_length=500)
    docs_url: str = Field(default="", max_length=500)
    spec: str = Field(default="", max_length=1048576)
    validation: str = Field(default="", max_length=6000)


class ServiceEdit(Revision):
    source: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    authorized: Literal[True]
    flow: str = Field(default="", max_length=64)
    client_id: str = Field(default="", max_length=256, repr=False)
    client_secret: str = Field(default="", max_length=2048, repr=False)
    disconnect: bool = False


class Admission(Input):
    invite: str | None = Field(default=None, max_length=240)


class Binding(Input):
    grant: str = Field(min_length=36, max_length=36)


class HostBinding(Binding):
    assertion: str = Field(max_length=3000)
    access_token: str = Field(max_length=3000)


class HostCallback(Input):
    nonce: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")
    assertion: str = Field(max_length=3000)
    access_token: str = Field(max_length=3000)


class Message(Input):
    confirmation: str = Field(default="", max_length=64)
    question: str = Field(min_length=1, max_length=500)


class BrowserBoundary:
    def __init__(self, app, base):
        self.app, self.base = app, base

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if headers.get("host") != urlsplit(self.base).netloc:
            return await Response(status_code=403)(scope, receive, send)
        if scope["method"] == "POST":
            host_callback = scope["path"] == "/v1/bridge/bindings"
            caller_allowed = (
                "origin" not in headers and "cookie" not in headers
                if host_callback
                else headers.get("origin") == self.base
            )
            if (
                not caller_allowed
                or headers.get("content-type", "").split(";")[0] != "application/json"
            ):
                return await Response(status_code=403)(scope, receive, send)
            length = headers.get("content-length", "")
            limit = {"/v1/bots": 4400000, "/v1/sources": 2200000}.get(scope["path"], 8192)
            if scope["path"].startswith("/v1/bots/") and scope["path"].endswith(
                ("/knowledge", "/contracts")
            ):
                limit = 2300000
            if not length.isdigit() or len(length) > 7 or int(length) > limit:
                return await Response(status_code=413)(scope, receive, send)

        async def bounded_send(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out["Cache-Control"] = "no-store"
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "strict-origin-when-cross-origin"
                out.setdefault(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
                )
            await send(message)

        await self.app(scope, receive, bounded_send)


class PublishedAnswer(JSONResponse):
    """Buffer the answer. Order the ASGI writer handoff with publication changes."""

    def __init__(self, data, workspace, scope, revision, grant, token):
        super().__init__(data)
        self.workspace, self.scope, self.revision, self.grant, self.session = (
            workspace,
            scope,
            revision,
            grant,
            workspace.digest(token),
        )

    async def __call__(self, scope, receive, send):
        ctx = self.scope
        async with await psycopg.AsyncConnection.connect(self.workspace.registry.dsn) as db:
            await db.execute("SET LOCAL lock_timeout = '2s'")
            await db.execute(
                "SELECT 1 FROM bm_scope WHERE tenant=%s AND bot=%s FOR UPDATE",
                (ctx.tenant, ctx.bot),
            )
            current = await db.execute(
                """SELECT s.expires_at FROM bm_workspace w JOIN bm_viewer s USING(tenant,bot)
                 WHERE w.tenant=%s AND w.bot=%s AND w.published_revision=%s
                 AND s.digest=%s AND s.expires_at>clock_timestamp() FOR SHARE OF s""",
                (ctx.tenant, ctx.bot, self.revision, self.session),
            )
            viewer = await current.fetchone()
            allowed = bool(viewer)
            if allowed and isinstance(self.grant, ChainRelease):
                current = await db.execute(
                    """SELECT count(*) FROM bm_grant WHERE tenant=%s AND bot=%s AND id=ANY(%s)
                    AND active AND NOT config ? 'delegated' AND NOT config ? 'service'""",
                    (ctx.tenant, ctx.bot, list(self.grant.grants)),
                )
                count = await current.fetchone()
                allowed = bool(count and count[0] and count[0] == len(self.grant.grants))
            elif allowed and self.grant:
                dependency = self.grant if isinstance(self.grant, DelegatedRelease) else None
                grant_id = dependency.grant if dependency else self.grant
                current = await db.execute(
                    "SELECT config ? 'delegated',config->'service' FROM bm_grant WHERE tenant=%s AND bot=%s AND id=%s AND active",
                    (ctx.tenant, ctx.bot, grant_id),
                )
                active = await current.fetchone()
                allowed = bool(active)
                if active and active[1]:
                    try:
                        self.workspace.registry.services.current(active[1])
                    except Denied:
                        allowed = False
                if active and active[0]:
                    access = ViewerAccess(ctx, self.session, self.revision)
                    try:
                        allowed = (
                            dependency is not None
                            and self.workspace.registry.broker.binding(access, grant_id)
                            == dependency.binding
                        )
                    except Denied:
                        allowed = False
            if allowed and viewer:
                # Transaction time can precede a wait on publication or viewer
                # locks. Check wall time again at the buffered writer boundary.
                valid = await db.execute("SELECT clock_timestamp() < %s", (viewer[0],))
                row = await valid.fetchone()
                allowed = bool(row and row[0])
            if not allowed:
                return await JSONResponse(
                    {"detail": "Publication or access changed"}, status_code=409
                )(scope, receive, send)
            async with asyncio.timeout(1):
                await super().__call__(scope, receive, send)


def make_dashboard(
    workspace: Workspace,
    base: str,
    owner_name: str,
    mcp_url: str,
    credentials: dict,
    origins: dict,
    assets: Path,
    *,
    start_worker=True,
    open_dashboard=False,
    allow_setup=False,
    accounts=False,
    allow_signup=False,
):
    if accounts and (open_dashboard or allow_setup):
        raise ValueError("Named accounts require an initialized, password-protected workspace")
    local_owner = None
    if open_dashboard:
        if urlsplit(base).hostname != "127.0.0.1":
            raise ValueError("Shared dashboard requires a loopback origin")
        with workspace.connect() as db:
            local_owner = db.execute(
                "SELECT tenant, name FROM bm_owner WHERE name=%s", (owner_name,)
            ).fetchone()
        if not local_owner:
            raise ValueError("Local workspace owner is missing")

    cookie = "bm_owner_session"
    login_attempts: deque[float] = deque()
    account_attempts: deque[float] = deque()
    registrations: deque[float] = deque()
    # Bound simultaneous Argon2 allocations on a single small instance.
    auth_lock = asyncio.Lock()

    async def worker(stop):
        while not stop.is_set():
            done = await asyncio.to_thread(workspace.work_one)
            if not done:
                try:
                    await asyncio.wait_for(stop.wait(), 0.35)
                except TimeoutError:
                    pass

    @asynccontextmanager
    async def lifespan(app):
        stop = asyncio.Event()
        task = asyncio.create_task(worker(stop)) if start_worker else None
        try:
            yield
        finally:
            if workspace.runtime:
                await workspace.runtime.close()
            stop.set()
            if task:
                await task

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    app.add_middleware(BrowserBoundary, base=base)

    @app.exception_handler(Missing)
    async def missing(request, exc):
        return JSONResponse({"detail": "Chatbot unavailable"}, status_code=404)

    @app.exception_handler(Denied)
    async def denied(request, exc):
        return JSONResponse({"detail": "Access denied"}, status_code=403)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request or review decision"}, status_code=422)

    def owner(request: Request):
        if local_owner:
            if not request.client or request.client.host != "127.0.0.1":
                raise Denied()
            return local_owner
        identity = workspace.owner(request.cookies.get(cookie, ""))
        if not identity:
            raise HTTPException(401, "Sign in to continue")
        return identity

    require_owner = Depends(owner)

    def throttle(attempts=login_attempts, limit=8):
        if local_owner:
            raise HTTPException(404)
        now = monotonic()
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= limit:
            raise HTTPException(
                429, "Too many attempts. Try again in a minute.", headers={"Retry-After": "60"}
            )
        attempts.append(now)

    def can_setup(request):
        if (
            not allow_setup
            or local_owner
            or urlsplit(base).hostname != "127.0.0.1"
            or not request.client
            or request.client.host != "127.0.0.1"
        ):
            return False
        with workspace.connect() as db:
            return not db.execute("SELECT 1 FROM bm_owner LIMIT 1").fetchone()

    @app.get("/v1/setup")
    def setup_state(request: Request):
        if accounts:
            return {"available": False, "accounts": True, "signup": allow_signup}
        return {"available": can_setup(request)}

    @app.post("/v1/setup")
    async def setup(body: Password, request: Request):
        if not can_setup(request):
            raise Denied()
        throttle()
        async with auth_lock:
            await asyncio.to_thread(workspace.create_owner, owner_name, body.password)
            return await sign_in(owner_name, body.password)

    @app.post("/v1/signup")
    async def signup(body: Signup):
        if not accounts or not allow_signup:
            raise Denied()
        throttle(registrations, 4)
        name = body.username.lower()
        if name == owner_name.casefold():
            raise Conflict("Choose a different username.")
        async with auth_lock:
            try:
                await asyncio.to_thread(workspace.create_owner, name, body.password)
            except Conflict:
                raise Conflict("Username unavailable. Sign in or choose another.") from None
            return await sign_in(name, body.password)

    @app.post("/v1/password")
    async def change_password(body: ChangePassword, user=require_owner):
        throttle(login_attempts if user["name"] == owner_name else account_attempts)
        async with auth_lock:
            await asyncio.to_thread(
                workspace.change_password, user["tenant"], body.current, body.password
            )
            return await sign_in(user["name"], body.password)

    @app.post("/v1/provider")
    def provider(body: ProviderKey, user=require_owner):
        if local_owner or not workspace.key_directory or not workspace.runtime:
            raise Denied()
        settings.store_key(workspace.key_directory / str(user["tenant"]), body.key)
        return {"ok": True}

    def provider_status(user):
        if local_owner or not workspace.key_directory or not workspace.runtime:
            return None
        try:
            if settings.read_private(workspace.key_directory / str(user["tenant"])):
                return "workspace"
            if settings.gemini_key():
                return "inherited"
        except ValueError:
            return "unreadable"
        return "missing"

    @app.post("/v1/login")
    async def login(body: Login):
        name = owner_name
        if body.username is not None:
            if not accounts or body.username.lower() == owner_name.casefold():
                raise HTTPException(401, "Sign-in failed")
            name = body.username.lower()
        throttle(login_attempts if name == owner_name else account_attempts)
        async with auth_lock:
            return await sign_in(name, body.password)

    async def sign_in(name, password):
        token = await asyncio.to_thread(workspace.login, name, password)
        if not token:
            raise HTTPException(401, "Sign-in failed")
        response = JSONResponse({"owner": name})
        response.set_cookie(
            cookie,
            token,
            httponly=True,
            samesite="strict",
            secure=base.startswith("https:"),
            path="/v1",
            max_age=28800,
        )
        return response

    @app.post("/v1/logout")
    def logout(request: Request, user=require_owner):
        if local_owner:
            raise HTTPException(404)
        workspace.logout(request.cookies[cookie])
        response = JSONResponse({"ok": True})
        response.delete_cookie(cookie, path="/v1")
        return response

    @app.get("/v1/me")
    def me(user=require_owner):
        return {
            "owner": user["name"],
            "open_dashboard": open_dashboard,
            "provider": provider_status(user),
            "tenant": str(user["tenant"]),
            "sites": [
                {
                    "url": s.origin.url,
                    "sources": list(s.sources),
                    "versions": {
                        name: source.version for name, source in s.sources.items() if source.version
                    },
                }
                for s in workspace.sites_for(user["tenant"]).values()
            ],
        }

    @app.get("/v1/bots")
    def listing(user=require_owner):
        return workspace.summaries(user["tenant"])

    def detail(scope):
        r = workspace.get(scope)
        public = r["published_revision"] is not None
        active = workspace.registry.active(scope) if public else {}
        proposals = []
        for src, items in r["mapped"].items():
            for p in items:
                m = p["manifest"] or {}
                evidence = m.get("operation_summary", "")
                if m.get("journey") is not None:
                    evidence = r["profile"]["journeys"][m["journey"]]["quote"]
                review = None
                if (
                    r["stage"] == "review"
                    and "operation_summary" in m
                    and p["decision"] != "approved"
                ):
                    review = {
                        "fields": sorted(m["response_fields"]),
                        "links": m.get("field_selectors", {}),
                        "limits": {
                            name: [rule["minimum"], rule["maximum"]]
                            for name, rule in m.get("selectors", {}).items()
                        },
                        "maximum": MAX_PROJECTION,
                    }
                proposals.append(
                    {
                        "id": p["id"],
                        "source": src,
                        "origin": m.get("origin"),
                        "path": m.get("base_path", "") + p["path"],
                        "status": p["status"],
                        "decision": p["decision"],
                        "clarification": p.get("clarification", ""),
                        "active": m.get("name") in active,
                        "reason": p["reason"],
                        "fields": m.get("proposed_fields", []),
                        "review": review,
                        "unit_sources": m.get("unit_sources", {}),
                        "fixed_query": m.get("fixed_query", {}),
                        "description": m.get("operation_summary")
                        or m.get("description")
                        or p.get("inventory", {}).get("description", ""),
                        "delegated": bool(m.get("delegated")),
                        "chainable": bool(
                            m.get("response_fields")
                            and not m.get("delegated")
                            and not m.get("service")
                        ),
                        "inputs": p.get("inventory", {}).get("inputs", []),
                        "auth": p.get("inventory", {}).get("auth", []),
                        "method": p["method"],
                        "evidence": evidence,
                    }
                )
        return {
            "id": r["bot"],
            "name": r["name"],
            "website": r["website"],
            "sources": r["sources"],
            "connections": source_admin.describe(workspace, scope, r),
            "routes": suggestions(r["mapped"]) if r["stage"] == "review" else {},
            "source_warning": " ".join(
                filter(
                    None, (r["collected"].get(k, {}).get("warning", "") for k in ("api", "lookup"))
                )
            ),
            "documents": [doc["name"] for doc in r["documents"]],
            "stage": r["stage"],
            "revision": r["revision"],
            "published": public,
            "profile": r["profile"],
            "proposals": proposals,
            "active_tools": [
                {"name": name, "id": str(grant)} for name, (grant, _) in active.items()
            ],
            "published_revision": r["published_revision"],
            "versions": workspace.versions(scope),
            "error": r["error"],
            "widget_url": f"{base}/widget/{scope.bot}" if public else None,
            "installation": {
                "origin": r["installation"]["origin"],
                "verified": installation.active(r["installation"]),
            }
            if r["installation"]
            else None,
            "embed": installation.snippet(base, scope.bot, r["installation"])
            if public and (r["installation"] or r["website"] in workspace.sites)
            else None,
            # Never send a viewer invitation to an arbitrary registered website.
            "host_url": f"{r['website']}/?bot={scope.bot}#bm-invite={workspace.invite(scope, r['published_revision'], r['website'])}"
            if public and r["website"] in workspace.sites
            else None,
        }

    @app.post("/v1/bots/{bot}/installation")
    def install(bot: UUID, body: Installation, user=require_owner):
        if local_owner:
            raise Denied()
        scope = Scope(user["tenant"], bot)
        installation.change(
            workspace, scope, user["name"], base, body.revision, body.action, body.origin
        )
        return detail(scope)

    @app.post("/v1/bots/{bot}/invite")
    def invitation(bot: UUID, body: Revision, user=require_owner):
        if local_owner:
            raise Denied()
        return installation.invite_link(workspace, Scope(user["tenant"], bot), body.revision)

    @app.post("/v1/sites")
    def register_site(body: Website, user=require_owner):
        return workspace.register_site(user["tenant"], body.website)

    @app.post("/v1/sources")
    def register(body: SourceRegistration, user=require_owner):
        return workspace.register_source(
            user["tenant"],
            body.website,
            body.source,
            body.origin,
            body.spec,
            user["name"],
            body.validation,
            body.expected_version,
        )

    @app.post("/v1/bots", status_code=201)
    def create(body: Create, user=require_owner):
        return detail(
            workspace.create(
                user["tenant"],
                body.name,
                body.website,
                body.sources,
                user["name"],
                UUID(body.request_id) if body.request_id is not None else None,
                body.description,
                [doc.model_dump() for doc in body.documents],
                endpoint=body.endpoint,
                docs_url=body.docs_url,
                lookup_endpoint=body.lookup_endpoint,
                lookup_docs_url=body.lookup_docs_url,
                spec=body.spec,
                source_name=body.source_name,
            )
        )

    @app.get("/v1/bots/{bot}")
    def get(bot: UUID, user=require_owner):
        return detail(Scope(user["tenant"], bot))

    @app.post("/v1/bots/{bot}/decisions")
    def decide(bot: UUID, body: Decision, user=require_owner):
        scope = Scope(user["tenant"], bot)
        workspace.change(
            scope,
            body.revision,
            user["name"],
            "decision",
            candidate=body.id,
            decision=body.decision,
            fields=body.fields,
            attest=body.attest,
            clarification=body.clarification,
        )
        return detail(scope)

    @app.get("/v1/bots/{bot}/knowledge")
    def preview_knowledge(bot: UUID, user=require_owner):
        row = workspace.get(Scope(user["tenant"], bot))
        page = row["page"] or {}
        return [
            {"text": passage, "source": citation}
            for passage, citation in zip(
                page.get("passages", []),
                page.get("citations") or [page.get("url")] * len(page.get("passages", [])),
                strict=True,
            )
        ]

    @app.post("/v1/bots/{bot}/knowledge")
    def refresh_knowledge(bot: UUID, body: KnowledgeUpdate, user=require_owner):
        scope = Scope(user["tenant"], bot)
        workspace.change(
            scope,
            body.revision,
            user["name"],
            "knowledge",
            documents=None
            if body.documents is None
            else [doc.model_dump() for doc in body.documents],
        )
        return detail(scope)

    @app.post("/v1/bots/{bot}/revoke")
    def revoke(bot: UUID, body: Capability, user=require_owner):
        scope = Scope(user["tenant"], bot)
        workspace.change(scope, body.revision, user["name"], "revoke", candidate=body.id)
        return detail(scope)

    @app.post("/v1/bots/{bot}/contracts")
    def manage_source(bot: UUID, body: SourceEdit, user=require_owner):
        scope = Scope(user["tenant"], bot)
        source_admin.edit(workspace, scope, user["name"], body)
        return detail(scope)

    @app.post("/v1/bots/{bot}/service")
    def manage_identity(bot: UUID, body: ServiceEdit, user=require_owner):
        if local_owner:
            raise Denied()
        scope = Scope(user["tenant"], bot)
        source_admin.authenticate(workspace, scope, user["name"], body)
        return detail(scope)

    @app.post("/v1/bots/{bot}/sources")
    def add(bot: UUID, body: AddSource, user=require_owner):
        scope = Scope(user["tenant"], bot)
        workspace.change(
            scope,
            body.revision,
            user["name"],
            "sources",
            source=body.source,
            attest=body.authorized,
        )
        return detail(scope)

    @app.post("/v1/bots/{bot}/withdraw")
    def withdraw(bot: UUID, body: Capability, user=require_owner):
        scope = Scope(user["tenant"], bot)
        workspace.change(scope, body.revision, user["name"], "withdraw", candidate=body.id)
        return detail(scope)

    @app.post("/v1/bots/{bot}/rollback")
    def rollback(bot: UUID, body: Rollback, user=require_owner):
        scope = Scope(user["tenant"], bot)
        workspace.change(scope, body.revision, user["name"], "rollback", target=body.target)
        return detail(scope)

    @app.post("/v1/bots/{bot}/{action}")
    def change(
        bot: UUID,
        action: Literal["retry", "continue", "publish", "unpublish"],
        body: Publication,
        user=require_owner,
    ):
        scope = Scope(user["tenant"], bot)
        workspace.change(
            scope,
            body.revision,
            user["name"],
            action,
            routes=body.routes,
            dynamic_reads=body.dynamic_reads,
        )
        return detail(scope)

    @app.post("/v1/widget/{bot}/sessions")
    def admission(bot: UUID, body: Admission, request: Request):
        preview = owner(request)["tenant"] if local_owner and not body.invite else None
        return {
            "token": workspace.admit_viewer(
                bot, body.invite, request.cookies.get(cookie, ""), preview_tenant=preview
            )
        }

    def current_viewer(bot, request):
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            raise Denied()
        token = auth[7:]
        scope = workspace.viewer(bot, token)
        return ViewerAccess(
            scope, workspace.digest(token), workspace.publication(scope)["revision"]
        )

    @app.get("/v1/widget/{bot}/connections")
    def connections(bot: UUID, request: Request):
        access = current_viewer(bot, request)
        return [
            {
                "grant": str(grant),
                "source": cfg["source"],
                "website": cfg["delegated"]["website"],
                "connected": workspace.registry.broker.available(access, grant),
                "expires_at": workspace.registry.broker.expires_at(access, grant),
            }
            for grant, cfg in workspace.registry.active(access.scope).values()
            if cfg.get("delegated")
        ]

    def binding_policy(bot, request, reference):
        access = current_viewer(bot, request)
        grant = UUID(reference)
        for current, cfg in workspace.registry.active(access.scope).values():
            if current == grant and cfg.get("delegated"):
                return access, grant, cfg["delegated"]
        raise Denied()

    @app.post("/v1/widget/{bot}/challenge")
    def challenge(bot: UUID, body: Binding, request: Request):
        access, grant, _ = binding_policy(bot, request, body.grant)
        return {"nonce": workspace.registry.broker.challenge(access, grant)}

    @app.post("/v1/widget/{bot}/bind")
    def bind(bot: UUID, body: HostBinding, request: Request):
        access, grant, policy = binding_policy(bot, request, body.grant)
        workspace.registry.admit(
            access.scope,
            grant,
            lambda: workspace.registry.broker.bind(
                access, grant, policy, body.assertion, body.access_token
            ),
            viewer=access,
        )
        return {"connected": True}

    @app.post("/v1/bridge/bindings")
    def host_callback(body: HostCallback):
        access, grant = workspace.registry.broker.pending(body.nonce)
        for current, cfg in workspace.registry.active(access.scope).values():
            if current == grant and cfg.get("delegated"):
                workspace.registry.admit(
                    access.scope,
                    grant,
                    partial(
                        workspace.registry.broker.bind,
                        access,
                        grant,
                        cfg["delegated"],
                        body.assertion,
                        body.access_token,
                    ),
                    viewer=access,
                )
                return {"connected": True}
        raise Denied()

    @app.post("/v1/widget/{bot}/disconnect")
    def disconnect(bot: UUID, body: Binding, request: Request):
        access, grant, _ = binding_policy(bot, request, body.grant)
        with workspace.registry.guard(access.scope):
            workspace.registry.broker.disconnect(access, grant)
        return {"connected": False}

    @app.post("/v1/widget/{bot}/messages")
    async def message(bot: UUID, body: Message, request: Request):
        # Use the public pointer first so an unpublished frame sees the same 404 as new loads.
        with workspace.connect() as db:
            if not db.execute(
                "SELECT 1 FROM bm_workspace WHERE bot=%s AND published_revision IS NOT NULL", (bot,)
            ).fetchone():
                raise Missing()
        authorization = request.headers.get("authorization", "")
        if not authorization.startswith("Bearer "):
            raise Denied("Widget admission required")
        token = authorization[7:]
        scope = workspace.viewer(bot, token)
        workspace.publication(scope)
        try:
            with workspace.chat_turn(scope, workspace.digest(token)):
                data, revision, grant = await answer(
                    workspace,
                    scope,
                    body.question,
                    mcp_url,
                    credentials,
                    origins,
                    workspace.digest(token).hex(),
                    **({"confirmation": body.confirmation} if body.confirmation else {}),
                )
                return PublishedAnswer(data, workspace, scope, revision, grant, token)
        except LiveReadError:
            raise HTTPException(
                503,
                "I couldn’t get a verified answer from the live data source. Please try again shortly.",
            ) from None
        except RateLimited:
            raise HTTPException(
                429, "Chat limit reached. Try again in one minute.", headers={"Retry-After": "60"}
            ) from None
        except (Missing, Conflict, Denied):
            raise
        except Exception:  # noqa: BLE001 -- SDK details can include sensitive request data
            raise HTTPException(503, "Answer unavailable. Please try again later.") from None

    @app.get("/widget/{bot}")
    def widget(bot: UUID):
        with workspace.connect() as db:
            row = db.execute(
                "SELECT website,installation FROM bm_workspace WHERE bot=%s AND published_revision IS NOT NULL",
                (bot,),
            ).fetchone()
        if not row:
            raise Missing()
        allowed = [row["website"]] if row["website"] in workspace.sites else []
        if installation.active(row["installation"]):
            allowed.append(row["installation"]["origin"])
        hosts = " ".join(allowed)
        return FileResponse(
            assets / "index.html",
            headers={
                "Content-Security-Policy": f"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self' {hosts}; object-src 'none'; base-uri 'none'"
            },
        )

    @app.get("/")
    def index():
        return FileResponse(assets / "index.html")

    @app.get("/embed.js")
    def loader():
        return FileResponse(assets / "embed.js", media_type="application/javascript")

    app.mount("/assets", StaticFiles(directory=assets / "assets"), name="assets")
    return app
