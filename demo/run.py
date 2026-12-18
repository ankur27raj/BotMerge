"""Run the local synthetic interoperability demonstration."""

import argparse
import asyncio
import json
import secrets
import socket
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from threading import Thread
from time import perf_counter
from uuid import UUID, uuid4

import httpx
import pgserver
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from botmerge.discovery import approve, discover, read_verified_fixture
from botmerge.inference import Gemini, map_candidates, understand
from botmerge.mcp_runtime import app_for
from botmerge.policy import Denied, Registry, Scope
from botmerge.transport import Origin, fetch
from fixtures.commerce.business import PUBLIC_READS, seed, serve


@contextmanager
def endpoint(app, port=0):
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", port))
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        from time import monotonic, sleep

        until = monotonic() + 8
        try:
            while not server.started:
                if not thread.is_alive() or monotonic() >= until:
                    raise RuntimeError("MCP listener failed to start")
                sleep(0.01)
            yield f"http://127.0.0.1:{listener.getsockname()[1]}/mcp"
        finally:
            server.should_exit = True
            thread.join(timeout=8)


async def read_live(session, registry, scope, name):
    result = await session.call_tool(name, {})
    if result.isError or not result.structuredContent:
        raise RuntimeError("Published tool call failed")
    content = result.structuredContent
    released: list[dict] = []
    registry.admit(
        scope,
        UUID(content["grant"]),
        lambda: released.append(content["data"]),
    )
    return released[0]


async def demonstration(root: Path, simulated: bool, live_model: bool = False) -> dict:
    proof = secrets.token_urlsafe().encode()
    scope = Scope(uuid4(), uuid4())
    token = "Bearer " + secrets.token_urlsafe()
    report: dict = {
        "approval": "simulated fixture owner" if simulated else "interactive owner",
        "discovery": "deterministic lexical baseline",
        "sources": [],
    }
    with ExitStack() as stack:
        started = perf_counter()
        model = Gemini() if live_model else None
        if model:
            stack.callback(model.client.close)

            def record_attempts(exc_type, exc, traceback):
                if exc_type:
                    print(
                        json.dumps({"failed": exc_type.__name__, "attempts": model.usage}),
                        file=sys.stderr,
                    )

            stack.push(record_attempts)
        pg = pgserver.get_server(root / "pgdata")
        stack.callback(pg.cleanup)
        registry = Registry(pg.get_uri())
        registry.initialize()
        registry.create(scope)
        origins = {}
        receipts: dict[str, list[str]] = {}
        for source, initial in (("catalog", 12), ("warehouse", 7)):
            db = root / (source + ".db")
            seed(db, initial)
            receipts[source] = []
            origins[scope, source] = Origin(
                stack.enter_context(serve(db, source, proof, receipts[source])), True
            )
        page = read_verified_fixture(origins[scope, "catalog"], proof)
        profile = understand(model, page) if model else None
        if profile:
            report["profile"] = profile.model_dump()
            report["discovery"] = "Gemini configuration proposals"
        report["basic"] = [page.answer("standard returns"), page.answer("international warranty")]
        url = stack.enter_context(endpoint(app_for(registry, {token: scope}, origins)))
        async with (
            httpx.AsyncClient(headers={"Authorization": token}, trust_env=False) as http,
            streamable_http_client(url, http_client=http) as (reader, writer, _),
            ClientSession(reader, writer) as session,
        ):
            hello = await session.initialize()
            report["protocol"] = hello.protocolVersion
            for _, source in origins:
                origin = origins[scope, source]
                spec = json.loads(fetch(origin, "/openapi.json", "application/json"))
                candidates = discover(page, source, spec, semantic_review=model is not None)
                if model and profile:
                    candidates = map_candidates(model, profile, candidates, spec)
                item: dict = {
                    "source": source,
                    "requests_received": receipts[source],
                    "decisions": [
                        {"path": p.path, "status": p.status, "reason": p.reason} for p in candidates
                    ],
                }
                # The fixture owner can resolve a gap by withdrawing a customer use case.
                # Positive answers still require a new validated candidate before publication.
                for decision in item["decisions"]:
                    if decision["status"] != "clarify":
                        continue
                    if simulated:
                        answer = "INTERNAL"
                    else:
                        print(decision["reason"])
                        answer = input("Type INTERNAL to confirm staff-only use, or leave open: ")
                    if answer.strip() == "INTERNAL":
                        decision["owner_resolution"] = "excluded"
                        decision["owner_evidence"] = "Owner confirmed staff-only use"
                report["sources"].append(item)
                for p in candidates:
                    if p.status != "candidate" or not p.manifest:
                        continue
                    approved_fields = PUBLIC_READS[source].get(p.path, set())
                    fields = sorted(p.manifest.get("proposed_fields", approved_fields))
                    if not fields or not set(fields) <= approved_fields:
                        item.setdefault("denied_proposals", []).append(p.path)
                        continue
                    if not simulated:
                        print(json.dumps(item["decisions"], indent=2))
                        print(f"Approve verified public GET {p.path} exposing {fields}?")
                        if input("Type APPROVE: ").strip() != "APPROVE":
                            continue
                    grant = approve(registry, scope, p, fields, read_only_public_attestation=True)
                    item.setdefault("published", []).append(
                        {
                            "name": p.manifest["name"],
                            "method": "GET",
                            "path": p.path,
                            "fields": fields,
                            "journey": p.manifest.get("journey"),
                            "profile_hash": p.manifest["profile_hash"],
                            "spec_hash": p.manifest["spec_hash"],
                        }
                    )
                    item["tools"] = [t.name for t in (await session.list_tools()).tools]

                    item["live"] = await read_live(session, registry, scope, p.manifest["name"])
                    if source == "warehouse":
                        seed(root / "warehouse.db", 9)
                        item["after_fixture_update"] = await read_live(
                            session, registry, scope, p.manifest["name"]
                        )
                        registry.revoke(scope, grant)
                        item["revoked_call_denied"] = (
                            await session.call_tool(p.manifest["name"], {})
                        ).isError
                        try:
                            registry.admit(scope, grant, lambda: None)
                        except Denied:
                            item["stale_release_denied"] = True
        if model:
            report["inference_usage"] = model.usage
    report["elapsed_ms"] = round((perf_counter() - started) * 1000)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--simulate-owner", action="store_true", help="use labeled synthetic approvals"
    )
    parser.add_argument(
        "--gemini", action="store_true", help="use up to three live synthetic model calls"
    )
    args = parser.parse_args()
    # A short path also keeps bundled Postgres Unix socket names below platform limits.
    with tempfile.TemporaryDirectory(prefix="bm-", dir="/tmp") as root:
        print(
            json.dumps(
                asyncio.run(demonstration(Path(root), args.simulate_owner, args.gemini)), indent=2
            )
        )


if __name__ == "__main__":
    main()
