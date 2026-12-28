"""Private Neon settings and direct Postgres routing. Never load actual secrets."""

import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from psycopg.conninfo import conninfo_to_dict

from deploy import neon, render


@pytest.fixture(autouse=True)
def isolated_settings():
    with patch.dict(os.environ, {}, clear=True):
        yield


def write_env(root: Path, filename=".env"):
    direct = f"postgresql://app:{uuid4().hex}@db.example/app"
    pooled = direct.replace("db.example", "db-pooler.example")
    env = root / filename
    env.write_text(
        f'DATABASE_URL="{pooled}"\nDATABASE_URL_UNPOOLED="{direct}?sslmode=require&channel_binding=require"\n'
        f'BOTMERGE_GEMINI_API_KEY="{uuid4().hex}"\nPORT=4567\n'
    )
    env.chmod(0o600)
    return env


@pytest.mark.parametrize("filename", [".env", ".env.local"])
def test_cli_values_and_restart(tmp_path, filename, capsys):
    env = write_env(tmp_path, filename)
    original = env.read_bytes()
    neon.configure(tmp_path)
    parsed = conninfo_to_dict(render.database_url())
    assert parsed["host"] == "db.example"
    assert parsed["sslmode"] == "verify-full"
    assert parsed["channel_binding"] == "require"
    assert "PORT" not in os.environ and "DATABASE_URL" not in os.environ
    assert os.environ["BOTMERGE_GEMINI_API_KEY"]
    snapshot = {k: v for k, v in os.environ.items() if k.startswith(("BOTMERGE_", "DATABASE_"))}
    for key in snapshot:
        del os.environ[key]
    neon.configure(tmp_path)
    assert all(os.environ[k] == v for k, v in snapshot.items())
    assert env.read_bytes() == original
    assert all(p.stat().st_mode & 0o077 == 0 for p in (tmp_path / ".botmerge/neon").iterdir())
    out = capsys.readouterr().out
    assert all(v not in out for v in snapshot.values())


def test_unsafe_or_missing_file_rejected(tmp_path):
    with pytest.raises(SystemExit, match="UNPOOLED"):
        neon.configure(tmp_path)
    path = write_env(tmp_path)
    path.chmod(0o644)
    with pytest.raises(SystemExit, match="owner-only"):
        neon.configure(tmp_path)


def test_process_values_and_pooler_rejection(tmp_path):
    write_env(tmp_path)
    os.environ["DATABASE_URL"] = "postgresql://app:example@db-pooler.example/app"
    os.environ["BOTMERGE_GEMINI_API_KEY"] = uuid4().hex
    key = os.environ["BOTMERGE_GEMINI_API_KEY"]
    neon.configure(tmp_path)
    with pytest.raises(SystemExit, match="direct TLS"):
        render.database_url()
    os.environ["DATABASE_URL_UNPOOLED"] = "postgresql://app:example@other.example/app"
    assert conninfo_to_dict(render.database_url())["host"] == "other.example"
    assert os.environ["BOTMERGE_GEMINI_API_KEY"] == key
