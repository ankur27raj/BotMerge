"""Self-service workspaces on the deployment path. All data and inference are synthetic."""

import asyncio
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest
from google.adk.models import Gemini
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from botmerge.inference import Journey, Profile
from botmerge.policy import Registry, Scope
from botmerge.workspace import Conflict, Workspace
from demo.run import endpoint
from demo.workspace import local_postgres
from deploy import render


@pytest.fixture
def database(tmp_path, monkeypatch):
    for key in ("BOTMERGE_OWNER_PASSWORD", "BOTMERGE_GEMINI_API_KEY", "BOTMERGE_INVITE_KEY"):
        monkeypatch.setenv(key, uuid4().hex)
    monkeypatch.delenv("BOTMERGE_PRIVATE_DIR", raising=False)
    monkeypatch.delenv("BOTMERGE_ALLOW_SIGNUP", raising=False)
    with local_postgres(tmp_path) as dsn:
        yield dsn


def test_named_account_access_and_registration_switch(database, monkeypatch):
    origin = "https://testing.example"
    account = {"username": "Test_USER", "password": uuid4().hex}
    initial = account.copy()

    async def check():
        def client(app):
            return httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=origin, headers={"origin": origin}
            )

        with render.platform(origin, database) as app:
            async with app.router.lifespan_context(app), client(app) as c, client(app) as other:
                assert (
                    await c.post(
                        "/v1/signup", json=account, headers={"origin": "https://other.example"}
                    )
                ).status_code == 403
                for bad in (
                    {"username": render.OWNER},
                    {"username": "a b"},
                    {"password": "short"},
                    {"tenant": str(uuid4())},
                ):
                    assert (await c.post("/v1/signup", json=account | bad)).status_code == 422
                created = await c.post("/v1/signup", json=account)
                assert created.status_code == 200 and created.json()["owner"] == "test_user"
                assert "secure" in created.headers["set-cookie"].lower()
                tenant = (await c.get("/v1/me")).json()["tenant"]
                assert (
                    await other.post("/v1/signup", json=account | {"username": "test_user"})
                ).status_code == 409
                assert (await other.get("/v1/me")).status_code == 401
                assert (await other.post("/v1/login", json=account)).status_code == 200
                account["password"] = uuid4().hex
                assert (
                    await c.post(
                        "/v1/password",
                        json={"current": initial["password"], "password": account["password"]},
                    )
                ).status_code == 200
                assert (await c.get("/v1/me")).json()["tenant"] == tenant
                assert (await other.get("/v1/me")).status_code == 401
                for _ in range(2):
                    assert (await other.post("/v1/signup", json=account)).status_code == 409
                assert (await other.post("/v1/signup", json=account)).status_code == 429

        monkeypatch.setenv("BOTMERGE_ALLOW_SIGNUP", "false")
        with render.platform(origin, database) as app:
            async with app.router.lifespan_context(app), client(app) as c:
                assert not (await c.get("/v1/setup")).json()["signup"]
                assert (await c.post("/v1/signup", json=account)).status_code == 403
                assert (await c.post("/v1/login", json=initial)).status_code == 401
                assert (await c.post("/v1/login", json=account)).status_code == 200
                assert (await c.get("/v1/me")).json()["tenant"] == tenant
                assert (await c.post("/v1/logout", json={})).status_code == 200
                assert (
                    await c.post("/v1/login", json={"password": account["password"]})
                ).status_code == 401
                assert (
                    await c.post(
                        "/v1/login", json={"password": os.environ["BOTMERGE_OWNER_PASSWORD"]}
                    )
                ).status_code == 200
                assert (await c.get("/v1/me")).json()["tenant"] != tenant

    asyncio.run(check())


def test_account_allowance_includes_retries_and_reserves_owner_capacity(database):
    w = Workspace(Registry(database), {}, render.AdkGeneration)
    w.initialize()
    owner, *accounts = [uuid4() for _ in range(6)]
    w.primary_tenant = owner
    with w.connect() as db:
        for tenant in (owner, *accounts):
            db.execute("INSERT INTO bm_owner VALUES (%s,%s,'unused')", (tenant, str(tenant)))
        for tenant in accounts[:4]:
            db.execute(
                "INSERT INTO bm_tester_budget VALUES ((now() AT TIME ZONE 'America/Los_Angeles')::date,%s,%s)",
                (tenant, 10 if tenant == accounts[0] else 12),
            )
        db.execute(
            "INSERT INTO bm_model_budget VALUES ((now() AT TIME ZONE 'America/Los_Angeles')::date,46)"
        )
    with w.inference(Scope(accounts[0], uuid4())) as generator, ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: generator.reserve_retry(), range(2))) == [False, True]
    with pytest.raises(Conflict, match="12 daily"):
        w.reserve_generation(accounts[0])
    with pytest.raises(Conflict, match="shared"):
        w.reserve_generation(accounts[-1])
    w.reserve_generation(owner)
    with w.connect() as db:
        assert db.execute("SELECT attempts FROM bm_model_budget").fetchone()["attempts"] == 49
        assert (
            db.execute("SELECT sum(attempts) AS used FROM bm_tester_budget").fetchone()["used"]
            == 48
        )
    asyncio.run(w.runtime.close())


@pytest.mark.skipif(os.environ.get("BOTMERGE_TEST_BROWSER") != "1", reason="requires local Chrome")
def test_two_browser_workspaces(database, monkeypatch):
    text = "The counter opens at nine every morning."

    def profile(self, stage, payload, schema):
        assert stage == "profile" and text in payload["passages"]
        return Profile(
            journeys=[Journey(task="Check opening times", passage=0, quote=text)], gaps=[]
        )

    async def cite(self, request, stream=False):
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part.from_function_call(name="cite", args={"passage": 0, "quote": text})
                ],
            )
        )

    monkeypatch.setattr(render.AdkGeneration, "generate", profile)
    monkeypatch.setattr(Gemini, "generate_content_async", cite)
    port = 18979
    with render.platform(f"http://127.0.0.1:{port}", database) as app, endpoint(app, port):
        subprocess.run(
            ["node", "web/accounts-qa.mjs"],
            input=json.dumps(
                {"port": port, "text": text, "owner": os.environ["BOTMERGE_OWNER_PASSWORD"]}
            ),
            env={
                k: v
                for k, v in os.environ.items()
                if k in {"HOME", "TMPDIR", "PATH", "BOTMERGE_CHROME_PATH"}
            },
            text=True,
            timeout=90,
            check=True,
        )
