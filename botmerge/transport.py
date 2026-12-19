"""Bounded reads from an operator-approved origin, with DNS pinned to the connection."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit


class FetchDenied(ValueError):
    status: int | None = None
    retry_after: bool = False


class LiveReadError(Exception):
    """A redacted failure from the approved read, distinct from model failures."""


def check_path(path: str) -> None:
    parsed = urlsplit(path)
    if not path.startswith("/") or path.startswith("//") or parsed.scheme or parsed.netloc:
        raise FetchDenied("An origin-relative path is required")
    if parsed.fragment or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise FetchDenied("Invalid request target")
    decoded = unquote(parsed.path)
    if "\\" in decoded or "%" in decoded or any(p in {".", ".."} for p in decoded.split("/")):
        raise FetchDenied("Unsafe path segment")


@dataclass(frozen=True)
class Origin:
    url: str
    local_fixture: bool = False

    def __post_init__(self) -> None:
        u = urlsplit(self.url)
        if (
            not u.hostname
            or u.username is not None
            or u.password is not None
            or u.path not in ("", "/")
            or u.query
            or u.fragment
        ):
            raise FetchDenied("Register an exact origin")
        if self.local_fixture:
            if u.scheme != "http" or u.hostname not in {"127.0.0.1", "localhost"} or not u.port:
                raise FetchDenied("Development fixtures require an explicit loopback origin")
        elif u.scheme != "https":
            raise FetchDenied("HTTPS required")


def permitted_address(address: str, local_fixture: bool) -> bool:
    ip = ipaddress.ip_address(address)
    if local_fixture:
        return str(ip) == "127.0.0.1"
    if isinstance(ip, ipaddress.IPv6Address) and (ip.ipv4_mapped or ip.sixtofour or ip.teredo):
        return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def fetch(
    origin: Origin,
    path: str,
    media_type: str | tuple[str, ...],
    *,
    admit: Callable[[Callable[[], None]], None] | None = None,
    max_bytes: int = 131072,
    bearer: Callable[[], str] | None = None,
    deadline: float | None = None,
) -> bytes:
    """Resolve an optional scoped bearer only at the admitted GET handoff."""
    return _request(
        origin,
        path,
        media_type,
        admit,
        max_bytes,
        lambda: ("GET", None, {"Authorization": "Bearer " + bearer()} if bearer else {}),
        deadline=deadline,
    )


def exchange_token(origin, path, form, authorization, admit):
    """The sole outbound POST is the fixed OAuth protocol exchange inside the gateway."""
    return _request(
        origin,
        path,
        "application/json",
        admit,
        16384,
        lambda: (
            "POST",
            form,
            {"Authorization": authorization, "Content-Type": "application/x-www-form-urlencoded"},
        ),
    )


def _request(origin, path, media_type, admit, max_bytes, request, *, deadline=None):
    accepted = (media_type,) if isinstance(media_type, str) else media_type
    check_path(path)
    u = urlsplit(origin.url)
    host = u.hostname
    assert host is not None
    port = u.port or 443
    addresses = socket.getaddrinfo(
        "127.0.0.1" if origin.local_fixture else host, port, type=socket.SOCK_STREAM
    )
    if not addresses or any(
        not permitted_address(str(a[4][0]), origin.local_fixture) for a in addresses
    ):
        raise FetchDenied("Destination denied")
    family, kind, proto, _, sockaddr = addresses[0]
    if deadline is None:
        deadline = time.monotonic() + 5

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError("Upstream deadline exceeded")
        return min(2, seconds)

    with socket.socket(family, kind, proto) as raw:
        raw.settimeout(remaining())
        raw.connect(sockaddr)
        if str(raw.getpeername()[0]) != str(sockaddr[0]):
            raise FetchDenied("Unexpected peer")
        raw.settimeout(remaining())
        conn = http.client.HTTPConnection(host, port, timeout=2)
        try:
            conn.sock = (
                raw
                if origin.local_fixture
                else ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            )

            # HTTPConnection can detach its socket when the peer sends Connection: close.
            connection = conn.sock

            def send() -> None:
                connection.settimeout(remaining())
                method, body, headers = request()
                conn.request(
                    method,
                    path,
                    body=body,
                    headers={
                        **headers,
                        "Accept": ", ".join(accepted),
                        "Accept-Encoding": "identity",
                        "User-Agent": "BotMerge/0.1 (synthetic hackathon integration)",
                    },
                )

            if admit is None:
                send()
            else:
                admit(send)
            connection.settimeout(remaining())
            with conn.getresponse() as reply:
                if reply.status != 200 or reply.headers.get_content_type() not in accepted:
                    error = FetchDenied("Unexpected upstream status or content type")
                    error.status = reply.status
                    error.retry_after = reply.getheader("Retry-After") is not None
                    raise error
                if reply.getheader("Content-Encoding", "identity") != "identity":
                    raise FetchDenied("Encoded response denied")
                body = bytearray()
                while len(body) <= max_bytes:
                    if reply.isclosed():
                        return bytes(body)
                    connection.settimeout(remaining())
                    chunk = reply.read1(min(8192, max_bytes + 1 - len(body)))
                    if not chunk:
                        return bytes(body)
                    body.extend(chunk)
                raise FetchDenied("Response exceeds size limit")
        finally:
            conn.close()
