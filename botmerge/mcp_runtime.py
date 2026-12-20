"""Private MCP gateway for approved public and identity-bound reads."""

import asyncio
import json
import re
import time
from contextlib import asynccontextmanager

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.routing import Route

from . import public_search
from .contracts import build_target, project
from .policy import Denied, Registry, Scope, TurnAccess
from .transport import FetchDenied, Origin, fetch


def approved_units(config, payload):
    """Read only reviewed unit paths on public GETs. Ignore absent or malformed labels."""
    units: dict[str, str] = {}
    if config.get("delegated") or config.get("service"):
        return units
    for key, path in config.get("unit_sources", {}).items():
        if key not in config["fields"]:
            continue
        value = payload
        for segment in path.split("."):
            value = value.get(segment) if isinstance(value, dict) else None
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z°µμ%‰²³/·⁻¹-]{1,12}", value):
            units[key] = value
    return units


def _public_read(origin, target, media_type, admit, attempts):
    """One retry for a transient public read, within the original five-second budget."""
    deadline = time.monotonic() + 5
    for index in range(2):
        try:
            data = fetch(origin, target, media_type, admit=admit, deadline=deadline)
        except (TimeoutError, ConnectionError, FetchDenied) as error:
            if isinstance(error, FetchDenied):
                attempts.append(
                    f"http_{error.status}" if error.status and error.status != 200 else "rejected"
                )
                if error.status not in {502, 503, 504} or error.retry_after:
                    raise
            else:
                attempts.append("timeout" if isinstance(error, TimeoutError) else "connection")
            if index or deadline - time.monotonic() < 1:
                raise
            # The next fetch re-resolves the origin and re-enters grant/viewer admission.
            time.sleep(0.2)
        else:
            attempts.append("received")
            return data
    raise AssertionError("Unreachable")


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
        entries = await asyncio.to_thread(registry.shared_tools, current())
        req = server.request_context.request
        if req and req.state.turn and req.state.turn.search:
            return [
                types.Tool(
                    name=public_search.TOOL,
                    description="Resolve confirmed public evidence",
                    inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
                )
            ]
        viewer = req.state.viewer_access if req else None
        bindings = req.state.bindings if req else {}
        current_bindings = registry.broker.snapshot(viewer) if viewer else {}
        return [
            types.Tool(
                name=name,
                description=config["description"],
                inputSchema=config.get(
                    "input_schema",
                    {"type": "object", "properties": {}, "additionalProperties": False},
                ),
            )
            for name, (grant, config) in entries.items()
            if not config.get("delegated")
            or (grant in bindings and bindings[grant] == current_bindings.get(grant))
        ]

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict):
        scope = current()
        request = server.request_context.request
        if request is None:
            raise Denied("Missing authenticated request")
        viewer = request.state.viewer_access
        attempts: list[str] = []

        def execute():
            turn = request.state.turn
            dependencies = turn.dependencies if turn else ()

            def check_turn():
                if (
                    turn
                    and turn.dynamic
                    and tenants.get(request.headers.get("authorization")) is not turn
                ):
                    raise Denied("Expired plan")

            if turn and turn.search:
                if (
                    not turn.dynamic
                    or not dependencies
                    or turn.expected not in dependencies
                    or name != public_search.TOOL
                    or arguments
                ):
                    raise Denied("Unexpected search")

                def authorize(send):
                    check_turn()
                    registry.admit(
                        scope,
                        turn.expected,
                        send,
                        viewer=viewer,
                        dependencies=dependencies,
                        dynamic=True,
                    )

                data, source = public_search.search(
                    turn.search[0], turn.search[1], turn.fields, authorize, attempts
                )
                return {
                    "grant": str(turn.expected),
                    "data": data,
                    "source": source,
                    "read_attempts": attempts,
                }
            entry = registry.shared_tools(scope).get(name)
            if not entry:
                raise Denied()
            grant, cfg = entry
            if turn and turn.expected and grant != turn.expected:
                raise Denied("Grant changed")
            if dependencies and (
                grant not in dependencies or cfg.get("delegated") or cfg.get("service")
            ):
                raise Denied("Expected public operation")
            if turn and turn.fields and not set(turn.fields) <= set(cfg["fields"]):
                raise Denied("Field not approved")
            if cfg.get("method", "GET") != "GET":
                raise Denied()
            origin = origins[scope, cfg["source"]]
            if cfg.get("origin", origin.url) != origin.url:
                raise Denied()
            delegated = cfg.get("delegated")
            if delegated and (
                viewer is None
                or cfg["origin"] != delegated["origin"]
                or cfg["path"] != delegated["path"]
                or not set(cfg["fields"]) <= set(delegated["fields"])
                or not registry.broker.available(viewer, grant)
            ):
                raise Denied()
            binding = request.state.bindings.get(grant) if delegated else None
            if delegated and binding != registry.broker.binding(viewer, grant):
                raise Denied("Host binding changed before dispatch")
            target = build_target(
                cfg, arguments, allow_phrase=bool(dependencies and grant == dependencies[0])
            )

            def admit(send):
                check_turn()
                registry.admit(
                    scope,
                    grant,
                    send,
                    viewer=viewer,
                    dependencies=dependencies,
                    dynamic=bool(turn and turn.dynamic),
                )

            service = cfg.get("service")
            token = None
            if service:
                if (
                    delegated
                    or service["origin"] != origin.url
                    or cfg["path"] not in service["operations"]
                    or not set(cfg["fields"]) <= set(service["operations"][cfg["path"]])
                ):
                    raise Denied()
                token = registry.services.token(service, origin, admit)

            def read():
                if not delegated and not service:
                    return _public_read(
                        origin, target, cfg.get("media_type", "application/json"), admit, attempts
                    )
                return fetch(
                    origin,
                    target,
                    cfg.get("media_type", "application/json"),
                    bearer=(lambda: registry.broker.credential(viewer, grant, binding))
                    if delegated
                    else (lambda: registry.services.credential(service, token))
                    if service
                    else None,
                    admit=admit,
                )

            try:
                data = read()
            except FetchDenied as exc:
                if not service or exc.status != 401:
                    raise
                token = registry.services.token(service, origin, admit, rejected=token)
                data = read()
            payload = json.loads(data)
            if turn and turn.fields and not delegated and not service:
                cfg = {**cfg, "fields": list(turn.fields)}
            filtered = project(cfg, payload, optional=turn.optional if dependencies else ())
            if token is not None and token in json.dumps(filtered):
                raise Denied("Credential-bearing response")
            if delegated and registry.broker.credential(viewer, grant, binding) in json.dumps(
                filtered
            ):
                raise Denied("Credential-bearing response")
            units = approved_units(cfg, payload)
            return {
                "data": filtered,
                **({"read_attempts": attempts} if attempts else {}),
                **({"units": units} if units else {}),
                "grant": str(grant),
                **({"binding": binding} if delegated else {}),
            }

        try:
            return await asyncio.to_thread(execute)
        except Exception as exc:  # noqa: BLE001 -- redact errors at the MCP disclosure boundary
            # Upstream response text and credential-bearing exceptions must stay internal.
            return types.CallToolResult(
                isError=True,
                structuredContent={
                    "code": "access_denied"
                    if isinstance(exc, Denied)
                    or (isinstance(exc, FetchDenied) and exc.status in (401, 403))
                    else "unavailable",
                    **({"read_attempts": attempts} if attempts else {}),
                },
                content=[types.TextContent(type="text", text="Tool unavailable or unauthorized")],
            )

    class Endpoint:
        async def __call__(self, scope, receive, send):
            headers = Headers(scope=scope)
            owner_scope = tenants.get(headers.get("authorization", ""))
            if not owner_scope or headers.get("origin"):
                await Response(status_code=403)(scope, receive, send)
                return
            turn = owner_scope if isinstance(owner_scope, TurnAccess) else None
            viewer = turn.viewer if turn else None
            scope.setdefault("state", {}).update(
                bot_scope=viewer.scope if viewer else owner_scope,
                viewer_access=viewer,
                turn=turn,
                bindings=turn.bindings if turn else {},
            )
            await manager.handle_request(scope, receive, send)

    @asynccontextmanager
    async def lifespan(app):
        async with manager.run():
            yield

    return Starlette(
        routes=[Route("/mcp", Endpoint(), methods=["POST", "GET", "DELETE"])], lifespan=lifespan
    )
