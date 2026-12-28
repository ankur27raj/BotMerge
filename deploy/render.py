"""One public HTTPS origin behind Render's proxy, with a loopback-only MCP server."""

import asyncio
import logging
import os
import re
import socket
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Thread
from time import monotonic, sleep

import certifi
import psycopg
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import Response
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from botmerge.dashboard import make_dashboard
from botmerge.mcp_runtime import app_for
from botmerge.orchestration import AdkGeneration, configure_agent_logging
from botmerge.policy import Registry
from botmerge.workspace import Workspace

ASSETS = Path(__file__).resolve().parents[1] / "web" / "dist"
OWNER = "Workspace owner"
log = logging.getLogger(__name__)


def required(name, minimum=1, maximum=8192):
    value = os.environ.get(name, "")
    if not minimum <= len(value) <= maximum or value != value.strip():
        raise SystemExit(f"Missing or invalid {name}")
    return value


def public_url():
    base = (os.getenv("BOTMERGE_PUBLIC_URL") or required("RENDER_EXTERNAL_URL")).removesuffix("/")
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if not re.fullmatch(rf"https://{label}(?:\.{label})+", base):
        raise SystemExit("Expected a canonical HTTPS origin for the dashboard")
    return base


def database_url():
    # Share verified TLS settings with ADK's SQLAlchemy connections. Session locks
    # require a direct connection, including during a long-running onboarding step.
    key = "DATABASE_URL_UNPOOLED" if "DATABASE_URL_UNPOOLED" in os.environ else "DATABASE_URL"
    url = required(key)
    try:
        db = conninfo_to_dict(url)
        if (
            url.startswith(("postgresql://", "postgres://"))
            and db.get("user")
            and db.get("password")
            and db.get("dbname")
            and db.get("host")
            and "-pooler." not in str(db["host"]).lower()
            and db.get("sslmode", "require") in {"require", "verify-full"}
            and set(db)
            <= {"host", "port", "user", "password", "dbname", "sslmode", "channel_binding"}
        ):
            return make_conninfo(url, sslmode="verify-full", connect_timeout=10)
    except psycopg.Error:
        pass
    raise SystemExit(f"{key} must be a direct TLS PostgreSQL URL with credentials")


@contextmanager
def private_gateway(app):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(
            uvicorn.Config(
                app, proxy_headers=False, access_log=False, log_level="warning", lifespan="on"
            )
        )
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started:
                if not thread.is_alive() or monotonic() >= deadline:
                    raise SystemExit("Private gateway startup failed")
                sleep(0.02)
            yield f"http://127.0.0.1:{listener.getsockname()[1]}/mcp", thread
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def supervise(app, workspace, gateway):
    """Use the persisted job queue as a DB heartbeat without a DB call per HTTP probe."""
    lifespan = app.router.lifespan_context
    ready = False

    async def worker(stop):
        nonlocal ready
        while not stop.is_set():
            try:
                more = await asyncio.to_thread(workspace.work_one)
                ready = True
                if more:
                    continue
            except psycopg.Error:
                ready = False
                log.warning("Database unavailable during job polling. Retrying.")
            try:
                await asyncio.wait_for(stop.wait(), timeout=3)
            except TimeoutError:
                pass

    @asynccontextmanager
    async def hosted_lifespan(application):
        nonlocal ready
        async with lifespan(application):
            stop = asyncio.Event()
            ready = True  # Boot completed schema initialization and owner lookup.
            task = asyncio.create_task(worker(stop))
            application.state.worker = task
            try:
                yield
            finally:
                ready = False
                stop.set()
                await task

    app.router.lifespan_context = hosted_lifespan

    @app.get("/healthz")
    async def health():
        ok = ready and gateway.is_alive() and not app.state.worker.done()
        return Response(status_code=200 if ok else 503)


@contextmanager
def platform(base, dsn):
    configure_agent_logging()
    if not all((ASSETS / file).is_file() for file in ("index.html", "embed.js")):
        raise SystemExit("Missing dashboard build in web/dist")
    required("BOTMERGE_GEMINI_API_KEY", 12, 512)
    password = required("BOTMERGE_OWNER_PASSWORD", 12, 256)
    signing_key = required("BOTMERGE_INVITE_KEY", 32)
    registry = Registry(dsn)
    if authority := os.getenv("BOTMERGE_VALIDATOR_PUBLIC_KEY"):
        registry.broker.validator = Ed25519PublicKey.from_public_bytes(bytes.fromhex(authority))
    workspace = Workspace(registry, {}, AdkGeneration)
    workspace.invite_key = signing_key.encode()
    if directory := os.getenv("BOTMERGE_PRIVATE_DIR"):
        root = Path(directory)
        if not root.is_absolute() or not root.is_dir() or root.is_symlink():
            raise SystemExit("BOTMERGE_PRIVATE_DIR must be an existing private mount")
        registry.services.local_directory = root / "service-identities"
        workspace.key_directory = root / "provider-settings"

    workspace.initialize()
    with workspace.connect() as db:
        owner = db.execute("SELECT tenant FROM bm_owner WHERE name=%s", (OWNER,)).fetchone()
    if not owner:
        workspace.create_owner(OWNER, password)
        with workspace.connect() as db:
            owner = db.execute("SELECT tenant FROM bm_owner WHERE name=%s", (OWNER,)).fetchone()
    workspace.primary_tenant = owner["tenant"]

    tokens: dict = {}
    origins: dict = {}
    with private_gateway(app_for(registry, tokens, origins)) as (url, gateway):
        app = make_dashboard(
            workspace,
            base,
            OWNER,
            url,
            tokens,
            origins,
            ASSETS,
            start_worker=False,
            open_dashboard=False,
            allow_setup=False,
            accounts=True,
            allow_signup=os.getenv("BOTMERGE_ALLOW_SIGNUP", "true").lower() == "true",
        )
        supervise(app, workspace, gateway)
        yield app


def main(*, loopback=False):
    os.umask(0o077)
    port = os.getenv("PORT", "8790" if loopback else "10000")
    if not port.isdecimal() or not 1024 <= int(port) <= 65535:
        raise SystemExit("Invalid PORT")
    try:
        base = f"http://127.0.0.1:{int(port)}" if loopback else public_url()
        dsn = database_url()
        # ADK forwards sslmode, but uses libpq defaults for the CA and channel binding.
        os.environ.setdefault("PGSSLROOTCERT", certifi.where())
        if binding := conninfo_to_dict(dsn).get("channel_binding"):
            os.environ["PGCHANNELBINDING"] = str(binding)
        with platform(base, dsn) as app:
            if loopback:
                print(f"Neon workspace: {base}/", flush=True)
            uvicorn.run(
                app,
                host="127.0.0.1" if loopback else "0.0.0.0",
                port=int(port),
                proxy_headers=False,
                access_log=False,
                log_level="warning",
                lifespan="on",
            )
    except Exception:  # noqa: BLE001 -- redact startup errors at the process boundary
        # Connection and SDK exceptions can include secrets.
        raise SystemExit("Hosted service failed. Check database, credentials and build.") from None


if __name__ == "__main__":
    main()
