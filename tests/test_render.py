"""Rehearse the hosted boundary with synthetic credentials and isolated Postgres."""

import asyncio
import base64
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from uuid import uuid4

import httpx
import pytest
import yaml
from psycopg.conninfo import conninfo_to_dict

from botmerge.inference import Journey, Profile
from botmerge.mcp_runtime import app_for
from botmerge.policy import Registry
from demo.workspace import local_postgres
from deploy import render

BASE = "https://workspace.onrender.com"


def test_blueprint(monkeypatch):
    blueprint = yaml.safe_load((Path(__file__).parents[1] / "render.yaml").read_text())
    (service,) = blueprint["services"]
    assert service["plan"] == "free" and service["autoDeployTrigger"] == "off"
    assert service["startCommand"] == ".venv/bin/python -m deploy.render"
    assert service["healthCheckPath"] == "/healthz"
    for item in service["envVars"]:
        name = item["key"]
        if name in ("DATABASE_URL_UNPOOLED", "BOTMERGE_GEMINI_API_KEY"):
            assert item == {"key": name, "sync": False}
        elif name.startswith("BOTMERGE_"):
            assert item == {"key": name, "generateValue": True}
    monkeypatch.delenv("BOTMERGE_PUBLIC_URL", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE + "/")
    assert render.public_url() == BASE
    monkeypatch.setenv("BOTMERGE_PUBLIC_URL", "https://chat.example.org")
    assert render.public_url() == "https://chat.example.org"
    for invalid in ("http://example.org", BASE + "/admin", "https://u:p@host.example", BASE + "?x"):
        monkeypatch.setenv("BOTMERGE_PUBLIC_URL", invalid)
        with pytest.raises(SystemExit):
            render.public_url()


def test_require_direct_tls_and_redact_errors(monkeypatch):
    monkeypatch.delenv("DATABASE_URL_UNPOOLED", raising=False)
    secret = uuid4().hex
    direct = f"postgresql://app:{secret}@database.example/app"
    for invalid in (
        direct.replace("database.", "database-pooler."),
        direct + "?sslmode=disable",
        direct + "?unknown=opt",
        "invalid-" + secret,
    ):
        monkeypatch.setenv("DATABASE_URL", invalid)
        with pytest.raises(SystemExit) as error:
            render.database_url()
        assert secret not in str(error.value)
    monkeypatch.setenv("DATABASE_URL", direct + "?sslmode=require&channel_binding=require")
    assert conninfo_to_dict(render.database_url())["sslmode"] == "verify-full"
    monkeypatch.delenv("BOTMERGE_GEMINI_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="BOTMERGE_GEMINI_API_KEY"):
        render.required("BOTMERGE_GEMINI_API_KEY")


def test_private_gateway():
    with render.private_gateway(app_for(Registry(""), {}, {})) as (url, thread):
        assert url.startswith("http://127.0.0.1:")
        assert httpx.get(url, trust_env=False).status_code == 403
    assert not thread.is_alive()


def test_hosted_restart_and_admission(tmp_path, monkeypatch):
    def scripted_profile(self, stage, payload, schema):
        assert stage == "profile"
        return Profile(
            journeys=[Journey(task="Check opening times", passage=0, quote=payload["passages"][0])],
            gaps=[],
        )

    monkeypatch.setattr(render.AdkGeneration, "generate", scripted_profile)
    for key in ("BOTMERGE_OWNER_PASSWORD", "BOTMERGE_GEMINI_API_KEY", "BOTMERGE_INVITE_KEY"):
        monkeypatch.setenv(key, uuid4().hex)
    monkeypatch.delenv("BOTMERGE_PRIVATE_DIR", raising=False)
    initial = render.required("BOTMERGE_OWNER_PASSWORD")
    changed = uuid4().hex
    with local_postgres(tmp_path) as dsn:
        asyncio.run(restart_and_admit(dsn, initial, changed))


@asynccontextmanager
async def client(dsn):
    with render.platform(BASE, dsn) as app:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=BASE, headers={"Origin": BASE}
            ) as session,
        ):
            yield session


async def restart_and_admit(dsn, initial, changed):
    async with client(dsn) as c:
        assert (await c.get("/healthz")).status_code == 200
        assert (await c.get("/")).status_code == (await c.get("/embed.js")).status_code == 200
        assert (await c.get("/mcp")).status_code == 404
        assert (await c.get("/v1/setup")).json() == {
            "available": False,
            "accounts": True,
            "signup": True,
        }
        assert (await c.get("/v1/me")).status_code == 401
        assert (await c.get("/", headers={"host": "other.example"})).status_code == 403
        login = {"password": initial}
        assert (await c.post("/v1/setup", json=login)).status_code == 403
        assert (
            await c.post("/v1/login", headers={"origin": "https://other.example"}, json=login)
        ).status_code == 403
        response = await c.post("/v1/login", json=login)
        assert response.status_code == 200
        cookie = response.headers["set-cookie"].lower()
        assert all(flag in cookie for flag in ("secure", "httponly", "samesite=strict"))
        account = (await c.get("/v1/me")).json()
        assert not account["open_dashboard"] and not account["sites"]
        assert (
            await c.post("/v1/password", json={"current": initial, "password": changed})
        ).status_code == 200
        encoded = base64.b64encode(b"The counter opens at nine every morning.").decode()
        created = await c.post(
            "/v1/bots",
            json={
                "name": "Rehearsal",
                "authorized": True,
                "documents": [{"name": "hours.txt", "content": encoded}],
            },
        )
        assert created.status_code == 201
        bot = created.json()["id"]
        path = f"/v1/bots/{bot}"
        deadline = monotonic() + 15
        while True:
            draft = (await c.get(path)).json()
            if draft["stage"] == "review":
                break
            assert draft["stage"] != "failed" and monotonic() < deadline
            await asyncio.sleep(0.25)
        released = await c.post(path + "/publish", json={"revision": draft["revision"]})
        assert released.json()["widget_url"] == f"{BASE}/widget/{bot}"

    async with client(dsn) as c:
        assert (await c.get(f"/widget/{bot}")).status_code == 200
        session = f"/v1/widget/{bot}/sessions"
        assert (await c.post(session, json={})).status_code == 403
        assert (await c.post("/v1/login", json=login)).status_code == 401
        assert (await c.post("/v1/login", json={"password": changed})).status_code == 200
        assert (await c.get("/v1/me")).json()["tenant"] == account["tenant"]
        assert (await c.get(path)).json()["published"]
        assert (await c.post(session, json={})).status_code == 200


def test_health_tracks_database_recovery_and_gateway():
    from threading import Event

    import psycopg
    from fastapi import FastAPI

    class Queue:
        unavailable = True

        def work_one(self):
            if self.unavailable:
                raise psycopg.OperationalError("synthetic disconnect")
            return False

    class Gateway:
        def is_alive(self):
            return alive.is_set()

    async def check():
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http,
        ):

            async def expect(status):
                async with asyncio.timeout(6):
                    while (await http.get("/healthz")).status_code != status:
                        await asyncio.sleep(0.05)

            await expect(503)
            queue.unavailable = False
            await expect(200)
            alive.clear()
            await expect(503)

    alive = Event()
    alive.set()
    app = FastAPI()
    queue = Queue()
    render.supervise(app, queue, Gateway())
    asyncio.run(check())
