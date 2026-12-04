"""Independent, local-only synthetic business with two authenticated customers and orders."""

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

PATH = "/orders/{reference}"
FIELD = "status"
CUSTOMERS = {"alpha": ("A17", "packed"), "bravo": ("B21", "received")}
ISSUER = "urn:botmerge:synthetic-order-issuer"


class Orders:
    def __init__(self, database):
        self.database = database
        self.signer = Ed25519PrivateKey.generate()
        self.origin = ""
        self.log: list[int] = []
        with sqlite3.connect(database) as db:
            db.execute(
                "CREATE TABLE orders (reference text primary key, subject text, status text)"
            )
            db.executemany(
                "insert into orders values (?,?,?)",
                [(ref, sub, status) for sub, (ref, status) in CUSTOMERS.items()],
            )

    def contract(self):
        return json.dumps(
            {
                "openapi": "3.1.0",
                "info": {"title": "Parcel desk", "version": "1"},
                "servers": [{"url": self.origin}],
                "components": {
                    "securitySchemes": {
                        "order_identity": {
                            "type": "http",
                            "scheme": "bearer",
                            "bearerFormat": "JWT",
                        }
                    }
                },
                "security": [{"order_identity": []}],
                "paths": {
                    PATH: {
                        "get": {
                            "operationId": "lookup",
                            "summary": "Read order status",
                            "description": "Read a signed-in customer's order status using their order reference.",
                            "parameters": [
                                {
                                    "name": "reference",
                                    "in": "path",
                                    "required": True,
                                    "schema": {
                                        "type": "string",
                                        "enum": [v[0] for v in CUSTOMERS.values()],
                                    },
                                }
                            ],
                            "responses": {
                                "200": {
                                    "description": "One order",
                                    "content": {
                                        "application/json": {
                                            "schema": {
                                                "type": "object",
                                                "properties": {
                                                    "status": {"type": "string"},
                                                    "internal_note": {"type": "string"},
                                                },
                                            }
                                        }
                                    },
                                }
                            },
                        }
                    }
                },
            }
        )

    def session(self, subject, nonce, **overrides):
        if subject not in CUSTOMERS:
            raise ValueError("Unknown synthetic customer")
        now = int(time.time())
        claims = {
            "sub": subject,
            "sid": secrets.token_hex(12),
            "iat": now,
            "exp": now + 100,
            "iss": ISSUER,
            "aud": self.origin,
            "scope": "order:read",
        }
        access = jwt.encode({**claims, **overrides}, self.signer, algorithm="EdDSA")
        host = jwt.encode(
            {
                **claims,
                "aud": "botmerge:host-binding",
                "resource": self.origin,
                "nonce": nonce,
                "ath": hashlib.sha256(access.encode()).hexdigest(),
            },
            self.signer,
            algorithm="EdDSA",
        )
        return {"access_token": access, "assertion": host}

    def read(self, authorization, reference):
        if not authorization.startswith("Bearer "):
            return 401, {}
        try:
            claims = jwt.decode(
                authorization[7:],
                self.signer.public_key(),
                algorithms=["EdDSA"],
                audience=self.origin,
                issuer=ISSUER,
            )
        except jwt.InvalidTokenError:
            return 401, {}
        if "order:read" not in claims["scope"].split():
            return 403, {}
        with sqlite3.connect(self.database) as db:
            row = db.execute(
                "select status from orders where reference=? and subject=?",
                (reference, claims["sub"]),
            ).fetchone()
        if not row:
            return 403, {}
        return 200, {"status": row[0], "internal_note": "synthetic-staff-only"}

    def validation(self, validator, tenant, website, name):
        # The fixture operator controls these two accounts and records. No external targets.
        observations = []
        for sub in CUSTOMERS:
            credential = self.session(sub, "operator-check")["access_token"]
            for owner, (reference, expected) in CUSTOMERS.items():
                status, payload = self.read("Bearer " + credential, reference)
                if status != (200 if owner == sub else 403) or payload.get(FIELD) != (
                    expected if owner == sub else None
                ):
                    raise RuntimeError("Controlled ownership validation failed")
                observations.append([sub, owner, status])
        evidence = hashlib.sha256(json.dumps(observations).encode()).hexdigest()
        now = int(time.time())
        policy = {
            "origin": self.origin,
            "website": website,
            "tenant": str(tenant),
            "source": name,
            "spec_sha256": hashlib.sha256(self.contract().encode()).hexdigest(),
            "path": PATH,
            "scheme": "order_identity",
            "fields": [FIELD],
            "required_scope": "order:read",
            "issuer": ISSUER,
            "public_key": self.signer.public_key().public_bytes_raw().hex(),
            "synthetic": True,
            "own_successes": sum(r[2] == 200 for r in observations),
            "cross_denials": sum(r[2] == 403 for r in observations),
            "evidence_id": evidence,
            "expires": now + 900,
        }
        return jwt.encode(
            {
                "iss": "botmerge:validator",
                "sub": evidence,
                "aud": "botmerge:source-validation",
                "iat": now,
                "exp": now + 900,
                "policy": policy,
            },
            validator,
            algorithm="EdDSA",
        )


@contextmanager
def serve_orders(database, challenge):
    fixture = Orders(database)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            mime = "text/plain"
            status = 200
            if self.path == "/.well-known/botmerge":
                body = challenge
            elif self.path == "/robots.txt":
                body = b"User-agent: *\nDisallow: /orders/"
            elif self.path == "/":
                mime = "text/html"
                body = b"<html><main><p>Signed-in customers can look up their order status using their order reference.</p></main></html>"
            elif self.path.startswith("/orders/"):
                status, data = fixture.read(
                    self.headers.get("authorization", ""), self.path.split("/")[-1]
                )
                fixture.log.append(status)
                body = json.dumps(data).encode()
                mime = "application/json"
            else:
                status, body = 404, b""
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        fixture.origin = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield fixture
        finally:
            server.shutdown()
            thread.join()
