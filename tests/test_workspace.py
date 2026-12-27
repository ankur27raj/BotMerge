"""Dashboard regressions against PostgreSQL, with deterministic synthetic inference."""

import asyncio
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import pgserver
import pytest

from botmerge.dashboard import PublishedAnswer, make_dashboard
from botmerge.inference import Journey, Mapping, Mappings, Profile
from botmerge.policy import Denied, Registry, Scope
from botmerge.transport import Origin
from botmerge.workspace import Conflict, Missing, Site, Source, Workspace
from fixtures.commerce.business import PUBLIC_READS, seed, serve


class TestProvider:
    __test__ = False

    def __init__(self):
        self.calls = []
        self.fail_next = False

    def generate(self, stage, payload, schema):
        self.calls.append(stage)
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("private diagnostic")
        if stage == "profile":
            return Profile(
                journeys=[Journey(task="Find products", passage=0, quote=payload["passages"][0])],
                gaps=[],
            )
        assert stage == "mapping"
        return Mappings(
            operations=[
                Mapping(
                    path=op["path"],
                    status="clarify" if op["needs_owner_evidence"] else "candidate",
                    reason="Is this public?" if op["needs_owner_evidence"] else "Public count",
                    journey=-1 if op["needs_owner_evidence"] else 0,
                    fields=[] if op["needs_owner_evidence"] else ["products"],
                )
                for op in payload["operations"]
            ]
        )


@pytest.fixture(scope="module")
def infrastructure():
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-web-") as tmp:
        root = Path(tmp)
        pg = pgserver.get_server(root / "pg")
        try:
            db = root / "business.db"
            seed(db, 12)
            proof = uuid4().hex.encode()
            with serve(db, "catalog", proof) as url:
                origin = Origin(url, True)
                source = Source(origin, "/openapi.json", PUBLIC_READS["catalog"])
                sites = {url: Site(origin, {"catalog": source})}
                yield Registry(pg.get_uri()), sites
        finally:
            pg.cleanup()


@pytest.fixture
def setup(infrastructure):
    registry, sites = infrastructure
    provider = TestProvider()
    w = Workspace(registry, sites, lambda: provider)
    w.initialize()
    name, password = str(uuid4()), str(uuid4())
    w.create_owner(name, password)
    session = w.login(name, password)
    tenant = w.owner(session)["tenant"]
    return w, provider, name, tenant, session


def test_checkpoint_retry_review_and_immediate_revocation(setup):
    w, provider, actor, tenant, owner_session = setup
    url = next(iter(w.sites))
    scope = w.create(tenant, "Store", url, [], actor)

    def change(action, **kwargs):
        w.change(scope, w.get(scope)["revision"], actor, action, **kwargs)

    with pytest.raises(Conflict):
        change("publish")
    assert w.work_one()
    # A new worker reconstructs the saved draft with the same private DB.
    w = Workspace(w.registry, w.sites, lambda: provider)
    assert w.get(scope)["stage"] == "understanding"
    assert w.work_one() and provider.calls == ["profile"]
    change("publish")
    basic = w.publication(scope)["revision"]
    invite = w.invite(scope, basic, url)
    viewer = w.admit_viewer(scope.bot, invite, "")
    assert w.viewer(scope.bot, viewer) == scope
    with pytest.raises(Denied):
        w.admit_viewer(scope.bot, invite, "")
    with pytest.raises(Denied):
        w.admit_viewer(scope.bot, invite + "x", "")
    with pytest.raises(Denied):
        w.viewer(uuid4(), viewer)
    with pytest.raises(Missing):
        w.get(Scope(uuid4(), scope.bot))
    change("sources", source="catalog", attest=True)
    provider.fail_next = True
    assert w.work_one() and w.get(scope)["stage"] == "failed"
    assert "private" not in w.get(scope)["error"]
    assert w.publication(scope)["revision"] == basic
    change("retry")
    assert w.work_one() and provider.calls == ["profile", "mapping", "mapping"]
    row = w.get(scope)
    proposals = {p["path"]: p for p in row["mapped"]["catalog"]}
    candidate = proposals["/catalog/count"]["id"]
    clarify = proposals["/indicator"]["id"]
    with pytest.raises(Conflict):
        change("publish")
    for proposal, attest in [
        (candidate, False),
        (clarify, True),
        (proposals["/checkout"]["id"], True),
    ]:
        with pytest.raises(ValueError):
            change("decision", candidate=proposal, decision="approved", attest=attest)
    change("decision", candidate=clarify, decision="rejected", clarification="Internal only")
    with pytest.raises(Conflict):
        w.change(scope, row["revision"], actor, "publish")
    change("decision", candidate=candidate, decision="approved", attest=True)
    assert w.registry.active(scope) == {}
    old_invite = w.invite(scope, basic, url)
    change("publish")
    published = w.publication(scope)
    assert published["revision"] > basic
    assert any(
        p.get("clarification") == "Internal only"
        for p in published["snapshot"]["mapped"]["catalog"]
    )
    with pytest.raises(Denied):
        w.admit_viewer(scope.bot, old_invite, "")
    grant, config = w.registry.active(scope)["catalog_snapshot"]
    assert config["fields"] == ["products"]
    response = PublishedAnswer(
        {"answer": "private buffered result"}, w, scope, published["revision"], grant, viewer
    )

    async def release():
        sent = []

        async def send(message):
            sent.append(message)

        await response({"type": "http"}, None, send)
        return sent

    assert asyncio.run(release())[0]["status"] == 200
    change("revoke", candidate=candidate)
    blocked = asyncio.run(release())
    assert blocked[0]["status"] == 409 and b"buffered" not in blocked[1]["body"]
    assert w.registry.active(scope) == {}
    change("unpublish")
    with pytest.raises(Denied):
        w.viewer(scope.bot, viewer)
    with pytest.raises(Missing):
        w.admit_viewer(scope.bot, None, owner_session)
    change("publish")
    assert w.registry.active(scope) == {}


def test_concurrent_create_and_cross_tenant_access(setup):
    w, _, actor, tenant, session = setup
    request_id = uuid4()
    url = next(iter(w.sites))

    def create(name):
        return w.create(tenant, name, url, [], actor, request_id)

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(create, ["Demo", "Demo"])
    assert a == b and len(w.summaries(tenant)) == 1
    with pytest.raises(Conflict):
        create("Another bot")
    with pytest.raises(Denied):
        w.change(Scope(uuid4(), a.bot), 1, actor, "publish")
    assert w.work_one() and w.work_one()
    w.change(a, w.get(a)["revision"], actor, "publish")
    other = str(uuid4())
    w.create_owner(other, other)
    with pytest.raises(Denied):
        w.admit_viewer(a.bot, None, w.login(other, other))
    w.logout(session)
    assert w.owner(session) is None


def test_http_boundary_and_management_auth(setup, tmp_path):
    w, _, actor, _, session = setup
    (tmp_path / "assets").mkdir()
    base = "http://127.0.0.1:8790"
    app = make_dashboard(w, base, actor, "", {}, {}, tmp_path, start_worker=False)

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=base
        ) as client:
            assert (await client.get("/v1/bots")).status_code == 401
            assert (
                await client.get("/v1/bots", headers={"Authorization": "Bearer " + session})
            ).status_code == 401
            client.cookies.set("bm_owner_session", session)
            assert (await client.get("/v1/me")).status_code == 200
            assert (
                await client.get("/v1/me", headers={"host": "untrusted.invalid"})
            ).status_code == 403
            assert (
                await client.post(
                    "/v1/logout", json={}, headers={"origin": "http://elsewhere.invalid"}
                )
            ).status_code == 403
            assert (
                await client.post(
                    "/v1/bots",
                    json={
                        "name": "Demo",
                        "website": next(iter(w.sites)),
                        "sources": [],
                        "authorized": False,
                    },
                    headers={"origin": base},
                )
            ).status_code == 422
            assert (
                await client.post("/v1/logout", json={}, headers={"origin": base})
            ).status_code == 200
            assert (await client.get("/v1/me")).status_code == 401

    asyncio.run(check())


def test_chat_sends_only_grounded_vocabulary():
    from contextlib import nullcontext

    from botmerge.chat import Route, choose
    from botmerge.discovery import Page

    payloads = []

    class Router:
        def generate(self, stage, payload, schema):
            payloads.append(payload)
            return Route(kind="passage", reference="0")

    class Local:
        def inference(self, scope):
            return nullcontext(Router())

    page = Page("Store", ("Public catalog count",), "https://example.invalid/", "hash")
    assert choose(Local(), None, page, [], "secret-987").kind == "abstain"
    assert not payloads
    assert choose(Local(), None, page, [], "catalog secret-987").kind == "passage"
    assert payloads == [{"keywords": ["catalog"], "passages": page.passages, "tools": []}]


def test_global_budget_stops_before_provider(setup):
    workspace, provider, _, _, _ = setup
    with workspace.connect() as db:
        db.execute("""INSERT INTO bm_model_budget VALUES ((now() AT TIME ZONE
        'America/Los_Angeles')::date,60) ON CONFLICT(day) DO UPDATE SET attempts=60""")
    try:
        with pytest.raises(Conflict), workspace.inference(None):
            pytest.fail("Exhausted budget allowed a generation")
        assert not provider.calls
    finally:
        with workspace.connect() as db:
            db.execute("DELETE FROM bm_model_budget")


def test_browser_acceptance(monkeypatch):
    import os
    import subprocess

    from botmerge.chat import Route
    from demo.run import endpoint
    from demo.workspace import ROOT, platform

    if os.getenv("BOTMERGE_TEST_BROWSER") != "1":
        pytest.skip("Set BOTMERGE_TEST_BROWSER=1 with the UI built and Chrome installed")

    class BrowserProvider(TestProvider):
        def generate(self, stage, payload, schema):
            if stage == "route":
                if payload["tools"]:
                    return Route(kind="tool", reference=payload["tools"][0]["name"])
                return Route(kind="passage", reference="1")
            if stage == "mapping" and "mapping" not in self.calls:
                self.fail_next = True
            return super().generate(stage, payload, schema)

    generator = BrowserProvider()
    password = str(uuid4())
    port = int(os.getenv("BOTMERGE_TEST_PORT", "18930"))
    monkeypatch.setenv("BOTMERGE_OWNER_PASSWORD", password)
    with (
        tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-browser-") as tmp,
        platform(Path(tmp) / "Research & Demo", port, generator=lambda: generator) as (
            app,
            workspace,
        ),
        endpoint(app, port),
    ):
        child_env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("BOTMERGE_") or k == "BOTMERGE_CHROME_PATH"
        }
        child_env.update(
            BOTMERGE_WEB_URL=f"http://127.0.0.1:{port}",
            BOTMERGE_OWNER_PASSWORD=password,
            BOTMERGE_TEST_BROWSER="1",
        )
        subprocess.run(["node", "web/qa.mjs"], cwd=ROOT, env=child_env, check=True, timeout=120)
        with workspace.connect() as db:
            events = [
                row["action"]
                for row in db.execute(
                    """SELECT action FROM bm_event JOIN bm_workspace USING (tenant,bot)
                    WHERE bm_workspace.name LIKE 'Acceptance %' ORDER BY bm_event.revision"""
                )
            ]
            assert events == [
                "create",
                "publish",
                "sources",
                "failed",
                "retry",
                "decision",
                "decision",
                "publish",
                "revoke",
                "unpublish",
            ]


def test_site_registration_preserves_legacy_state_and_tenant_isolation(setup):
    import hashlib
    import json

    w, _, actor, tenant, _ = setup
    address = "https://synthetic.invalid"
    other = uuid4()
    with w.connect() as db:
        db.execute(
            """INSERT INTO bm_site(tenant,website,challenge,verified)
            VALUES (%s,%s,'pending',false), (%s,'https://old.invalid','old',true)""",
            (tenant, address, tenant),
        )
    assert address not in w.sites_for(tenant)
    assert "https://old.invalid" in w.sites_for(tenant)
    for invalid in ["http://example.invalid", address + "/path", "https://example.invalid:bad"]:
        with pytest.raises(ValueError):
            w.register_site(tenant, invalid)
    assert w.register_site(tenant, address + "/") == {"website": address}
    w.register_site(tenant, address)
    assert address in w.sites_for(tenant)
    with w.connect() as db:
        row = db.execute(
            "SELECT verified,challenge FROM bm_site WHERE tenant=%s AND website=%s",
            (tenant, address),
        ).fetchone()
        assert row == {"verified": False, "challenge": "pending"}
    original = json.dumps(
        {"openapi": "3.1.0", "info": {"title": "Test", "version": "1"}, "paths": {}}
    )
    w.register_source(tenant, address, "imported", address, original, actor)
    with w.connect() as db:
        row = db.execute(
            "select original,digest from bm_source where tenant=%s and name='imported'", (tenant,)
        ).fetchone()
        assert (
            row["original"] == original
            and row["digest"] == hashlib.sha256(original.encode()).hexdigest()
        )
    assert address not in w.sites_for(other)
    with pytest.raises(Conflict):
        w.register_source(other, address, "imported", address, original, actor)


def test_registered_site_onboarding_and_refresh_without_ownership_file(
    setup, monkeypatch, tmp_path
):
    from botmerge import knowledge

    w, _, actor, _, session = setup
    address = "https://business.invalid"
    calls = []

    def fetch(origin, path, media_type):
        assert origin.url == address and not origin.local_fixture
        calls.append(path)
        if path == "/robots.txt":
            return b"User-agent: *\nAllow: /"
        assert path == "/"
        return b"<main><p>Browse available products online.</p></main>"

    monkeypatch.setattr(knowledge, "fetch", fetch)
    (tmp_path / "assets").mkdir()
    base = "http://127.0.0.1:8790"
    app = make_dashboard(w, base, actor, "", {}, {}, tmp_path, start_worker=False)

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=base, headers={"origin": base}
        ) as client:
            body = {"website": address}
            assert (await client.post("/v1/sites", json=body)).status_code == 401
            client.cookies.set("bm_owner_session", session)
            assert (await client.post("/v1/sites", json=body)).json() == body
            assert address in [site["url"] for site in (await client.get("/v1/me")).json()["sites"]]
            assert not calls
            bot = (
                await client.post(
                    "/v1/bots", json={**body, "name": "Test", "sources": [], "authorized": True}
                )
            ).json()
            path = "/v1/bots/" + bot["id"]
            assert w.work_one() and w.work_one()
            draft = (await client.get(path)).json()
            assert draft["stage"] == "review"
            published = (
                await client.post(path + "/publish", json={"revision": draft["revision"]})
            ).json()
            assert (
                published["host_url"] is None
                and published["widget_url"] == base + "/widget/" + bot["id"]
            )
            assert (await client.post("/v1/widget/" + bot["id"] + "/sessions", json={})).is_success
            assert (
                await client.post(path + "/knowledge", json={"revision": published["revision"]})
            ).is_success
            assert w.work_one() and w.work_one()
            assert (await client.get(path)).json()["stage"] == "review"
            assert calls == ["/robots.txt", "/"] * 2

    asyncio.run(check())


def test_dispatch_is_bound_to_active_viewer_and_publication(setup):
    from botmerge.policy import ViewerAccess

    w, _, actor, tenant, owner = setup
    scope = w.create(tenant, "Session scope", next(iter(w.sites)), [], actor)
    assert w.work_one() and w.work_one()
    w.change(scope, w.get(scope)["revision"], actor, "publish")
    revision = w.publication(scope)["revision"]
    token = w.admit_viewer(scope.bot, None, owner)
    viewer = ViewerAccess(scope, w.digest(token), revision)
    grant = w.registry.publish(scope, "read", {"fields": ["count"]})
    calls = []
    w.registry.admit(scope, grant, lambda: calls.append(True), viewer=viewer)
    for wrong in (
        ViewerAccess(scope, bytes(32), revision),
        ViewerAccess(scope, viewer.viewer_digest, revision + 1),
        ViewerAccess(Scope(uuid4(), scope.bot), viewer.viewer_digest, revision),
    ):
        with pytest.raises(Denied):
            w.registry.admit(scope, grant, lambda: calls.append(True), viewer=wrong)
    with w.connect() as db:
        db.execute("update bm_viewer set expires_at=now() where digest=%s", (viewer.viewer_digest,))
    with pytest.raises(Denied):
        w.registry.admit(scope, grant, lambda: calls.append(True), viewer=viewer)
    assert calls == [True]


def test_source_versions_rollback_preserves_current_authority(setup):
    import json

    from botmerge.transport import fetch

    w, provider, actor, tenant, _ = setup
    website = next(iter(w.sites))
    original = fetch(w.sites[website].origin, "/openapi.json", "application/json").decode()
    spec = json.loads(original)
    w.register_source(tenant, website, "imported", website, original, actor)
    scope = w.create(tenant, "Versioned", website, ["imported"], actor)

    def change(action, **args):
        w.change(scope, w.get(scope)["revision"], actor, action, **args)

    def review():
        for items in w.get(scope)["mapped"].values():
            for proposal in items:
                if proposal["status"] == "candidate":
                    change("decision", candidate=proposal["id"], decision="approved", attest=True)
        change("publish")

    for _ in range(3):
        assert w.work_one()
    review()
    v1 = w.publication(scope)
    active = w.registry.active(scope)
    grant = active["imported_snapshot"][0]
    with pytest.raises(ValueError):
        w.register_source(tenant, website, "imported", website, "invalid", actor, expected=1)
    assert w.publication(scope) is v1
    spec["paths"]["/catalog/count"]["get"]["description"] += " Changed read contract."
    replacement = json.dumps(spec)
    result = w.register_source(tenant, website, "imported", website, replacement, actor, expected=1)
    assert result == {"source": "imported", "version": 2, "changed_paths": ["/catalog/count"]}
    assert provider.calls.count("profile") == 1
    assert set(w.registry.active(scope)) == {"imported_indicator"}
    assert w.registry.active(scope)["imported_indicator"][0] == active["imported_indicator"][0]
    with pytest.raises(Conflict):
        w.register_source(tenant, website, "imported", website, original, actor, expected=1)
    provider.fail_next = True
    assert w.work_one() and w.get(scope)["stage"] == "failed"
    assert w.publication(scope) is v1
    change("retry")
    assert w.work_one()
    review()
    v2 = w.publication(scope)
    assert (
        v2["revision"] > v1["revision"]
        and w.registry.active(scope)["imported_snapshot"][0] != grant
    )
    change("rollback", target=v1["revision"])
    restored = w.publication(scope)
    assert restored["revision"] > v2["revision"] and not w.registry.active(scope)
    assert restored["snapshot"]["grants"] == {}
    change("rollback", target=v2["revision"])
    assert not w.registry.active(scope) and len(w.versions(scope)) == 4
    with w.connect() as db:
        assert (
            db.execute(
                "SELECT original FROM bm_source_history WHERE tenant=%s AND name='imported' AND version=1",
                (tenant,),
            ).fetchone()["original"]
            == original
        )
    assert not w.versions(Scope(uuid4(), scope.bot))


def test_admission_isolated_across_simultaneous_viewers_and_workers(setup):
    from threading import Event

    from botmerge.workspace import RateLimited

    w, _, actor, tenant, _ = setup
    scope = w.create(tenant, "Concurrent", next(iter(w.sites)), [], actor)
    # This test owns its time window. Previously completed checks use separate tenants.
    with w.connect() as db:
        db.execute("DELETE FROM bm_chat_admission")
    first, second = b"1" * 32, b"2" * 32
    entered, finish = Event(), Event()

    def hold():
        with w.chat_turn(scope, first):
            entered.set()
            assert finish.wait(5)

    with ThreadPoolExecutor(max_workers=2) as threads:
        running = threads.submit(hold)
        assert entered.wait(5)
        try:
            with pytest.raises(Conflict), w.chat_turn(scope, first):
                pytest.fail("second concurrent turn for same viewer")
            with w.chat_turn(scope, second):
                pass
        finally:
            finish.set()
        running.result()
    for _ in range(5):
        with w.chat_turn(scope, first):
            pass
    w2 = Workspace(w.registry, w.sites, w.generator)
    with pytest.raises(RateLimited), w2.chat_turn(scope, first):
        pytest.fail("viewer exceeded shared quota")
    with w2.chat_turn(scope, second):
        pass
    with pytest.raises(RateLimited), w.chat_turn(scope, b"3" * 32):
        pytest.fail("tenant exceeded quota")


def test_knowledge_refresh_publish_and_rollback_through_widget(tmp_path, monkeypatch):
    import base64

    from botmerge.chat import Route
    from demo.run import endpoint
    from demo.workspace import platform

    class Provider(TestProvider):
        def generate(self, stage, payload, schema):
            if stage == "route":
                return Route(kind="passage", reference=str(payload.get("passage_ids", [0])[0]))
            return super().generate(stage, payload, schema)

    def document(value):
        return {
            "name": "collection.txt",
            "content": base64.b64encode(f"Luggage collection closes at {value}.".encode()).decode(),
        }

    password, port = str(uuid4()), 18491
    monkeypatch.setenv("BOTMERGE_OWNER_PASSWORD", password)
    url = f"http://127.0.0.1:{port}"
    with (
        platform(tmp_path, port, generator=Provider, start_worker=False) as (app, w),
        endpoint(app, port),
        httpx.Client(base_url=url, headers={"origin": url}, trust_env=False) as client,
    ):
        client.post("/v1/login", json={"password": password}).raise_for_status()
        website = client.get("/v1/me").json()["sites"][0]["url"]
        row = client.post(
            "/v1/bots",
            json={
                "name": "Revision test",
                "sources": [],
                "website": website,
                "authorized": True,
                "documents": [document("noon")],
            },
        ).json()
        path = "/v1/bots/" + row["id"]
        widget = "/v1/widget/" + row["id"]

        def change(action, **body):
            revision = client.get(path).json()["revision"]
            response = client.post(path + "/" + action, json={"revision": revision, **body})
            response.raise_for_status()
            return response.json()

        assert w.work_one() and w.work_one()
        first = change("publish")["published_revision"]
        session = client.post(widget + "/sessions", json={}).json()["token"]

        def ask():
            response = client.post(
                widget + "/messages",
                headers={"Authorization": "Bearer " + session},
                json={"question": "Luggage collection?"},
            )
            response.raise_for_status()
            return response.json()

        original = ask()
        assert "noon" in original["answer"]
        change("knowledge", documents=[document("midnight")])
        assert ask() == original
        assert w.work_one() and w.work_one()
        preview = client.get(path + "/knowledge").json()
        assert any("midnight" in p["text"] and "collection.txt" in p["source"] for p in preview)
        assert all("noon" not in p["text"] for p in preview)
        second = change("publish")["published_revision"]
        corrected = ask()
        assert "midnight" in corrected["answer"] and corrected["citations"] != original["citations"]
        assert client.post(path + "/knowledge", json={"revision": first}).status_code == 409
        third = change("rollback", target=first)["published_revision"]
        assert first < second < third and ask() == original
        change("knowledge")
        assert w.work_one() and w.work_one()
        assert client.get(path).json()["documents"] == ["collection.txt"]
        change("knowledge", documents=[])
        assert w.work_one() and w.work_one()
        assert all(
            "collection.txt" not in p["source"] for p in client.get(path + "/knowledge").json()
        )


def test_concurrent_legacy_publication_preparation_is_shared(setup, monkeypatch):
    import base64
    from threading import Barrier
    from time import sleep

    from botmerge import knowledge

    w, _, actor, tenant, _ = setup
    docs = [
        {
            "name": f"policy-{i}.txt",
            "content": base64.b64encode(f"Locker reservations last {i} hours.".encode()).decode(),
        }
        for i in (24, 72)
    ]
    scope = w.create(
        tenant, "Backdated publication", next(iter(w.sites)), [], actor, documents=docs
    )
    while w.get(scope)["stage"] in {"queued", "understanding"}:
        assert w.work_one()
    assert w.get(scope)["stage"] == "review"
    w.change(scope, w.get(scope)["revision"], actor, "publish")
    with w.connect() as db:
        db.execute(
            """UPDATE bm_publication SET snapshot=snapshot #- '{page,conflicts}' #- '{page,index}'
                   WHERE tenant=%s AND bot=%s""",
            (tenant, scope.bot),
        )
    original = knowledge.index_passages
    builds = []

    def build(*args):
        builds.append(1)
        sleep(0.03)
        return original(*args)

    monkeypatch.setattr(knowledge, "index_passages", build)
    gate = Barrier(4)

    def load(_):
        gate.wait(timeout=5)
        return w.publication(scope), w.registry.shared_tools(scope)

    with ThreadPoolExecutor(max_workers=4) as threads:
        results = list(threads.map(load, range(4)))
    assert all(bundle is results[0][0] and tools is results[0][1] for bundle, tools in results)
    page = results[0][0]["page"]
    ids, conflicts = knowledge.knowledge_selection(page, "How long do locker reservations last?")
    assert not ids and len(conflicts) == 2 and builds == [1]
    from dataclasses import replace

    assert knowledge.relevant(replace(page, index={}), "locker") == [] and builds == [1]


def test_api_only_exact_path_intake_approval_and_refresh(setup, monkeypatch):
    from botmerge import intake

    w, provider, actor, tenant, owner = setup
    site = next(iter(w.sites))
    calls = []
    original = intake.fetch

    def observe(origin, path, *args, **kwargs):
        calls.append(path)
        return original(origin, path, *args, **kwargs)

    monkeypatch.setattr(intake, "fetch", observe)
    request_id = uuid4()

    def create(path):
        return w.create(tenant, "API only", "", [], actor, request_id, endpoint=site + path)

    scope = create("/catalog/count")
    assert create("/catalog/count") == scope
    with pytest.raises(Conflict):
        create("/indicator")
    for _ in range(3):
        assert w.work_one()
    draft = w.get(scope)
    assert draft["stage"] == "review"
    assert provider.calls == ["profile", "mapping"] and calls == ["/openapi.json"]
    (read,) = draft["mapped"]["api"]
    assert read["path"] == "/catalog/count"
    assert read["manifest"]["usage"]["use_when"]
    assert not w.registry.active(scope)
    with pytest.raises(Conflict):
        w.change(scope, draft["revision"], actor, "publish")
    w.change(
        scope,
        draft["revision"],
        actor,
        "decision",
        candidate=read["id"],
        decision="approved",
        attest=True,
    )
    w.change(scope, w.get(scope)["revision"], actor, "publish")
    published = w.publication(scope)
    assert published["snapshot"]["prompt"]["context"]["tasks"] == ["Find products"]
    assert w.admit_viewer(scope.bot, None, owner)
    assert w.registry.active(scope)["api_snapshot"][1]["origin"] == site
    w.change(scope, w.get(scope)["revision"], actor, "knowledge")
    for _ in range(3):
        assert w.work_one()
    assert w.get(scope)["sources"] == ["api"]
    assert w.publication(scope) is published
    assert calls == ["/openapi.json"] * 2


def test_parallel_readers_resume_only_interrupted_branch(setup, monkeypatch):
    import base64
    from threading import Barrier

    from botmerge import knowledge, workspace

    w, provider, actor, tenant, _ = setup
    url = next(iter(w.sites))
    barrier = Barrier(3)
    calls = []

    def branch(name, fn):
        def wrapped(*args):
            calls.append(name)
            if calls.count(name) == 1:
                barrier.wait(5)
                if name == "api":
                    raise RuntimeError("private diagnostic")
            return fn(*args)

        return wrapped

    monkeypatch.setattr(knowledge, "crawl", branch("website", knowledge.crawl))
    monkeypatch.setattr(knowledge, "read_documents", branch("documents", knowledge.read_documents))
    monkeypatch.setattr(workspace, "analyze", branch("api", workspace.analyze))
    doc = {
        "name": "policy.txt",
        "content": base64.b64encode(b"Product information is public.").decode(),
    }
    scope = w.create(
        tenant,
        "Parallel",
        url,
        [],
        actor,
        documents=[doc],
        endpoint=url,
        docs_url=url + "/openapi.json",
    )
    assert w.work_one()
    failed = w.get(scope)
    assert failed["stage"] == "failed" and "private" not in failed["error"]
    assert set(failed["collected"]) == {"website", "documents"} and provider.calls == []
    reloaded = Workspace(w.registry, w.sites, lambda: provider)
    reloaded.change(scope, failed["revision"], actor, "retry")
    for _ in range(3):
        assert reloaded.work_one()
    assert reloaded.get(scope)["stage"] == "review"
    assert sorted(calls) == ["api", "api", "documents", "website"]
    assert provider.calls == ["profile", "mapping"]


def test_independent_spec_and_input_boundaries(setup):
    import json

    from botmerge.transport import fetch

    w, provider, actor, tenant, _ = setup
    for values in (
        {},
        {"docs_url": "http://127.0.0.1:3999/path"},
        {"endpoint": "https://user:pass@x.invalid"},
        {"docs_url": "https://x.invalid/spec?secret=value"},
        {"spec": "{}"},
    ):
        with pytest.raises(ValueError):
            w.create(tenant, "Invalid", "", [], actor, **values)
    url = next(iter(w.sites))
    spec = json.loads(fetch(w.sites[url].origin, "/openapi.json", "application/json"))
    spec["servers"] = [{"url": "https://api.business.invalid"}]
    scope = w.create(tenant, "File", "", [], actor, spec=json.dumps(spec))
    for _ in range(3):
        assert w.work_one()
    record = w.get(scope)
    assert record["stage"] == "review"
    assert record["collected"]["api"]["contract"]["origin"] == "https://api.business.invalid"
    assert all(p["status"] == "excluded" for p in record["mapped"]["api"] if p["method"] != "GET")
    assert not w.registry.active(scope)
    spec.pop("servers")
    scope = w.create(tenant, "Unbound", "", [], actor, spec=json.dumps(spec))
    assert w.work_one() and w.work_one()
    assert "API origin" in w.get(scope)["collected"]["api"]["warning"]
    assert not w.get(scope)["sources"] and provider.calls.count("mapping") == 1


def test_uploaded_website_contract_remains_versioned_and_reusable(setup):
    from botmerge.transport import fetch

    w, _, actor, tenant, _ = setup
    site = next(iter(w.sites))
    original = fetch(w.sites[site].origin, "/openapi.json", "application/json").decode()
    request_id = uuid4()

    def create():
        return w.create(
            tenant,
            "Uploaded",
            site,
            [],
            actor,
            request_id,
            endpoint=site + "/",
            spec=original,
            source_name="uploaded",
        )

    scope = create()
    assert create() == scope
    assert w.sites_for(tenant)[site].sources["uploaded"].version == 1
    for _ in range(3):
        assert w.work_one()

    def revision():
        return next(
            p["manifest"]["source_revision"]
            for p in w.get(scope)["mapped"]["uploaded"]
            if p["path"] == "/catalog/count"
        )

    assert revision() == 1
    w.register_source(
        tenant,
        site,
        "uploaded",
        site,
        original.replace("read-only count", "read-only total"),
        actor,
        expected=1,
    )
    assert w.get(scope)["stage"] == "queued"
    assert w.work_one()
    assert revision() == 2


def test_passwordless_dashboard_is_local_and_tenant_scoped(setup, tmp_path):
    w, _, actor, tenant, _ = setup
    (tmp_path / "assets").mkdir()
    base = "http://127.0.0.1:8790"
    with pytest.raises(ValueError, match="loopback"):
        make_dashboard(w, "https://example.com", actor, "", {}, {}, tmp_path, open_dashboard=True)
    app = make_dashboard(
        w, base, actor, "", {}, {}, tmp_path, start_worker=False, open_dashboard=True
    )
    site = next(iter(w.sites))
    scope = w.create(tenant, "Test", "", [], actor, endpoint=site + "/catalog/count")
    for _ in range(3):
        assert w.work_one()

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=base
        ) as client:
            me = (await client.get("/v1/me")).json()
            assert me["open_dashboard"] and me["tenant"] == str(tenant)
            assert not client.cookies
            assert (await client.post("/v1/bots", json={})).status_code == 403
            client.headers["Origin"] = base
            assert (await client.post("/v1/logout", json={})).status_code == 404
            url = "/v1/bots/" + str(scope.bot)
            draft = (await client.get(url)).json()
            (op,) = draft["proposals"]
            assert op["review"]["fields"] == ["products"]
            decision = {
                "revision": draft["revision"],
                "id": op["id"],
                "decision": "approved",
                "attest": True,
                "fields": ["products"],
            }
            for invalid in ({"fields": ["internal_note"]}, {"attest": False}, {"fields": []}):
                assert (
                    await client.post(url + "/decisions", json={**decision, **invalid})
                ).status_code == 422
            reviewed = (await client.post(url + "/decisions", json=decision)).json()
            assert reviewed["proposals"][0]["decision"] == "approved"
            assert not w.registry.active(scope)
            assert (
                await client.post(url + "/publish", json={"revision": reviewed["revision"]})
            ).is_success
            viewer = "/v1/widget/" + str(scope.bot) + "/sessions"
            assert (await client.post(viewer, json={"invite": "invalid"})).status_code == 403
            session = (await client.post(viewer, json={})).json()
            assert w.viewer(scope.bot, session["token"]) == scope
            with pytest.raises(Denied):
                w.admit_viewer(scope.bot, None, "", preview_tenant=uuid4())
        transport = httpx.ASGITransport(app=app, client=("192.0.2.10", 9999))
        async with httpx.AsyncClient(transport=transport, base_url=base) as client:
            assert (await client.get("/v1/me")).status_code == 403

    asyncio.run(check())


def test_verified_installation_revokes_links_and_sessions(setup, tmp_path, monkeypatch):
    from botmerge import installation

    w, _, actor, tenant, session = setup
    site = next(iter(w.sites))
    scope = w.create(tenant, "Site", site, [], actor)
    assert w.work_one() and w.work_one()
    w.change(scope, w.get(scope)["revision"], actor, "publish")
    host = "https://partner.example"
    base = "http://127.0.0.1:8790"
    (tmp_path / "assets").mkdir()
    app = make_dashboard(w, base, actor, "", {}, {}, tmp_path, start_worker=False, allow_setup=True)
    path = f"/v1/bots/{scope.bot}"
    current = w.get(scope)["revision"]
    page = [b"<html>not installed</html>"]

    def fetch(origin, resource, media, **kw):
        assert origin.url == host and resource == "/"
        return page[0]

    monkeypatch.setattr(installation, "fetch", fetch)
    from urllib.robotparser import RobotFileParser

    rules = RobotFileParser()
    rules.parse([])
    monkeypatch.setattr(installation, "robots", lambda _: rules)

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=base, headers={"origin": base}
        ) as c:
            assert not (await c.get("/v1/setup")).json()["available"]
            assert (await c.post("/v1/setup", json={"password": str(uuid4())})).status_code == 403
            preview = w.admit_viewer(scope.bot, None, session)
            start = {"action": "start", "origin": host, "revision": current}
            url = path + "/installation"
            assert (await c.post(url, json=start)).status_code == 401
            c.cookies.set("bm_owner_session", session)
            detail = (await c.post(url, json=start)).json()
            rev = detail["revision"]
            assert (await c.post(path + "/invite", json={"revision": rev})).status_code == 409
            verify = {"action": "verify", "revision": rev}
            assert (await c.post(url, json=verify)).status_code == 409
            page[0] = detail["embed"].encode()
            detail = (await c.post(url, json=verify)).json()
            rev = detail["revision"]
            assert detail["installation"]["verified"]

            async def invite():
                response = await c.post(path + "/invite", json={"revision": rev})
                return response.json()["url"].split("#bm-invite=")[1]

            first, second = await invite(), await invite()
            visitor = w.admit_viewer(scope.bot, first, "")
            with pytest.raises(Denied):
                w.admit_viewer(scope.bot, first, "")
            assert w.viewer(scope.bot, visitor) == scope
            assert (await c.post(url, json={"action": "disconnect", "revision": rev})).is_success
            with pytest.raises(Denied):
                w.viewer(scope.bot, visitor)
            with pytest.raises(Denied):
                w.admit_viewer(scope.bot, second, "")
            assert w.viewer(scope.bot, preview) == scope
            w.logout(session)
            with pytest.raises(Denied):
                w.viewer(scope.bot, preview)

    asyncio.run(check())


def test_bot_contract_changes_are_scoped_and_versioned(setup):
    import json

    from botmerge import source_admin
    from botmerge.dashboard import SourceEdit
    from botmerge.transport import fetch

    w, _, actor, tenant, _ = setup
    origin = next(iter(w.sites))
    spec = json.loads(fetch(w.sites[origin].origin, "/openapi.json", "application/json"))
    scope = w.create(tenant, "Standalone", "", [], actor, endpoint=origin + "/catalog/count")
    for _ in range(3):
        assert w.work_one()

    def edit(action, source, *, revision=None, **kwargs):
        body = SourceEdit(
            action=action,
            source=source,
            authorized=True,
            revision=revision or w.get(scope)["revision"],
            **kwargs,
        )
        source_admin.edit(w, scope, actor, body)

    def publish():
        for items in w.get(scope)["mapped"].values():
            for p in items:
                if p["status"] == "candidate" and not p["decision"]:
                    w.change(
                        scope,
                        w.get(scope)["revision"],
                        actor,
                        "decision",
                        candidate=p["id"],
                        attest=True,
                        decision="approved",
                    )
        w.change(scope, w.get(scope)["revision"], actor, "publish")

    publish()
    v1 = w.get(scope)["revision"]
    grants = w.registry.active(scope)
    with pytest.raises(Conflict):
        edit("add", "duplicate", endpoint=origin + "/catalog/count", spec=json.dumps(spec))
    with pytest.raises(ValueError):
        edit("replace", "api", endpoint=origin, spec="invalid")
    assert w.registry.active(scope) == grants
    other = "https://other.example"
    spec["servers"] = [{"url": other}]
    edit("add", "other", spec=json.dumps(spec))
    assert w.work_one()
    publish()
    assert w.registry.active(scope)["api_snapshot"] == grants["api_snapshot"]
    with pytest.raises(Conflict):
        edit("remove", "other", revision=v1)
    edit("remove", "other")
    assert w.registry.active(scope) == grants
    publish()
    w.change(scope, w.get(scope)["revision"], actor, "rollback", target=v1)
    assert w.registry.active(scope) == grants
    edit("replace", "api", spec=json.dumps(spec))
    assert not w.registry.active(scope)
    for _ in range(3):
        assert w.work_one()
    publish()
    row = w.get(scope)
    assert row["sources"] == ["api"]
    assert row["managed"]["api"]["version"] == 2
    assert w.registry.active(scope)["api_snapshot"][1]["origin"] == other
    w.change(scope, row["revision"], actor, "knowledge")
    for _ in range(3):
        assert w.work_one()
    assert w.get(scope)["stage"] == "review"


def test_correct_failed_api_import_in_place(setup):
    from botmerge import source_admin
    from botmerge.dashboard import SourceEdit

    w, _, actor, tenant, _ = setup
    origin = next(iter(w.sites))
    scope = w.create(tenant, "Correct input", "", [], actor, endpoint=origin + "/missing")
    assert w.work_one()
    row = w.get(scope)
    assert row["stage"] == "failed" and not row["sources"]
    (draft,) = source_admin.describe(w, scope, row)
    assert draft["endpoint"] == origin + "/missing" and draft["editable"]
    body = SourceEdit(
        revision=row["revision"],
        action="replace",
        source=draft["name"],
        endpoint=origin + "/catalog/count",
        authorized=True,
    )
    source_admin.edit(w, scope, actor, body)
    for _ in range(3):
        assert w.work_one()
    updated = w.get(scope)
    assert updated["stage"] == "review"
    assert updated["sources"] == ["api"] and updated["managed"]["api"]["version"] == 1


def test_release_checks_expiry_after_lock_and_field_replacement(setup):
    w, _, actor, tenant, owner = setup
    scope = w.create(tenant, "Release", next(iter(w.sites)), [], actor)
    assert w.work_one() and w.work_one()
    w.change(scope, w.get(scope)["revision"], actor, "publish")
    revision = w.publication(scope)["revision"]
    token = w.admit_viewer(scope.bot, None, owner)
    grant = w.registry.publish(scope, "lookup", {"fields": ["count", "details"]})
    response = PublishedAnswer({"answer": "sensitive"}, w, scope, revision, grant, token)

    async def release():
        sent = []

        async def send(event):
            sent.append(event)

        await response({"type": "http"}, None, send)
        return sent

    async def during_lock():
        with w.registry.guard(scope) as db:
            task = asyncio.create_task(release())
            async with asyncio.timeout(1.5):
                while not db.execute(
                    "SELECT 1 FROM pg_locks WHERE NOT granted AND pid <> pg_backend_pid()"
                ).fetchone():
                    await asyncio.sleep(0.01)
            # Expire after the writer started its transaction, before admission.
            db.execute(
                "UPDATE bm_viewer SET expires_at=clock_timestamp() WHERE digest=%s",
                (w.digest(token),),
            )
        return await task

    assert asyncio.run(release())[0]["status"] == 200
    result = asyncio.run(during_lock())
    assert result[0]["status"] == 409 and b"sensitive" not in result[1]["body"]
    token = w.admit_viewer(scope.bot, None, owner)
    response = PublishedAnswer({"answer": "sensitive"}, w, scope, revision, grant, token)
    w.registry.publish(scope, "lookup", {"fields": ["count"]})
    result = asyncio.run(release())
    assert result[0]["status"] == 409 and b"sensitive" not in result[1]["body"]


def test_provider_retry_obeys_same_daily_budget(setup):
    w, *_ = setup
    with w.connect() as db:
        row = db.execute(
            "SELECT attempts FROM bm_model_budget WHERE day=(now() AT TIME ZONE 'America/Los_Angeles')::date"
        ).fetchone()
        db.execute(
            "INSERT INTO bm_model_budget VALUES ((now() AT TIME ZONE 'America/Los_Angeles')::date,59) ON CONFLICT(day) DO UPDATE SET attempts=59"
        )
    try:
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(lambda _: w._reserve_retry(), range(2))) == [False, True]
        with pytest.raises(Conflict):
            w.reserve_generation()
    finally:
        with w.connect() as db:
            db.execute(
                "UPDATE bm_model_budget SET attempts=%s WHERE day=(now() AT TIME ZONE 'America/Los_Angeles')::date",
                (row["attempts"] if row else 0,),
            )
