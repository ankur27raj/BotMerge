import os

import pytest

from botmerge import settings


def test_private_settings_precedence_rotation_and_working_directory(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setattr(settings, "_ENV_FILE", path)
    monkeypatch.delenv(settings._KEY, raising=False)
    monkeypatch.chdir(tmp_path.parent)
    assert settings.gemini_key() is None
    path.touch(mode=0o600)
    path.write_text('IGNORED=value\nBOTMERGE_GEMINI_API_KEY="synthetic-one"\n')
    assert settings.gemini_key() == "synthetic-one" and settings._KEY not in os.environ
    path.write_text("BOTMERGE_GEMINI_API_KEY=synthetic-two\n")
    assert settings.gemini_key() == "synthetic-two"
    monkeypatch.setenv(settings._KEY, "synthetic-env")
    assert settings.gemini_key() == "synthetic-env"


def test_private_settings_reject_unsafe_sources_without_disclosure(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setattr(settings, "_ENV_FILE", path)
    monkeypatch.delenv(settings._KEY, raising=False)
    source = tmp_path / "other"
    source.write_text("BOTMERGE_GEMINI_API_KEY=synthetic-private\n")
    path.symlink_to(source)
    with pytest.raises(ValueError, match="Cannot open"):
        settings.gemini_key()
    path.unlink()
    source.rename(path)
    path.chmod(0o644)
    with pytest.raises(ValueError, match="owner-only"):
        settings.gemini_key()
    path.chmod(0o600)
    path.write_text(path.read_text() * 2)
    with pytest.raises(ValueError) as error:
        settings.gemini_key()
    assert "synthetic-private" not in str(error.value)
