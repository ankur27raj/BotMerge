"""A separate site, an independent service issuer and a cookie-free visitor browser."""

import base64
import json
import os
import secrets
import subprocess

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from google.adk.models import Gemini
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from botmerge.transport import Origin
from botmerge.workspace import Site
from demo.run import endpoint
from demo.workspace import platform


def specification(origin, field, protected):
    op = {
        "operationId": field,
        "summary": "Read workshop capacity" if protected else "Count bicycles currently available",
        "responses": {
            "200": {
                "description": "Total",
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "properties": {
                                field: {"type": "integer"},
                                "private_note": {"type": "string"},
                            },
                        }
                    }
                },
            }
        },
    }
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Operations", "version": "1"},
        "servers": [{"url": origin}],
        "paths": {"/" + field: {"get": op}},
    }
    if protected:
        op["security"] = [{"machine": ["summary"]}]
        spec["components"] = {
            "securitySchemes": {
                "machine": {
                    "type": "oauth2",
                    "flows": {
                        "clientCredentials": {
                            "tokenUrl": origin + "/token",
                            "scopes": {"summary": "View totals"},
                        }
                    },
                }
            }
        }
    return spec


@pytest.mark.skipif(os.environ.get("BOTMERGE_TEST_BROWSER") != "1", reason="requires local Chrome")
def test_external_flow(tmp_path, monkeypatch):
    monkeypatch.delenv("BOTMERGE_OWNER_PASSWORD", raising=False)
    live = os.getenv("BOTMERGE_TEST_INSTALL_LIVE") == "1"
    if live:
        from botmerge.settings import gemini_key

        if not gemini_key():
            pytest.fail("Dedicated Gemini project key missing")
        for envname in ("BOTMERGE_GEMINI_MODEL", "BOTMERGE_MAPPING_MODEL"):
            monkeypatch.setenv(envname, "gemini-3.5-flash-lite")
    else:
        monkeypatch.setenv("BOTMERGE_GEMINI_API_KEY", "local-scripted")
    port = 18963
    host, service = [f"http://localhost:{port + i}" for i in [3, 4]]
    site = FastAPI(openapi_url=None)
    backend = FastAPI(openapi_url=None)
    markup = []
    calls = []
    packets = []
    secret = secrets.token_hex(18)
    token = secrets.token_hex(20)

    @site.get("/")
    def home():
        return HTMLResponse(
            "<html><body><h1>Visitor site</h1>" + "".join(markup) + "</body></html>"
        )

    @site.get("/editor")
    def editor():
        return HTMLResponse(
            """<textarea aria-label="HTML"></textarea><button onclick="fetch('/save',{method:'POST',body:document.querySelector('textarea').value})">Save page</button>"""
        )

    @site.post("/save")
    async def save(req: Request):
        markup[:] = [(await req.body()).decode()]
        return {"ok": True}

    @site.get("/openapi.json")
    def spec():
        return specification(host, "available", False)

    @site.get("/available")
    def available(req: Request):
        assert "authorization" not in req.headers
        calls.append("public")
        return {"available": 31, "private_note": "hidden"}

    @backend.get("/openapi.json")
    def protected_spec():
        return specification(service, "capacity", True)

    @backend.post("/token")
    def issue(req: Request):
        if (
            req.headers.get("authorization")
            != "Basic " + base64.b64encode(("client:" + secret).encode()).decode()
        ):
            return PlainTextResponse("Denied", status_code=401)
        calls.append("oauth")
        return {
            "token_type": "Bearer",
            "access_token": token,
            "expires_in": 120,
            "scope": "summary",
        }

    @backend.get("/capacity")
    def read(req: Request):
        if req.headers.get("authorization") != "Bearer " + token:
            return PlainTextResponse("Denied", status_code=401)
        calls.append("service")
        return {"capacity": 57, "private_note": "hidden"}

    async def scripted(self, request, stream=False):
        packets.append(str(request))
        packet = json.loads(request.contents[-1].parts[0].text)
        if "passages" in packet:
            data = {
                "journeys": [
                    {
                        "task": "Check available capacity",
                        "quote": packet["passages"][0],
                        "passage": 0,
                    }
                ],
                "facts": [],
                "gaps": [],
            }
        elif "operations" in packet:
            data = {
                "operations": [
                    {
                        "path": o["path"],
                        "status": "candidate",
                        "fields": o["response_fields"],
                        "reason": "Read published totals",
                        "journey": 0,
                    }
                    for o in packet["operations"]
                ]
            }
        else:
            name = "extra_capacity" if "capacity" in packet["terms_in_order"] else "api_available"
            yield LlmResponse(
                content=types.Content(
                    role="model", parts=[types.Part.from_function_call(name=name, args={})]
                )
            )
            return
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part.from_text(text=json.dumps(data))])
        )

    if live:
        original = Gemini.generate_content_async

        async def observed(self, request, stream=False):
            # Fail before disclosure, including when the test uses a real provider.
            if any(value in str(request) for value in (secret, token)):
                pytest.fail("Fixture credential reached the model boundary")
            async for event in original(self, request, stream=stream):
                yield event

        monkeypatch.setattr(Gemini, "generate_content_async", observed)
    else:
        monkeypatch.setattr(Gemini, "generate_content_async", scripted)
    with (
        platform(tmp_path, port, first_run=True) as (app, w),
        endpoint(site, port + 3),
        endpoint(backend, port + 4),
        endpoint(app, port),
    ):
        # Explicit test-only transport origins. No embedded demo is provisioned for this bot.
        for origin in (host, service):
            w.sites[origin] = Site(Origin(origin, True), {})
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("BOTMERGE_") or k == "BOTMERGE_CHROME_PATH"
        }
        result = subprocess.run(
            ["node", "web/installation.mjs"],
            input=json.dumps(
                {"port": port, "host": host, "service": service, "secret": secret, "live": live}
            ),
            text=True,
            env=env,
            timeout=110,
            check=False,
        )
        if live:
            with w.connect() as db:
                for item in db.execute("select receipt from bm_inference order by created_at"):
                    r = item["receipt"]
                    print(
                        r["stage"],
                        r["outcome"],
                        r.get("http_status"),
                        r["latency_ms"],
                        (r.get("usage") or {}).get("total_token_count"),
                    )
                print("observed upstream calls", calls)
        result.check_returncode()
        assert calls == ["public", "oauth", "service"]
        with w.connect() as db:
            for table in ["bm_grant", "bm_event", "bm_workspace", "bm_publication", "bm_inference"]:
                packets.append(str(db.execute("SELECT * FROM " + table).fetchall()))
        for value in (secret, token):
            assert not any(value in p for p in packets)
        assert not list((tmp_path / "service-identities").glob("*.json"))
