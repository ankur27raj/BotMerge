"""Operator-mounted service identities. Token minting is private to the MCP executor."""

import base64
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path
from threading import Lock
from urllib.parse import quote_plus, urlencode, urlsplit

from .policy import Denied
from .transport import Origin, check_path, exchange_token


def reference(tenant, website, source):
    return hashlib.sha256(json.dumps([str(tenant), website, source]).encode()).hexdigest()


class ServiceOAuth:
    def __init__(self, directory=None, clock=time.monotonic):
        self.clock = clock
        self.local_directory: Path | None = None
        self.directory = directory or os.environ.get("BOTMERGE_SERVICE_SECRETS")
        self._locks = [Lock() for _ in range(16)]
        self._cache: dict = {}

    def store(self, policy, client_id, client_secret):
        if not self.local_directory:
            raise Denied("Local credential storage unavailable")
        directory = self.local_directory
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or directory.stat().st_mode & 0o077:
            raise Denied("Unsafe credential directory")
        ref = "local-" + secrets.token_hex(32)
        data = json.dumps(
            {**policy, "client_id": client_id, "client_secret": client_secret}
        ).encode()
        if len(data) > 32768:
            raise ValueError("Oversized service settings")
        with os.fdopen(
            os.open(directory / (ref + ".json"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as f:
            f.write(data)
        return {**policy, "reference": ref}

    def discard(self, ref):
        if self.local_directory and re.fullmatch(r"local-[0-9a-f]{64}", ref):
            (self.local_directory / (ref + ".json")).unlink(missing_ok=True)
            self._cache.pop(ref, None)

    def _load(self, ref):
        directory = self.local_directory if ref.startswith("local-") else self.directory
        if not directory or not re.fullmatch(r"(?:local-)?[0-9a-f]{64}", ref):
            raise FileNotFoundError
        raw = (Path(directory) / (ref + ".json")).read_bytes()
        if len(raw) > 32768:
            raise Denied("Invalid service configuration")
        data = json.loads(raw)
        policy = {k: data[k] for k in ("origin", "token_url", "scheme", "scopes", "operations")}
        endpoint = urlsplit(policy["token_url"])
        if endpoint.query or endpoint.fragment or not endpoint.path or not policy["scopes"]:
            raise Denied("Invalid service endpoint or scope")
        check_path(endpoint.path)
        return data, {**policy, "reference": ref}

    def policy(self, tenant, website, source):
        try:
            return self._load(reference(tenant, website, source))[1]
        except FileNotFoundError:
            return None

    def current(self, policy):
        try:
            data, approved = self._load(policy["reference"])
        except (OSError, ValueError, KeyError):
            raise Denied("Service credentials unavailable") from None
        if approved != policy:
            raise Denied("Service policy changed")
        return data

    def token(self, policy, resource, admit, *, rejected=None):
        ref = policy["reference"]
        with self._locks[int(ref[-2:], 16) % len(self._locks)]:
            data = self.current(policy)
            version = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).digest()
            cached = self._cache.get(ref)
            if (
                cached
                and cached[0] == version
                and cached[1] > self.clock()
                and cached[2] != rejected
            ):
                return cached[2]
            self._cache.pop(ref, None)
            url = urlsplit(policy["token_url"])
            issuer = f"{url.scheme}://{url.netloc}"
            origin = resource if issuer == resource.url else Origin(issuer)
            credentials = ":".join(
                quote_plus(data[k], safe="") for k in ("client_id", "client_secret")
            )
            authorization = "Basic " + base64.b64encode(credentials.encode()).decode()
            scopes = policy["scopes"]
            form = urlencode(
                {
                    "grant_type": "client_credentials",
                    "scope": " ".join(scopes),
                    "resource": resource.url,
                }
            ).encode()

            def guarded(send):
                def issue():
                    if self.current(policy) != data:
                        raise Denied("Service credentials rotated")
                    send()

                admit(issue)

            body = exchange_token(origin, url.path, form, authorization, guarded)
            result = json.loads(body)
            token = result.get("access_token")
            lifetime = result.get("expires_in")
            if (
                str(result.get("token_type", "")).lower() != "bearer"
                or not isinstance(token, str)
                or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,4096}", token)
                or type(lifetime) is not int
                or lifetime <= 0
                or set(result.get("scope", " ".join(scopes)).split()) != set(scopes)
            ):
                raise Denied("Invalid service token")
            self._cache[ref] = (
                version,
                self.clock() + min(lifetime, 3600) - min(30, lifetime / 2),
                token,
            )
            return token

    def credential(self, policy, token):
        data = self.current(policy)
        current = self._cache.get(policy["reference"])
        if (
            not current
            or current[0] != hashlib.sha256(json.dumps(data, sort_keys=True).encode()).digest()
            or current[2] != token
            or current[1] <= self.clock()
        ):
            raise Denied("Service token changed")
        return token
