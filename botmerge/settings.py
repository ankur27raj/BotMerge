"""Resolve only the dedicated provider credential, without exporting it to child processes."""

import os
import stat
import tempfile
from pathlib import Path

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
_KEY = "BOTMERGE_GEMINI_API_KEY"


def gemini_key() -> str | None:
    if value := os.environ.get(_KEY):
        return value
    return read_private(_ENV_FILE)


def read_private(path: Path) -> str | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        raise ValueError("Cannot open private BotMerge .env file") from None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("BotMerge .env must be an owner-only regular file (chmod 600)")
        data = handle.read(65537)
    if len(data) > 65536:
        raise ValueError("BotMerge .env exceeds the local configuration size limit")
    result = None
    for line in data.splitlines():
        name, separator, raw = line.partition(b"=")
        if not separator or name.strip() != _KEY.encode():
            continue
        raw = raw.strip()
        if len(raw) >= 2 and raw[:1] in (b"'", b'"') and raw[-1:] == raw[:1]:
            raw = raw[1:-1]
        if result is not None or not raw.isascii() or any(c <= 32 or c >= 127 for c in raw):
            raise ValueError("Invalid or duplicate Gemini setting in BotMerge .env")
        result = raw.decode("ascii")
    return result or None


def store_key(path: Path, value: str | None):
    """Local adapter, scoped to an owner. Never edit the inherited environment."""
    if value is None:
        path.unlink(missing_ok=True)
        return
    if (
        not value.isascii()
        or not 12 <= len(value) <= 512
        or any(c.isspace() or not c.isprintable() or c in "'\"" for c in value)
    ):
        raise ValueError("Invalid credential")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_mode & 0o077:
        raise ValueError("Unsafe credential directory")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write((_KEY + "=" + value + "\n").encode())
    os.replace(f.name, path)
