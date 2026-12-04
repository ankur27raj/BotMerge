"""Short-lived host binding for independently validated synthetic delegated reads."""

import hashlib
import secrets
import threading
import time
from typing import Literal
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field

from .policy import Denied, ViewerAccess


class DelegatedPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    origin: str
    website: str
    tenant: str
    source: str
    spec_sha256: str
    path: str
    scheme: str
    fields: list[str] = Field(min_length=1, max_length=24)
    required_scope: str = Field(pattern=r"^[a-zA-Z0-9_:.-]{1,80}$")
    issuer: str
    public_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    synthetic: Literal[True]
    own_successes: int = Field(ge=2)
    cross_denials: int = Field(ge=2)
    evidence_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    expires: int


def decode(token, public_key, audience, issuer):
    try:
        return jwt.decode(
            token,
            public_key,
            algorithms=["EdDSA"],
            issuer=issuer,
            audience=audience,
            options={"require": ["sub", "iss", "aud", "exp", "iat"], "strict_aud": True},
        )
    except (ValueError, jwt.PyJWTError):
        raise Denied("Invalid identity evidence") from None


class CredentialBroker:
    def __init__(self, validator: Ed25519PublicKey | None = None):
        self.validator = validator
        self._challenges: dict = {}
        self._bindings: dict = {}
        self._lock = threading.RLock()

    def policy(self, receipt, tenant, website, source, origin, original):
        if self.validator is None:
            raise Denied("A trusted validation authority is required")
        claims = decode(receipt, self.validator, "botmerge:source-validation", "botmerge:validator")
        policy = DelegatedPolicy.model_validate(claims.get("policy"))
        if (
            (policy.tenant, policy.website, policy.source, policy.origin, policy.spec_sha256)
            != (str(tenant), website, source, origin, hashlib.sha256(original.encode()).hexdigest())
            or policy.expires > claims["exp"]
            or policy.expires <= time.time()
            or claims["sub"] != policy.evidence_id
        ):
            raise Denied("Source evidence mismatch")
        return {**policy.model_dump(), "validator": self.validator.public_bytes_raw().hex()}

    def _prune(self):
        now = time.time()
        for store in (self._challenges, self._bindings):
            for k in [k for k, v in store.items() if v[0] <= now]:
                del store[k]

    def challenge(self, viewer: ViewerAccess, grant: UUID):
        with self._lock:
            self._prune()
            if len(self._challenges) >= 1024:
                raise Denied("Binding limit reached")
            value = secrets.token_urlsafe(32)
            self._challenges[viewer, grant] = (time.time() + 120, value)
            return value

    def pending(self, nonce):
        with self._lock:
            self._prune()
            for identity, (_, value) in self._challenges.items():
                if secrets.compare_digest(value, nonce):
                    return identity
        raise Denied("Unknown host challenge")

    def bind(self, viewer, grant, policy, assertion, access_token):
        with self._lock:
            self._prune()
            slot = self._challenges.get((viewer, grant))
            if (
                not slot
                or policy["expires"] <= time.time()
                or not self.validator
                or self.validator.public_bytes_raw().hex() != policy.get("validator")
            ):
                raise Denied("Challenge expired")
            key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(policy["public_key"]))
            host = decode(assertion, key, "botmerge:host-binding", policy["issuer"])
            user = decode(access_token, key, policy["origin"], policy["issuer"])
            if (
                host.get("nonce") != slot[1]
                or host.get("resource") != policy["origin"]
                or host["sub"] != user["sub"]
                or not user.get("sid")
                or host.get("sid") != user["sid"]
                or host.get("ath") != hashlib.sha256(access_token.encode()).hexdigest()
                or policy["required_scope"] not in str(user.get("scope", "")).split()
            ):
                raise Denied("Invalid host binding")
            if len(self._bindings) >= 1024 and (viewer, grant) not in self._bindings:
                raise Denied("Binding limit reached")
            expiry = min(host["exp"], user["exp"], policy["expires"], time.time() + 120)
            self._bindings[viewer, grant] = (expiry, access_token, secrets.token_hex(16))
            del self._challenges[viewer, grant]

    def binding(self, viewer, grant):
        with self._lock:
            self._prune()
            binding = self._bindings.get((viewer, grant))
            if not binding:
                raise Denied("Host authentication required")
            return binding[2]

    def credential(self, viewer, grant, expected):
        with self._lock:
            if self.binding(viewer, grant) != expected:
                raise Denied("Host binding changed")
            return self._bindings[viewer, grant][1]

    def snapshot(self, viewer):
        with self._lock:
            self._prune()
            return {
                grant: value[2]
                for (access, grant), value in self._bindings.items()
                if access == viewer
            }

    def expires_at(self, viewer, grant):
        with self._lock:
            self._prune()
            value = self._bindings.get((viewer, grant))
            return value[0] if value else None

    def available(self, viewer, grant):
        try:
            self.binding(viewer, grant)
        except Denied:
            return False
        return True

    def disconnect(self, viewer, grant):
        with self._lock:
            self._bindings.pop((viewer, grant), None)
            self._challenges.pop((viewer, grant), None)
