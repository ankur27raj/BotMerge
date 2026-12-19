"""A public GET can recover without repeating inference or extending a grant."""

from types import SimpleNamespace

import pytest

from botmerge import mcp_runtime
from botmerge.policy import Denied
from botmerge.transport import FetchDenied, Origin

ORIGIN = Origin("https://synthetic.invalid")


@pytest.mark.parametrize(
    "status,wait,retry",
    [
        (502, False, True),
        (503, False, True),
        (504, False, True),
        (503, True, False),
        (401, False, False),
        (403, False, False),
        (404, False, False),
        (429, False, False),
        (301, False, False),
        (200, False, False),
        (None, False, False),
    ],
)
def test_only_transient_http_errors_retry(monkeypatch, status, wait, retry):
    calls = []
    attempts = []

    def fetch(origin, target, media, *, admit, deadline):
        calls.append((origin, target, media, deadline))
        if len(calls) == 1:
            failed = FetchDenied("private details")
            failed.status = status
            failed.retry_after = wait
            raise failed
        return b"{}"

    monkeypatch.setattr(mcp_runtime, "fetch", fetch)
    if retry:
        assert mcp_runtime._public_read(ORIGIN, "/x", "application/json", None, attempts) == b"{}"
        assert len(calls) == 2 and calls[0] == calls[1]
        assert attempts == [f"http_{status}", "received"]
    else:
        with pytest.raises(FetchDenied):
            mcp_runtime._public_read(ORIGIN, "/x", "application/json", None, attempts)
        assert len(calls) == 1
    assert "private" not in str(attempts)


def test_retry_cannot_dispatch_after_revocation(monkeypatch):
    active = True
    sent = []

    def admit(send):
        if not active:
            raise Denied("revoked")
        send()

    def fetch(origin, target, media, *, admit, deadline):
        nonlocal active
        admit(lambda: sent.append(target))
        active = False
        raise ConnectionResetError()

    monkeypatch.setattr(mcp_runtime, "fetch", fetch)
    with pytest.raises(Denied):
        mcp_runtime._public_read(ORIGIN, "/read", "application/json", admit, [])
    assert sent == ["/read"]


def test_slow_failure_cannot_start_fresh_timeout_window(monkeypatch):
    ticks = iter([0, 4.5])
    monkeypatch.setattr(mcp_runtime, "time", SimpleNamespace(monotonic=lambda: next(ticks)))

    def fetch(*args, **kwargs):
        assert kwargs["deadline"] == 5
        raise TimeoutError()

    monkeypatch.setattr(mcp_runtime, "fetch", fetch)
    attempts = []
    with pytest.raises(TimeoutError):
        mcp_runtime._public_read(ORIGIN, "/read", "application/json", None, attempts)
    assert attempts == ["timeout"]
