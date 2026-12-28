"""Start the same BotMerge backend locally against the linked Neon database."""

import os
import secrets
import stat
from pathlib import Path

from dotenv import dotenv_values

from deploy import render

ROOT = Path(__file__).resolve().parents[1]


def read_settings(root: Path):
    # Read just the server settings. Never execute shell syntax, interpolate other
    # variables, or let an env file choose the bind address or override the process.
    path = root / ".env"
    if not path.exists():
        path = root / ".env.local"
    if not path.exists():
        return {}
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
        info = os.fstat(f.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_size > 65536
        ):
            raise SystemExit(f"Expected an owner-only {path.name} file (chmod 600)")
        return dotenv_values(stream=f, interpolate=False)


def configure(root: Path):
    values = read_settings(root)
    if not any(key in os.environ for key in ("DATABASE_URL_UNPOOLED", "DATABASE_URL")):
        if not values.get("DATABASE_URL_UNPOOLED"):
            raise SystemExit("Missing DATABASE_URL_UNPOOLED. Run neon env pull first.")
        os.environ["DATABASE_URL_UNPOOLED"] = values["DATABASE_URL_UNPOOLED"]
    for key in ("BOTMERGE_GEMINI_API_KEY", "BOTMERGE_OWNER_PASSWORD", "BOTMERGE_INVITE_KEY"):
        if value := values.get(key):
            os.environ.setdefault(key, value)

    # Keep the local Neon bootstrap separate from the local demo and its fixtures.
    directory = root / ".botmerge" / "neon"
    for key, filename in (
        ("BOTMERGE_OWNER_PASSWORD", "owner-password"),
        ("BOTMERGE_INVITE_KEY", "invite-signing-key"),
    ):
        if key in os.environ:
            continue
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = directory / filename
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(secrets.token_urlsafe(32))
        except FileExistsError:
            pass
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise SystemExit("Unsafe local bootstrap file")
        os.environ[key] = path.read_text().strip()
        if key == "BOTMERGE_OWNER_PASSWORD":
            print("Initial sign-in file: .botmerge/neon/owner-password", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    configure(ROOT)
    render.main(loopback=True)
