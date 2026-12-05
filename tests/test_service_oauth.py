"""Service token lifecycle through a real MCP server and a synthetic issuer/resource."""

import asyncio
import base64
import json
import secrets
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pgserver
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from botmerge.discovery import Page, approved_config, discover
from botmerge.mcp_runtime import app_for
from botmerge.policy import Registry, Scope
from botmerge.service_oauth import ServiceOAuth, reference
from botmerge.transport import Origin
from demo.run import endpoint


def test_service_oauth_mcp_lifecycle():
    secret = secrets.token_urlsafe()
    issued = []
    reads = []
    flags = {"reject": 0}

    class Business(BaseHTTPRequestHandler):
        def reply(self, status, body):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_POST(self):
            expected = base64.b64encode(("fixture:" + secret).encode()).decode()
            form = parse_qs(self.rfile.read(int(self.headers["content-length"])).decode())
            if (
                self.path != "/token"
                or self.headers["authorization"] != "Basic " + expected
                or form
                != {
                    "grant_type": ["client_credentials"],
                    "scope": ["read"],
                    "resource": [origin.url],
                }
            ):
                return self.reply(401, {})
            issued.append(secrets.token_urlsafe())
            self.reply(200, {"access_token": issued[-1], "token_type": "Bearer", "expires_in": 60})

        def do_GET(self):
            valid = (
                self.path == "/count"
                and issued
                and self.headers.get("authorization") == "Bearer " + issued[-1]
            )
            reads.append(bool(valid))
            if flags["reject"]:
                code = flags["reject"]
                flags["reject"] = 0
                return self.reply(code, {})
            self.reply(200 if valid else 401, {"count": 9, "private": "withheld"})

        def log_message(self, *args):
            pass

    with (
        tempfile.TemporaryDirectory(dir="/tmp") as directory,
        ThreadingHTTPServer(("127.0.0.1", 0), Business) as server,
    ):
        root = Path(directory)
        origin = Origin(f"http://127.0.0.1:{server.server_port}", True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        pg = pgserver.get_server(root / "pg")
        try:
            registry = Registry(pg.get_uri())
            now = [1000.0]
            registry.services = ServiceOAuth(root, lambda: now[0])
            registry.initialize()
            scope = Scope(uuid4(), uuid4())
            registry.create(scope)
            mount = root / (reference(scope.tenant, origin.url, "metrics") + ".json")
            settings = {
                "client_id": "fixture",
                "client_secret": secret,
                "origin": origin.url,
                "token_url": origin.url + "/token",
                "scheme": "service",
                "scopes": ["read"],
                "operations": {"/count": ["count"]},
            }
            mount.write_text(json.dumps(settings))
            policy = registry.services.policy(scope.tenant, origin.url, "metrics")
            assert registry.services.policy(uuid4(), origin.url, "metrics") is None
            spec = {
                "openapi": "3.1.0",
                "info": {"title": "Summary", "version": "1"},
                "components": {
                    "securitySchemes": {
                        "service": {
                            "type": "oauth2",
                            "flows": {
                                "clientCredentials": {
                                    "tokenUrl": settings["token_url"],
                                    "scopes": {"read": "Read totals"},
                                }
                            },
                        }
                    }
                },
                "paths": {
                    "/count": {
                        "get": {
                            "operationId": "count",
                            "summary": "Read total",
                            "security": [{"service": ["read"]}],
                            "responses": {
                                "200": {
                                    "description": "Total",
                                    "content": {
                                        "application/json": {
                                            "schema": {
                                                "type": "object",
                                                "properties": {
                                                    "count": {"type": "integer"},
                                                    "private": {"type": "string"},
                                                },
                                            }
                                        }
                                    },
                                }
                            },
                        }
                    }
                },
            }
            page = Page("Example", ("Read total",), origin.url, "digest")
            assert discover(page, "metrics", spec, registered_origin=origin)[0].status == "excluded"
            proposal = discover(page, "metrics", spec, registered_origin=origin, service=policy)[0]
            config = approved_config(proposal, ["count"], True)
            assert secret not in json.dumps(config)
            registry.publish(scope, config["name"], config)

            async def run(url):
                async with (
                    httpx.AsyncClient(
                        headers={"Authorization": "Bearer internal"}, trust_env=False
                    ) as client,
                    streamable_http_client(url, http_client=client) as (r, w, _),
                    ClientSession(r, w) as session,
                ):
                    await session.initialize()

                    async def call():
                        return await session.call_tool(config["name"], {})

                    replies = await asyncio.gather(call(), call())
                    assert (
                        all(r.structuredContent["data"] == {"count": 9} for r in replies)
                        and len(issued) == 1
                    )
                    flags["reject"] = 401
                    assert not (await call()).isError and len(issued) == 2
                    now[0] += 65
                    assert not (await call()).isError and len(issued) == 3
                    flags["reject"] = 403
                    assert (await call()).isError and len(issued) == 3
                    nonlocal secret
                    secret = secrets.token_urlsafe()
                    mount.write_text(json.dumps({**settings, "client_secret": secret}))
                    assert not (await call()).isError and len(issued) == 4
                    mount.unlink()
                    assert (await call()).isError and len(reads) == 7 and all(reads)

            with endpoint(
                app_for(registry, {"Bearer internal": scope}, {(scope, "metrics"): origin})
            ) as url:
                asyncio.run(run(url))
        finally:
            server.shutdown()
            thread.join()
            pg.cleanup()
