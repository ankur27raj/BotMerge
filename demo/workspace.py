"""Launch the persistent, loopback-only BotMerge owner workspace and commerce fixtures."""

import argparse
import fcntl
import os
import secrets
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pgserver import initdb, pg_ctl  # type: ignore[attr-defined]  # generated binary wrappers
from pgserver.utils import PostmasterInfo
from psycopg.conninfo import make_conninfo

from botmerge.dashboard import make_dashboard
from botmerge.mcp_runtime import app_for
from botmerge.orchestration import AdkGeneration, configure_agent_logging
from botmerge.policy import Registry
from botmerge.transport import Origin
from botmerge.workspace import Site, Source, Workspace
from demo.run import endpoint
from fixtures.commerce.business import PUBLIC_READS, seed, serve

ROOT = Path(__file__).resolve().parents[1]


def private_value(path: Path) -> str:
    if not path.exists():
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


@contextmanager
def local_postgres(root: Path):
    """Keep the database persistent and the Unix socket private and short."""
    data = root / "pgdata"
    data.mkdir(mode=0o700, exist_ok=True)
    with (root / "workspace.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("This workspace is already running") from None
        if not (data / "PG_VERSION").exists():
            initdb(["--auth-local=trust", "--encoding=utf8", "-U", "postgres"], pgdata=data)
        existing = PostmasterInfo.read_from_pgdata(data)
        if existing and existing.is_running() and existing.status == "ready":
            # A surviving database can be adopted after the workspace process exits.
            if (
                existing.pgdata.resolve() != data.resolve()
                or not existing.socket_dir
                or existing.hostname
            ):
                raise RuntimeError("Expected the workspace's local PostgreSQL socket")
            yield existing.get_uri()
            return
        with tempfile.TemporaryDirectory(prefix="bm-pg-", dir="/tmp") as socket_dir:
            # pg_ctl forwards -o via a shell. Only the generated /tmp path enters -o.
            pg_ctl(
                ["-w", "-o", f"-h '' -k {socket_dir}", "-l", str(data / "log"), "start"],
                pgdata=data,
            )
            try:
                yield make_conninfo(host=socket_dir, dbname="postgres", user="postgres")
            finally:
                pg_ctl(["-w", "-m", "fast", "stop"], pgdata=data)


@contextmanager
def platform(
    root: Path,
    port: int,
    *,
    generator=AdkGeneration,
    start_worker=True,
    clinic=False,
    open_dashboard=False,
    first_run=False,
):
    configure_agent_logging()
    assets = ROOT / "web" / "dist"
    if not (assets / "index.html").is_file():
        raise RuntimeError("Build the dashboard first with npm --prefix web run build")
    base = f"http://127.0.0.1:{port}"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    proof = private_value(root / "site-challenge").encode()
    with ExitStack() as stack:
        registry = Registry(stack.enter_context(local_postgres(root)))
        registry.services.local_directory = root / "service-identities"
        if authority := os.getenv("BOTMERGE_VALIDATOR_PUBLIC_KEY"):
            registry.broker.validator = Ed25519PublicKey.from_public_bytes(bytes.fromhex(authority))
        sources = {}
        for offset, (key, initial) in enumerate((("catalog", 12), ("warehouse", 7)), 1):
            db = root / (key + ".db")
            if not db.exists():
                seed(db, initial)
            addr = stack.enter_context(serve(db, key, proof, port=port + offset, widget_base=base))
            sources[key] = Source(
                Origin(addr.replace("127.0.0.1", "localhost"), True),
                "/openapi.json",
                PUBLIC_READS[key],
            )
        site = Site(sources["catalog"].origin, sources)
        sites = {site.origin.url: site}
        if clinic:
            from fixtures.clinic.business import application

            clinic_proof = private_value(root / "clinic-challenge")
            clinic_app = application(root / "appointments.db", clinic_proof, base)
            stack.enter_context(endpoint(clinic_app, port + 3))
            clinic_origin = Origin(f"http://localhost:{port + 3}", True)
            sites[clinic_origin.url] = Site(clinic_origin, {})
        workspace = Workspace(registry, sites, generator)
        workspace.invite_key = private_value(root / "invite-signing-key").encode()
        workspace.initialize()
        workspace.key_directory = root / "provider-settings"
        owner_name = "Workspace owner"
        with workspace.connect() as conn:
            owner = conn.execute("SELECT 1 FROM bm_owner WHERE name=%s", (owner_name,)).fetchone()
        if not owner and (
            not first_run or open_dashboard or os.environ.get("BOTMERGE_OWNER_PASSWORD")
        ):
            password = os.environ.get("BOTMERGE_OWNER_PASSWORD") or private_value(
                root / "owner-password"
            )
            workspace.create_owner(owner_name, password)
        tokens: dict = {}
        origins: dict = {}
        mcp = stack.enter_context(endpoint(app_for(registry, tokens, origins)))
        app = make_dashboard(
            workspace,
            base,
            owner_name,
            mcp,
            tokens,
            origins,
            assets,
            start_worker=start_worker,
            open_dashboard=open_dashboard,
            allow_setup=first_run and not open_dashboard,
        )
        yield app, workspace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / ".botmerge")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument(
        "--clinic", action="store_true", help="Also start the administrative clinic fixture"
    )
    parser.add_argument(
        "--require-password", action="store_true", help="Require local owner sign-in"
    )
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535 - (3 if args.clinic else 2):
        parser.error("Choose an unprivileged port with the following fixture ports available")
    with platform(args.data.resolve(), args.port, clinic=args.clinic, first_run=True) as (app, _):
        print(f"Dashboard: http://127.0.0.1:{args.port}/", flush=True)
        if (args.data / "owner-password").exists():
            print(
                f"Local sign-in password file: {args.data.resolve() / 'owner-password'}", flush=True
            )
        uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
