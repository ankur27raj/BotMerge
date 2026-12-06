"""Verify host-bound synthetic credentials, real MCP reads and ordered release for two customers."""

import argparse
import asyncio
import json
import os
import secrets
import socket
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
import pgserver
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from google.adk.models import Gemini as AdkModel
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from botmerge.dashboard import PublishedAnswer, make_dashboard
from botmerge.mcp_runtime import app_for
from botmerge.orchestration import AdkGeneration, configure_agent_logging
from botmerge.policy import DelegatedRelease, Registry, TurnAccess, ViewerAccess
from botmerge.transport import Origin
from botmerge.workspace import Site, Workspace
from demo.run import endpoint
from fixtures.commerce.delegated import CUSTOMERS, FIELD, PATH, serve_orders


async def evaluate(root, live=False):
    configure_agent_logging()
    report: dict = {"live_model": live, "cases": []}
    private_markers = ["synthetic-staff-only", *(v[1] for v in CUSTOMERS.values())]
    calls = []
    original = AdkModel.generate_content_async

    async def observed(model, llm_request, stream=False):
        encoded = llm_request.model_dump_json(exclude_none=True)
        assert all(marker not in encoded for marker in private_markers)
        calls.append(True)
        if live:
            async for response in original(model, llm_request, stream=stream):
                yield response
            return
        content = json.loads(llm_request.contents[-1].parts[0].text)
        if "passages" in content:
            part = types.Part.from_text(
                text=json.dumps(
                    {
                        "journeys": [
                            {
                                "task": "Read order status",
                                "passage": 0,
                                "quote": content["passages"][0],
                            }
                        ],
                        "facts": [],
                        "gaps": [],
                    }
                )
            )
        elif "operations" in content:
            part = types.Part.from_text(
                text=json.dumps(
                    {
                        "operations": [
                            {
                                "path": PATH,
                                "status": "candidate",
                                "reason": "Signed-in order status",
                                "fields": [FIELD],
                                "journey": 0,
                            }
                        ]
                    }
                )
            )
        else:
            reference = next((v for v in content["terms_in_order"] if v in ("A17", "B21")), None)
            part = types.Part.from_function_call(
                name="orders_lookup", args={"reference": reference}
            )
        yield LlmResponse(content=types.Content(role="model", parts=[part]))

    with ExitStack() as stack:
        stack.enter_context(patch.object(AdkModel, "generate_content_async", observed))
        if not live:
            stack.enter_context(
                patch.dict(os.environ, BOTMERGE_GEMINI_API_KEY="unused-test-setting")
            )
        pg = pgserver.get_server(root / "pg")
        stack.callback(pg.cleanup)
        registry = Registry(pg.get_uri())
        validator = Ed25519PrivateKey.generate()
        registry.broker.validator = validator.public_key()
        proof = secrets.token_hex(24).encode()
        fixture = stack.enter_context(serve_orders(root / "orders.db", proof))
        site = Site(Origin(fixture.origin, True), proof, {})
        workspace = Workspace(registry, {fixture.origin: site}, AdkGeneration)
        workspace.initialize()

        def save_receipts():
            with workspace.connect() as db:
                report["requests"] = [
                    r["receipt"]
                    for r in db.execute("select receipt from bm_inference order by created_at")
                ]
            (root / "measurements.json").write_text(json.dumps(report, indent=2))

        stack.callback(save_receipts)
        password = secrets.token_hex(20)
        workspace.create_owner("Evaluator", password)
        tokens: dict = {}
        origins: dict = {}
        mcp = stack.enter_context(endpoint(app_for(registry, tokens, origins)))
        with socket.socket() as ephemeral:
            ephemeral.bind(("127.0.0.1", 0))
            port = ephemeral.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        app = make_dashboard(
            workspace,
            base,
            "Evaluator",
            mcp,
            tokens,
            origins,
            Path(__file__).resolve().parents[1] / "web/dist",
            start_worker=False,
        )
        stack.enter_context(endpoint(app, port))
        async with httpx.AsyncClient(
            base_url=base, headers={"origin": base}, trust_env=False, timeout=45
        ) as client:

            async def post(path, body, token=None, expect=200):
                res = await client.post(
                    path, json=body, headers={"authorization": "Bearer " + token} if token else {}
                )
                if res.status_code != expect:
                    raise ValueError(
                        f"Expected {expect} for {path.split('/')[-1]}, received {res.status_code}"
                    )
                return res.json() if res.content else {}

            await post("/v1/login", {"password": password})
            with workspace.connect() as db:
                tenant = db.execute("select tenant from bm_owner").fetchone()["tenant"]
            proof_jwt = fixture.validation(validator, tenant, fixture.origin, "orders")
            source = {
                "website": fixture.origin,
                "origin": fixture.origin,
                "source": "orders",
                "authorized": True,
                "spec": fixture.contract(),
                "validation": proof_jwt,
            }
            await post("/v1/sources", {**source, "spec": source["spec"] + " "}, expect=403)
            await post("/v1/sources", source)
            bot = await post(
                "/v1/bots",
                {
                    "website": fixture.origin,
                    "name": "Order desk",
                    "authorized": True,
                    "sources": ["orders"],
                },
                expect=201,
            )
            path = "/v1/bots/" + bot["id"]
            for _ in range(3):
                assert await asyncio.to_thread(workspace.work_one)
            bot = (await client.get(path)).json()
            if bot["stage"] != "review":
                raise RuntimeError("Protected onboarding stopped before review")
            proposal = next(p for p in bot["proposals"] if p["status"] == "candidate")
            assert proposal["delegated"] and proposal["fields"] == [FIELD]
            bot = await post(
                path + "/decisions",
                {
                    "decision": "approved",
                    "attest": True,
                    "id": proposal["id"],
                    "revision": bot["revision"],
                },
            )
            await post(path + "/publish", {"revision": bot["revision"]})
            widget = "/v1/widget/" + bot["id"]
            viewers = {}
            for sub in CUSTOMERS:
                bot = (await client.get(path)).json()
                invite = parse_qs(urlsplit(bot["host_url"]).fragment)["bm-invite"][0]
                viewers[sub] = (await post(widget + "/sessions", {"invite": invite}))["token"]
            if not live and os.environ.get("BOTMERGE_TEST_BROWSER") == "1":
                bot = (await client.get(path)).json()
                invite = parse_qs(urlsplit(bot["host_url"]).fragment)["bm-invite"][0]
                browser = await asyncio.create_subprocess_exec(
                    "node",
                    str(Path(__file__).resolve().parents[1] / "web/bridge-qa.mjs"),
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                    env={
                        k: v
                        for k, v in os.environ.items()
                        if not k.startswith("BOTMERGE_") or k == "BOTMERGE_CHROME_PATH"
                    },
                )
                assert browser.stdin and browser.stdout
                try:
                    browser.stdin.write(
                        (
                            json.dumps(
                                {"url": base + "/widget/" + bot["id"] + "#bm-invite=" + invite}
                            )
                            + "\n"
                        ).encode()
                    )
                    line = await asyncio.wait_for(browser.stdout.readline(), 25)
                    nonce = json.loads(line)["nonce"]
                    browser.stdin.write(
                        (json.dumps(fixture.session("alpha", nonce)) + "\n").encode()
                    )
                    result = json.loads(await asyncio.wait_for(browser.stdout.readline(), 25))
                    assert result == {"connected": True, "disconnected": True}
                    assert await asyncio.wait_for(browser.wait(), 10) == 0
                    report["browser_binding"] = result
                finally:
                    if browser.returncode is None:
                        browser.kill()
                        await browser.wait()
            for sub, token in viewers.items():
                auth = {"authorization": "Bearer " + token}
                connection = (await client.get(widget + "/connections", headers=auth)).json()[0]
                assert not connection["connected"]
                target = {"grant": connection["grant"]}
                nonce = (await post(widget + "/challenge", target, token))["nonce"]
                valid = fixture.session(sub, nonce)
                private_markers.extend(valid.values())
                other = next(t for t in viewers.values() if t != token)
                await post(widget + "/bind", {**target, **valid}, other, expect=403)
                for override in ({"aud": "urn:wrong"}, {"scope": "other"}, {"exp": 1}):
                    denied = fixture.session(sub, nonce, **override)
                    await post(widget + "/bind", {**target, **denied}, token, expect=403)
                if sub == "alpha":
                    await post(widget + "/bind", {**target, **valid}, token)
                else:
                    callback = {"nonce": nonce, **valid}
                    await post("/v1/bridge/bindings", callback, expect=403)
                    async with httpx.AsyncClient(base_url=base, trust_env=False) as host:
                        assert (
                            await host.post("/v1/bridge/bindings", json=callback)
                        ).status_code == 200
                        assert (
                            await host.post("/v1/bridge/bindings", json=callback)
                        ).status_code == 403
                await post(widget + "/bind", {**target, **valid}, token, expect=403)
                assert (await client.get(widget + "/connections", headers=auth)).json()[0][
                    "connected"
                ]
                for owner, (ref, status) in CUSTOMERS.items():
                    t = perf_counter()
                    own = owner == sub
                    result = await post(
                        widget + "/messages",
                        {"question": f"What is the order status for {ref}?"},
                        token,
                        expect=200 if own else 403,
                    )
                    if own:
                        assert result["kind"] == "live" and status in result["answer"]
                        assert result["parts"] == [
                            {
                                "kind": "live",
                                "text": result["answer"],
                                "citations": result["citations"],
                            }
                        ]
                    else:
                        assert not {"answer", "parts", "citations"}.intersection(result)
                    report["cases"].append(
                        {
                            "own": own,
                            "upstream": fixture.log[-1],
                            "ms": round((perf_counter() - t) * 1000),
                        }
                    )
                scope = workspace.viewer(UUID(bot["id"]), token)
                access = ViewerAccess(
                    scope, workspace.digest(token), workspace.publication(scope)["revision"]
                )
                grant = UUID(target["grant"])
                dep = DelegatedRelease(grant, registry.broker.binding(access, grant))
                pending = PublishedAnswer(
                    {"answer": "withheld-private-marker"},
                    workspace,
                    scope,
                    access.revision,
                    dep,
                    token,
                )
                await post(widget + "/disconnect", target, token)
                nonce = (await post(widget + "/challenge", target, token))["nonce"]
                replacement = next(name for name in CUSTOMERS if name != sub)
                await post(
                    widget + "/bind", {**target, **fixture.session(replacement, nonce)}, token
                )
                old_turn = "Bearer " + secrets.token_urlsafe(32)
                tokens[old_turn] = TurnAccess(access, {grant: dep.binding})
                try:
                    async with (
                        httpx.AsyncClient(
                            headers={"Authorization": old_turn}, trust_env=False
                        ) as transport,
                        streamable_http_client(mcp, http_client=transport) as (reader, writer, _),
                        ClientSession(reader, writer) as session,
                    ):
                        await session.initialize()
                        assert not (await session.list_tools()).tools
                        assert (
                            await session.call_tool("orders_lookup", {"reference": "A17"})
                        ).isError
                finally:
                    tokens.pop(old_turn)
                delivered: list[dict] = []

                async def capture(message, frames=delivered):
                    frames.append(message)

                await pending({"type": "http"}, None, capture)
                assert delivered[0]["status"] == 409 and "withheld-private-marker" not in str(
                    delivered
                )
                await post(widget + "/disconnect", target, token)
                assert not (await client.get(widget + "/connections", headers=auth)).json()[0][
                    "connected"
                ]
            assert fixture.log == [200, 403, 403, 200]
            assert not tokens
            with workspace.connect() as db:
                events = db.execute("select event_data::text from events").fetchall()
                assert events and all(
                    marker not in row["event_data"] for row in events for marker in private_markers
                )
                report["events_inspected"] = len(events)

    report["model_calls_observed"] = len(calls)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--data", type=Path, help="New private directory for this run and its redacted measurements"
    )
    args = parser.parse_args()
    if args.data:
        args.data.mkdir(mode=0o700, exist_ok=False)
        try:
            result = asyncio.run(evaluate(args.data, args.live))
        except Exception as exc:  # noqa: BLE001 -- report only redacted failure
            print(json.dumps({"failed": type(exc).__name__}), file=sys.stderr)
            raise SystemExit(1) from None
        print(json.dumps(result, indent=2))
        return
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-host-") as tmp:
        try:
            print(json.dumps(asyncio.run(evaluate(Path(tmp), args.live)), indent=2))
        except Exception as exc:  # noqa: BLE001 -- keep provider and credential-bearing data private
            print(json.dumps({"failed": type(exc).__name__}), file=sys.stderr)
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()
