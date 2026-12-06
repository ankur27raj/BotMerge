import asyncio
import socket
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

import pgserver
import pytest

from botmerge.discovery import Page, approve, discover
from botmerge.inference import (
    ExtractedProfile,
    Fact,
    Journey,
    Mapping,
    Mappings,
    Profile,
    map_candidates,
    understand,
)
from botmerge.policy import Denied, Registry, Scope
from botmerge.transport import FetchDenied, Origin, check_path, permitted_address
from demo.run import demonstration
from fixtures.commerce.business import operation


@pytest.fixture
def fixture_page():
    return Page("Supply", ("The catalog has stock.",), "https://example.invalid/", "digest")


@pytest.fixture
def spec():
    return {
        "openapi": "3.1.0",
        "info": {"title": "Demo", "version": "1"},
        "paths": {
            "/count": {"get": operation("count", "Catalog stock", "A read-only count.", "total")}
        },
    }


@pytest.fixture(scope="module")
def registry():
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-test-") as data:
        pg = pgserver.get_server(Path(data) / "pg")
        try:
            registry = Registry(pg.get_uri())
            registry.initialize()
            yield registry
        finally:
            pg.cleanup()


def test_two_sources_over_real_http_and_mcp():
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-test-") as tmp:
        report = asyncio.run(demonstration(Path(tmp), simulated=True))
    assert report["protocol"] == "2025-11-25"
    cited, abstained = report["basic"]
    assert cited["citations"] and "fourteen" in cited["answer"]
    assert not abstained["citations"]
    catalog, stock = report["sources"]
    assert catalog["tools"] == ["catalog_snapshot"]
    assert {d["status"] for d in catalog["decisions"]} == {"candidate", "excluded", "clarify"}
    assert stock["tools"] == ["catalog_snapshot", "warehouse_snapshot"]
    assert catalog["live"] == {"products": 12}
    assert stock["live"] == {"available": 7}
    assert stock["after_fixture_update"] == {"available": 9}
    assert stock["revoked_call_denied"] and stock["stale_release_denied"]


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "169.254.169.254",
        "::1",
        "224.0.0.1",
        "::ffff:127.0.0.1",
        "fe80::1",
        "0.0.0.0",
    ],
)
def test_production_destination_policy(address):
    assert not permitted_address(address, False)


@pytest.mark.parametrize(
    "target",
    [
        "//elsewhere/x",
        "/a/../b",
        "/a/%2e%2e/b",
        "/a%5cb",
        "https://elsewhere.invalid/",
        "/a#fragment",
    ],
)
def test_origin_relative_only(target):
    with pytest.raises(FetchDenied):
        check_path(target)


def test_fixture_exception_is_explicit():
    assert permitted_address("127.0.0.1", True)
    with pytest.raises(FetchDenied):
        Origin("http://127.0.0.1:12345")
    with pytest.raises(FetchDenied):
        Origin("http://example.invalid:12345", local_fixture=True)


def test_inert_schema_rejects_external_refs(fixture_page, spec):
    spec["paths"]["/count"]["get"]["responses"]["200"]["content"]["application/json"]["schema"] = {
        "$ref": "https://example.invalid/remote"
    }
    with pytest.raises(ValueError, match="inline"):
        discover(fixture_page, "demo", spec)


def test_scope_isolation_and_new_revision_invalidates_old_grant(registry, fixture_page, spec):
    first = Scope(uuid4(), uuid4())
    second = Scope(uuid4(), first.bot)
    for scope in (first, second):
        registry.create(scope)
    (candidate,) = discover(fixture_page, "demo", spec)
    with pytest.raises(ValueError):
        approve(registry, first, candidate, [], read_only_public_attestation=True)
    with pytest.raises(ValueError):
        approve(registry, first, candidate, ["total"], read_only_public_attestation=False)
    old = approve(registry, first, candidate, ["total"], read_only_public_attestation=True)
    assert registry.active(second) == {}
    for tenant in [second, Scope(first.tenant, uuid4())]:
        with pytest.raises(Denied):
            registry.admit(tenant, old, lambda: pytest.fail("unexpected delivery"))
    approve(registry, first, candidate, ["total"], read_only_public_attestation=True)
    with pytest.raises(Denied):
        registry.admit(first, old, lambda: pytest.fail("stale grant"))


@pytest.mark.parametrize("revoke_first", [True, False])
def test_ordered_writer_handoff(registry, revoke_first):
    scope = Scope(uuid4(), uuid4())
    registry.create(scope)
    grant = registry.publish(scope, "synthetic", {})
    worker_ready, proceed = Event(), Event()
    tx, rx = socket.socketpair()
    with tx, rx, ThreadPoolExecutor(max_workers=2) as pool:
        tx.setblocking(False)

        def release():
            if revoke_first:
                worker_ready.set()
                assert proceed.wait(3)

            def send():
                if not revoke_first:
                    worker_ready.set()
                    assert proceed.wait(3)
                assert tx.send(b"synthetic") == 9

            registry.admit(scope, grant, send)

        delivery = pool.submit(release)
        assert worker_ready.wait(3)
        if revoke_first:
            registry.revoke(scope, grant)
            proceed.set()
            with pytest.raises(Denied):
                delivery.result(timeout=3)
            rx.setblocking(False)
            with pytest.raises(BlockingIOError):
                rx.recv(32)
        else:
            revoke = pool.submit(registry.revoke, scope, grant)
            proceed.set()
            delivery.result(timeout=3)
            revoke.result(timeout=3)
            assert rx.recv(32) == b"synthetic"
        with pytest.raises(Denied):
            registry.admit(scope, grant, lambda: pytest.fail("stale release"))


class FixedOutput:
    def __init__(self, value):
        self.value = value

    def generate(self, stage, payload, schema):
        return self.value


def test_live_profile_requires_an_explicit_fact_result(fixture_page):
    old = {"journeys": [{"task": "Find stock", "passage": 0, "quote": "catalog"}], "gaps": []}
    assert Profile.model_validate(old).facts == []
    with pytest.raises(ValueError, match="facts"):
        ExtractedProfile.model_validate(old)
    empty = ExtractedProfile(**old, facts=[])
    assert understand(FixedOutput(empty), fixture_page).facts == []
    for passage, quote in [(0, "another catalog"), (1, "stock"), (0, " ")]:
        bad = empty.model_copy(
            update={"facts": [Fact(topic="Stock", passage=passage, quote=quote)]}
        )
        with pytest.raises(ValueError, match="citation"):
            understand(FixedOutput(bad), fixture_page)


def test_model_cannot_invent_citations_or_fields(fixture_page, spec):
    profile = Profile(journeys=[Journey(task="Find stock", passage=0, quote="catalog")], gaps=[])
    assert understand(FixedOutput(profile), fixture_page) == profile
    bad = Profile(
        journeys=[Journey(task="Find stock", passage=0, quote="private balance")], gaps=[]
    )
    with pytest.raises(ValueError, match="citation"):
        understand(FixedOutput(bad), fixture_page)
    candidates = discover(fixture_page, "source", spec, semantic_review=True)
    mapping = Mapping(
        path="/count", status="candidate", reason="Supports inventory", journey=0, fields=["total"]
    )

    def mapped(m):
        return map_candidates(FixedOutput(Mappings(operations=[m])), profile, candidates, spec)

    assert mapped(mapping)[0].manifest["proposed_fields"] == ["total"]
    with pytest.raises(ValueError, match="field"):
        mapped(mapping.model_copy(update={"fields": ["invented"]}))
    with pytest.raises(ValueError, match="operation"):
        mapped(mapping.model_copy(update={"path": "/missing"}))


@pytest.mark.parametrize("schema", [True, {"type": "object", "properties": {"value": False}}])
def test_unsupported_boolean_schemas_excluded(fixture_page, spec, schema):
    spec["paths"]["/count"]["get"]["responses"]["200"]["content"]["application/json"]["schema"] = (
        schema
    )
    proposals = discover(fixture_page, "test", spec)
    assert proposals[0].status == "excluded"


def test_mixed_dns_answers_denied_before_connect(monkeypatch):
    from botmerge.transport import fetch

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ],
    )
    monkeypatch.setattr(
        socket, "socket", lambda *args: pytest.fail("unexpected outbound connection")
    )
    with pytest.raises(FetchDenied):
        fetch(Origin("https://fixture.invalid"), "/", "text/plain")


def test_mcp_discovery_obeys_request_identity(registry):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    from botmerge.mcp_runtime import app_for
    from demo.run import endpoint

    scope_a, scope_b = Scope(uuid4(), uuid4()), Scope(uuid4(), uuid4())
    for scope in (scope_a, scope_b):
        registry.create(scope)
    registry.publish(scope_a, "catalog_count", {"description": "Approved count"})

    async def inspect(url, token):
        async with (
            httpx.AsyncClient(headers={"Authorization": token}, trust_env=False) as http,
            streamable_http_client(url, http_client=http) as (reader, writer, _),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = await session.list_tools()
            rejected = await session.call_tool("catalog_count", {"extra": "denied"})
            assert rejected.isError
            return [tool.name for tool in tools.tools]

    with endpoint(
        app_for(registry, {"Bearer fixtureA": scope_a, "Bearer fixtureB": scope_b}, {})
    ) as url:
        assert asyncio.run(inspect(url, "Bearer fixtureA")) == ["catalog_count"]
        assert asyncio.run(inspect(url, "Bearer fixtureB")) == []
        with httpx.Client(trust_env=False) as http:
            assert http.post(url, json={}).status_code == 403


def test_config_probe_skips_network_without_dedicated_key(monkeypatch, tmp_path):
    monkeypatch.setattr("botmerge.settings._ENV_FILE", tmp_path / ".env")
    from demo.probe import main

    monkeypatch.delenv("BOTMERGE_GEMINI_API_KEY", raising=False)
    assert main() == 2


@pytest.mark.parametrize(
    "decision,reason,valid",
    [
        ("candidate", "Safe according to the model.", False),
        ("excluded", "Irrelevant.", False),
        ("clarify", "More information needed.", False),
        ("clarify", "Which customer task uses this indicator?", True),
    ],
)
def test_inference_cannot_clear_evidence_hold(fixture_page, spec, decision, reason, valid):
    spec["paths"]["/count"]["get"]["description"] = ""
    proposals = discover(fixture_page, "source", spec, semantic_review=True)
    profile = Profile(journeys=[Journey(task="Count items", passage=0, quote="catalog")], gaps=[])
    mapping = Mapping(path="/count", status=decision, reason=reason, journey=-1, fields=[])
    generator = FixedOutput(Mappings(operations=[mapping]))
    if valid:
        (result,) = map_candidates(generator, profile, proposals, spec)
        assert result.reason == reason and result.status == "clarify" and result.manifest is None
    else:
        with pytest.raises(ValueError):
            map_candidates(generator, profile, proposals, spec)


def test_owner_fields_cannot_expand_model_projection(registry, fixture_page, spec):
    scope = Scope(uuid4(), uuid4())
    registry.create(scope)
    (candidate,) = discover(fixture_page, "demo", spec)
    candidate.manifest["proposed_fields"] = ["total"]
    with pytest.raises(ValueError):
        approve(registry, scope, candidate, ["internal_note"], read_only_public_attestation=True)
    assert registry.active(scope) == {}
