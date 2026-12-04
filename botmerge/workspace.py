"""Durable owner drafts, review decisions, and atomic publication of public tools."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .discovery import Page, Proposal, approved_config, discover, read_verified_fixture
from .inference import Generator, Profile, map_candidates, understand
from .policy import Denied, Registry, Scope
from .transport import Origin, fetch


class Conflict(ValueError):
    pass


class Missing(LookupError):
    pass


@dataclass(frozen=True)
class Source:
    origin: Origin
    spec_path: str
    public_reads: dict[str, set[str]]


@dataclass(frozen=True)
class Site:
    origin: Origin
    challenge: bytes
    sources: dict[str, Source]


class Workspace:
    def __init__(
        self, registry: Registry, sites: dict[str, Site], generator: Callable[[], Generator]
    ):
        self.invite_key = secrets.token_bytes(32)
        self.registry = registry
        self.sites = sites
        self.generator = generator

    def connect(self):
        return psycopg.connect(self.registry.dsn, row_factory=dict_row)

    def initialize(self):
        self.registry.initialize()
        with self.connect() as db:
            db.execute(Path(__file__).with_name("workspace.sql").read_text())

    def create_owner(self, name: str, password: str):
        if len(password) < 12:
            raise ValueError("Use at least 12 characters")
        kdf = Argon2id(
            salt=secrets.token_bytes(16), length=32, iterations=3, lanes=1, memory_cost=65536
        )
        encoded = kdf.derive_phc_encoded(password.encode())
        with self.connect() as db:
            db.execute(
                "INSERT INTO bm_owner VALUES (%s,%s,%s) ON CONFLICT(name) DO NOTHING",
                (uuid4(), name, encoded),
            )

    def login(self, name: str, password: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM bm_owner WHERE name=%s", (name,)).fetchone()
            if not row:
                return None
            try:
                Argon2id.verify_phc_encoded(password.encode(), row["password_hash"])
            except InvalidKey:
                return None
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM bm_session WHERE expires_at <= now()")
            db.execute(
                "INSERT INTO bm_session VALUES (%s,%s,now()+interval '8 hours')",
                (self.digest(token), row["tenant"]),
            )
            return token

    @staticmethod
    def digest(token: str) -> bytes:
        return hashlib.sha256(token.encode()).digest()

    def owner(self, token: str):
        with self.connect() as db:
            return db.execute(
                """SELECT name,tenant FROM bm_session JOIN bm_owner USING(tenant)
                WHERE digest=%s AND expires_at>now()""",
                (self.digest(token),),
            ).fetchone()

    def logout(self, token: str):
        with self.connect() as db:
            db.execute("DELETE FROM bm_session WHERE digest=%s", (self.digest(token),))

    @staticmethod
    def event(db, scope, revision, actor, action, detail):
        db.execute(
            """INSERT INTO bm_event(tenant,bot,revision,actor,action,detail)
                      VALUES (%s,%s,%s,%s,%s,%s)""",
            (scope.tenant, scope.bot, revision, actor, action, Jsonb(detail)),
        )

    def create(
        self,
        tenant: UUID,
        name: str,
        website: str,
        sources: list[str],
        actor: str,
        request_id: UUID | None = None,
    ) -> Scope:
        site = self.sites.get(website)
        if (
            not name.strip()
            or not site
            or len(set(sources)) != len(sources)
            or not set(sources) <= site.sources.keys()
        ):
            raise ValueError("Choose a verified site and registered sources")
        scope = Scope(tenant, uuid4())
        with self.connect() as db:
            db.execute("SELECT tenant FROM bm_owner WHERE tenant=%s FOR UPDATE", (tenant,))
            if request_id:
                existing = db.execute(
                    """SELECT w.bot,w.name,e.detail FROM bm_workspace w JOIN bm_event e
                    USING(tenant,bot) WHERE tenant=%s AND request_id=%s AND e.action='create'""",
                    (tenant, request_id),
                ).fetchone()
                if existing:
                    if (existing["name"], existing["detail"]) != (
                        name.strip(),
                        {"website": website, "authorized_sources": sources},
                    ):
                        raise Conflict("Creation request already used for different inputs")
                    return Scope(tenant, existing["bot"])
            if (
                db.execute(
                    "SELECT count(*) AS n FROM bm_workspace WHERE tenant=%s", (tenant,)
                ).fetchone()["n"]
                >= 20
            ):
                raise Conflict("Workspace limit reached")
            db.execute("INSERT INTO bm_scope VALUES (%s,%s)", (tenant, scope.bot))
            db.execute(
                """INSERT INTO bm_workspace(tenant,bot,name,website,sources,stage,request_id)
                VALUES (%s,%s,%s,%s,%s,'queued',%s)""",
                (tenant, scope.bot, name.strip(), website, Jsonb(sources), request_id),
            )
            self.event(
                db, scope, 1, actor, "create", {"website": website, "authorized_sources": sources}
            )
        return scope

    def get(self, scope: Scope):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM bm_workspace WHERE tenant=%s AND bot=%s", (scope.tenant, scope.bot)
            ).fetchone()
        if not row:
            raise Missing("Chatbot unavailable")
        return row

    def summaries(self, tenant):
        with self.connect() as db:
            return db.execute(
                """SELECT bot AS id,name,stage,revision,published_revision IS NOT NULL
              AS published FROM bm_workspace WHERE tenant=%s ORDER BY created_at DESC""",
                (tenant,),
            ).fetchall()

    def reserve_generation(self):
        # One ledger for the dedicated local instance. Reserve before the provider call.
        with self.connect() as db:
            if not db.execute("""INSERT INTO bm_model_budget VALUES
               ((now() AT TIME ZONE 'America/Los_Angeles')::date,1) ON CONFLICT(day)
               DO UPDATE SET attempts=bm_model_budget.attempts+1 WHERE bm_model_budget.attempts<60
               RETURNING attempts""").fetchone():
                raise Conflict("Daily demo inference allowance reached")

    @contextmanager
    def inference(self, scope):
        self.reserve_generation()
        generator = self.generator()
        try:
            yield generator
        finally:
            if hasattr(generator, "close"):
                generator.close()
            with self.connect() as db:
                for receipt in getattr(generator, "usage", []):
                    db.execute(
                        "INSERT INTO bm_inference(tenant,bot,receipt) VALUES (%s,%s,%s)",
                        (scope.tenant, scope.bot, Jsonb(receipt)),
                    )

    def work_one(self) -> bool:
        # Session-level advisory lock is released on crash. Inference runs outside a transaction.
        with self.connect() as db:
            db.autocommit = True
            rows = db.execute("""SELECT tenant,bot FROM bm_workspace WHERE stage IN
                ('queued','understanding','mapping') ORDER BY created_at""").fetchall()
            for job in rows:
                scope = Scope(job["tenant"], job["bot"])
                if not db.execute(
                    "SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS ok", (str(scope.bot),)
                ).fetchone()["ok"]:
                    continue
                row = self.get(scope)
                if row["stage"] not in {"queued", "understanding", "mapping"}:
                    continue
                try:
                    self._step(scope, row)
                except Exception as exc:  # noqa: BLE001 -- retain completed stages without private errors
                    message = "Onboarding interrupted. Check source availability or model quota, then retry."
                    if isinstance(exc, Conflict):
                        message = str(exc)
                    with self.connect() as tx:
                        failure = tx.execute(
                            """UPDATE bm_workspace SET stage='failed',error=%s,revision=revision+1
                            WHERE tenant=%s AND bot=%s AND revision=%s RETURNING revision""",
                            (message, scope.tenant, scope.bot, row["revision"]),
                        ).fetchone()
                        if failure:
                            self.event(
                                tx,
                                scope,
                                failure["revision"],
                                "worker",
                                "failed",
                                {"stage": row["stage"]},
                            )
                return True
        return False

    def _step(self, scope, row):
        site = self.sites[row["website"]]
        page, profile, mapped = row["page"], row["profile"], row["mapped"]
        if page is None:
            page = asdict(read_verified_fixture(site.origin, site.challenge))
        elif profile is None:
            with self.inference(scope) as generator:
                profile = understand(generator, Page(**page)).model_dump()
        else:
            pending = [s for s in row["sources"] if s not in mapped]
            if pending:
                name = pending[0]
                source = site.sources[name]
                spec = json.loads(fetch(source.origin, source.spec_path, "application/json"))
                options = discover(Page(**page), name, spec, semantic_review=True)
                with self.inference(scope) as generator:
                    options = map_candidates(
                        generator, Profile.model_validate(profile), options, spec
                    )
                mapped[name] = []
                for i, proposal in enumerate(options):
                    m = proposal.manifest
                    if m and (
                        not m.get("proposed_fields")
                        or not set(m["proposed_fields"])
                        <= source.public_reads.get(proposal.path, set())
                    ):
                        proposal = Proposal(
                            name,
                            proposal.path,
                            "excluded",
                            "Outside the registered public-read policy",
                        )
                    mapped[name].append({**asdict(proposal), "id": f"{name}.{i}", "decision": None})
        stage = (
            "understanding"
            if profile is None
            else "mapping"
            if set(row["sources"]) - mapped.keys()
            else "review"
        )
        with self.connect() as db:
            db.execute(
                """UPDATE bm_workspace SET page=%s,profile=%s,mapped=%s,stage=%s,revision=revision+1
                          WHERE tenant=%s AND bot=%s AND revision=%s""",
                (
                    Jsonb(page),
                    Jsonb(profile) if profile else None,
                    Jsonb(mapped),
                    stage,
                    scope.tenant,
                    scope.bot,
                    row["revision"],
                ),
            )

    def change(
        self,
        scope: Scope,
        revision: int,
        actor: str,
        action: str,
        *,
        candidate: str = "",
        decision: str = "",
        attest: bool = False,
        source: str = "",
        clarification: str = "",
    ):
        with self.registry.guard(scope) as db:
            with db.cursor(row_factory=dict_row) as cur:
                row = cur.execute(
                    "SELECT * FROM bm_workspace WHERE tenant=%s AND bot=%s FOR UPDATE",
                    (scope.tenant, scope.bot),
                ).fetchone()
            if not row:
                raise Missing("Chatbot unavailable")
            if revision != row["revision"]:
                raise Conflict("Review changed. Refresh before continuing.")
            stage, published, mapped, sources = (
                row["stage"],
                row["published_revision"],
                row["mapped"],
                row["sources"],
            )
            detail: dict = {}
            proposals = [p for items in mapped.values() for p in items]
            if action == "decision":
                if stage != "review":
                    raise Conflict("Review is unavailable at this stage")
                p = next((p for p in proposals if p["id"] == candidate), None)
                if not p or p["status"] == "excluded" or decision not in {"approved", "rejected"}:
                    raise ValueError("Invalid review decision")
                if decision == "approved" and (not attest or p["status"] != "candidate"):
                    raise ValueError("Only an attested public read can be approved")
                if clarification and (p["status"] != "clarify" or len(clarification) > 500):
                    raise ValueError("Invalid clarification")
                p["decision"] = decision
                if clarification.strip():
                    p["clarification"] = clarification.strip()
                detail = {
                    "id": candidate,
                    "decision": decision,
                    "attested": attest,
                    "manifest": p["manifest"],
                }
                if p.get("clarification"):
                    detail["clarification"] = p["clarification"]
            elif action == "revoke":
                p = next((p for p in proposals if p["id"] == candidate), None)
                if not published or not p or not p["manifest"]:
                    raise Conflict("Capability unavailable")
                grant = db.execute(
                    """UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s AND name=%s
                    AND active RETURNING id""",
                    (scope.tenant, scope.bot, p["manifest"]["name"]),
                ).fetchone()
                if not grant:
                    raise Conflict("Capability is already inactive")
                p["decision"] = "rejected"
                if stage == "published":
                    stage = "review"
                detail = {"id": candidate, "revoked_grant": str(grant[0])}
            elif action == "publish":
                if stage != "review" or not row["profile"]:
                    raise Conflict("Complete discovery and review first")
                if any(p["status"] == "candidate" and not p["decision"] for p in proposals):
                    raise Conflict("Approve or reject every candidate before publishing")
                db.execute(
                    "UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s",
                    (scope.tenant, scope.bot),
                )
                for p in proposals:
                    if p["decision"] != "approved":
                        continue
                    proposal = Proposal(
                        **{
                            k: p[k]
                            for k in ("source", "path", "status", "reason", "manifest", "method")
                        }
                    )
                    fields = p["manifest"]["proposed_fields"]
                    if not set(fields) <= self.sites[row["website"]].sources[
                        p["source"]
                    ].public_reads.get(p["path"], set()):
                        raise Conflict("Source policy changed; review required")
                    config = approved_config(proposal, fields, True)
                    self.registry.publish_in_transaction(db, scope, config["name"], config)
                published, stage = revision + 1, "published"
                db.execute(
                    "INSERT INTO bm_publication(tenant,bot,revision,snapshot) VALUES (%s,%s,%s,%s)",
                    (
                        scope.tenant,
                        scope.bot,
                        published,
                        Jsonb({"page": row["page"], "profile": row["profile"], "mapped": mapped}),
                    ),
                )
            elif action == "unpublish":
                if published is None:
                    raise Conflict("Publication unavailable")
                db.execute(
                    "UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s",
                    (scope.tenant, scope.bot),
                )
                db.execute(
                    "DELETE FROM bm_viewer WHERE tenant=%s AND bot=%s", (scope.tenant, scope.bot)
                )
                published = None
                for p in proposals:
                    if p["decision"] == "approved":
                        p["decision"] = None
                if stage == "published":
                    stage = "review"
            elif action == "sources":
                if (
                    stage not in {"review", "published"}
                    or not attest
                    or source in sources
                    or source not in self.sites[row["website"]].sources
                ):
                    raise Conflict("Source cannot be added")
                sources.append(source)
                stage = "mapping"
                detail = {"authorized_source": source}
            elif action == "retry":
                if stage != "failed":
                    raise Conflict("Job does not require a retry")
                stage = "queued"
            else:
                raise ValueError("Unknown action")
            db.execute(
                """UPDATE bm_workspace SET revision=revision+1,stage=%s,mapped=%s,sources=%s,
                       published_revision=%s,error=NULL WHERE tenant=%s AND bot=%s""",
                (stage, Jsonb(mapped), Jsonb(sources), published, scope.tenant, scope.bot),
            )
            self.event(db, scope, revision + 1, actor, action, detail)

    def invite(self, scope, revision, website):
        expires = int(time.time()) + 600
        token = f"{expires}.{secrets.token_urlsafe(24)}"
        payload = f"embed|{scope.tenant}|{scope.bot}|{revision}|{website}|{token}"
        signature = hmac.digest(self.invite_key, payload.encode(), "sha256").hex()
        return f"{token}.{signature}"

    def admit_viewer(self, bot: UUID, invite: str | None, owner_token: str):
        with self.connect() as db:
            row = db.execute(
                "SELECT tenant,website,published_revision FROM bm_workspace WHERE bot=%s AND published_revision IS NOT NULL FOR SHARE",
                (bot,),
            ).fetchone()
            if not row:
                raise Missing()
            scope = Scope(row["tenant"], bot)
            if invite:
                parts = invite.split(".")
                if (
                    len(parts) != 3
                    or not parts[0].isdigit()
                    or len(parts[0]) > 12
                    or int(parts[0]) < time.time()
                ):
                    raise Denied("Invitation expired")
                token, signature = invite.rsplit(".", 1)
                payload = f"embed|{scope.tenant}|{bot}|{row['published_revision']}|{row['website']}|{token}"
                expected = hmac.digest(self.invite_key, payload.encode(), "sha256").hex()
                if not signature.isascii() or not hmac.compare_digest(expected, signature):
                    raise Denied("Invalid invitation")
            else:
                user = self.owner(owner_token)
                if not user or user["tenant"] != scope.tenant:
                    raise Denied("An invitation or owner preview is required")
                invite = secrets.token_urlsafe()
            session = secrets.token_urlsafe(32)
            db.execute("DELETE FROM bm_viewer WHERE expires_at<=now()")
            receipt = db.execute(
                """INSERT INTO bm_viewer VALUES (%s,%s,%s,%s,now()+interval '20 minutes')
                ON CONFLICT DO NOTHING RETURNING tenant""",
                (self.digest(session), self.digest(invite), scope.tenant, bot),
            ).fetchone()
            if not receipt:
                raise Denied("Invitation already used")
        return session

    def viewer(self, bot: UUID, token: str):
        with self.connect() as db:
            row = db.execute(
                "SELECT tenant FROM bm_viewer WHERE digest=%s AND bot=%s AND expires_at>now()",
                (self.digest(token), bot),
            ).fetchone()
        if not row:
            raise Denied("Widget admission required")
        return Scope(row["tenant"], bot)

    def publication(self, scope):
        with self.connect() as db:
            row = db.execute(
                """SELECT w.website,p.revision,p.snapshot FROM bm_workspace w
                JOIN bm_publication p ON (p.tenant,p.bot,p.revision)=(w.tenant,w.bot,w.published_revision)
                WHERE w.tenant=%s AND w.bot=%s""",
                (scope.tenant, scope.bot),
            ).fetchone()
        if not row:
            raise Missing("Chatbot has no active publication")
        return row
