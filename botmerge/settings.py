"""Resolve only the dedicated provider credential, without exporting it to child processes."""

import os
import stat
from pathlib import Path

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
_KEY = "BOTMERGE_GEMINI_API_KEY"


def gemini_key() -> str | None:
    if value := os.environ.get(_KEY):
        return value
    try:
        fd = os.open(_ENV_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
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
