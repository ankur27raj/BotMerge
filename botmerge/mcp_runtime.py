"""Private MCP integration server. The first slice accepts public-read manifests only."""

import asyncio
import json
from contextlib import asynccontextmanager

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.routing import Route

from .contracts import build_target, project
from .policy import Denied, Registry, Scope, ViewerAccess
from .transport import Origin, fetch


def app_for(registry: Registry, tenants: dict, origins: dict[tuple[Scope, str], Origin]):
    server = Server("botmerge")
    manager = StreamableHTTPSessionManager(
        app=server, json_response=True, stateless=True, max_request_body_size=16384
    )

    def current() -> Scope:
        request = server.request_context.request
        if request is None:
            raise Denied("Missing authenticated request")
        return request.state.bot_scope

    @server.list_tools()
    async def list_tools():
        entries = await asyncio.to_thread(registry.active, current())
        return [
            types.Tool(
                name=name,
                description=config["description"],
                inputSchema=config.get(
                    "input_schema",
                    {"type": "object", "properties": {}, "additionalProperties": False},
                ),
            )
            for name, (_, config) in entries.items()
        ]

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict):
        scope = current()
        request = server.request_context.request
        if request is None:
            raise Denied("Missing authenticated request")
        viewer = request.state.viewer_access

        def execute():
            entry = registry.active(scope).get(name)
            if not entry:
                raise Denied()
            grant, cfg = entry
            if cfg.get("method", "GET") != "GET":
                raise Denied()
            origin = origins[scope, cfg["source"]]
            if cfg.get("origin", origin.url) != origin.url:
                raise Denied()
            data = fetch(
                origin,
                build_target(cfg, arguments),
                cfg.get("media_type", "application/json"),
                admit=lambda send: registry.admit(scope, grant, send, viewer=viewer),
            )
            payload = json.loads(data)
            filtered = project(cfg, payload)
            return {"data": filtered, "grant": str(grant)}

        try:
            return await asyncio.to_thread(execute)
        except Exception:  # noqa: BLE001 -- redact errors at the MCP disclosure boundary
            # Upstream response text and credential-bearing exceptions must stay internal.
            return types.CallToolResult(
                isError=True,
                content=[types.TextContent(type="text", text="Tool unavailable or unauthorized")],
            )

    class Endpoint:
        async def __call__(self, scope, receive, send):
            headers = Headers(scope=scope)
            owner_scope = tenants.get(headers.get("authorization", ""))
            if not owner_scope or headers.get("origin"):
                await Response(status_code=403)(scope, receive, send)
                return
            viewer = owner_scope if isinstance(owner_scope, ViewerAccess) else None
            scope.setdefault("state", {}).update(
                bot_scope=viewer.scope if viewer else owner_scope, viewer_access=viewer
            )
            await manager.handle_request(scope, receive, send)

    @asynccontextmanager
    async def lifespan(app):
        async with manager.run():
            yield

    return Starlette(
        routes=[Route("/mcp", Endpoint(), methods=["POST", "GET", "DELETE"])], lifespan=lifespan
    )
