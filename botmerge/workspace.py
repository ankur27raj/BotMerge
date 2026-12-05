"""Durable owner drafts, review decisions, and atomic publication of public tools."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

import psycopg
from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .contracts import VERBS, inventory, parse_spec
from .discovery import Page, Proposal, approved_config, discover
from .inference import Generator, Profile, map_candidates, understand
from .policy import Denied, Registry, Scope
from .transport import Origin, fetch


class Conflict(ValueError):
    pass


class RateLimited(Exception):
    pass


class Missing(LookupError):
    pass


@dataclass(frozen=True)
class Source:
    origin: Origin
    spec_path: str
    public_reads: dict[str, set[str]] | None
    spec: dict | None = None
    delegated: dict | None = None
    version: int = 0


@dataclass(frozen=True)
class Site:
    origin: Origin
    challenge: bytes
    sources: dict[str, Source]


class Workspace:
    def __init__(
        self, registry: Registry, sites: dict[str, Site], generator: Callable[[], Generator]
    ):
        from .orchestration import AdkGeneration
        from .runtime import Runtime

        self.runtime = Runtime(registry.dsn) if generator is AdkGeneration else None
        self.invite_key = secrets.token_bytes(32)
        self.registry = registry
        self.sites = sites
        self.generator = generator
        self._published = lru_cache(maxsize=64)(self._read_publication)
        self._publication_lock = Lock()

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

    def public_origin(self, address: str) -> Origin:
        # Only the operator-provisioned fixture addresses have a loopback exception.
        for existing in self.sites.values():
            for origin in [existing.origin, *(s.origin for s in existing.sources.values())]:
                if origin.url == address:
                    return origin
        return Origin(address)

    def provision_site(self, tenant, website):
        origin = self.public_origin(website)
        if origin.url.rstrip("/") != website:
            raise ValueError("Enter the exact origin without a trailing slash")
        with self.connect() as db:
            db.execute(
                """INSERT INTO bm_site(tenant,website,challenge) VALUES (%s,%s,%s)
                ON CONFLICT DO NOTHING""",
                (tenant, website, secrets.token_urlsafe(32)),
            )
            row = db.execute(
                "SELECT challenge FROM bm_site WHERE tenant=%s AND website=%s", (tenant, website)
            ).fetchone()
        return {"path": "/.well-known/botmerge", "challenge": row["challenge"]}

    def verify_site(self, tenant, website):
        with self.connect() as db:
            row = db.execute(
                "SELECT challenge FROM bm_site WHERE tenant=%s AND website=%s", (tenant, website)
            ).fetchone()
            if (
                not row
                or fetch(self.public_origin(website), "/.well-known/botmerge", "text/plain").strip()
                != row["challenge"].encode()
            ):
                raise ValueError("Website verification failed")
            db.execute(
                "UPDATE bm_site SET verified=true WHERE tenant=%s AND website=%s", (tenant, website)
            )
        return {"verified": True}

    def sites_for(self, tenant):
        sites = {
            url: Site(site.origin, site.challenge, dict(site.sources))
            for url, site in self.sites.items()
        }
        with self.connect() as db:
            for row in db.execute(
                "SELECT website,challenge FROM bm_site WHERE tenant=%s AND verified", (tenant,)
            ):
                url = row["website"]
                if url not in sites:
                    sites[url] = Site(self.public_origin(url), row["challenge"].encode(), {})
            for row in db.execute(
                "SELECT website,name,origin,spec,delegated,version FROM bm_source WHERE tenant=%s",
                (tenant,),
            ):
                site = sites.get(row["website"])
                if site:
                    site.sources[row["name"]] = Source(
                        self.public_origin(row["origin"]),
                        "",
                        None,
                        row["spec"],
                        row["delegated"],
                        row["version"],
                    )
        return sites

    def register_source(
        self, tenant, website, name, address, original, actor, validation=None, expected=None
    ):
        site = self.sites_for(tenant).get(website)
        if (
            not site
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name)
            or (expected is None and name in site.sources)
        ):
            raise Conflict("Choose a verified site and a new source identifier")
        origin = self.public_origin(address)
        spec = parse_spec(original)
        delegated = (
            self.registry.broker.policy(validation, tenant, website, name, origin.url, original)
            if validation
            else None
        )
        with self.connect() as db:
            if expected is not None:
                return self._replace_source(
                    db, tenant, website, name, origin, original, spec, delegated, actor, expected
                )
            row = db.execute(
                """INSERT INTO bm_source(tenant,website,name,origin,original,digest,spec,actor,delegated)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING name""",
                (
                    tenant,
                    website,
                    name,
                    origin.url,
                    original,
                    hashlib.sha256(original.encode()).hexdigest(),
                    Jsonb(spec),
                    actor,
                    Jsonb(delegated) if delegated else None,
                ),
            ).fetchone()
            if not row:
                raise Conflict("Source identifier already registered")
        return {
            "source": name,
            "operations": sum(len(set(v) & VERBS) for v in spec["paths"].values()),
        }

    def _replace_source(
        self, db, tenant, website, name, origin, original, spec, delegated, actor, expected
    ):
        db.execute("SELECT tenant FROM bm_owner WHERE tenant=%s FOR UPDATE", (tenant,))
        old = db.execute(
            "SELECT * FROM bm_source WHERE tenant=%s AND website=%s AND name=%s FOR UPDATE",
            (tenant, website, name),
        ).fetchone()
        if not old or old["version"] != expected:
            raise Conflict("Source version changed. Refresh and review.")
        digest = hashlib.sha256(original.encode()).hexdigest()
        if (digest, origin.url, delegated) == (old["digest"], old["origin"], old["delegated"]):
            return {"source": name, "version": expected, "changed_paths": []}
        prior = old["spec"]
        paths = set(prior["paths"]) | set(spec["paths"])
        shared_changed = (
            origin.url != old["origin"]
            or delegated != old["delegated"]
            or any(
                prior.get(k) != spec.get(k)
                for k in ("components", "security", "servers", "openapi")
            )
        )
        changed = sorted(
            p for p in paths if shared_changed or prior["paths"].get(p) != spec["paths"].get(p)
        )
        db.execute(
            """INSERT INTO bm_source_history SELECT tenant,website,name,version,origin,
            original,digest,actor,delegated,authorized_at FROM bm_source WHERE tenant=%s AND website=%s AND name=%s""",
            (tenant, website, name),
        )
        db.execute(
            """UPDATE bm_source SET original=%s,spec=%s,digest=%s,origin=%s,delegated=%s,
            actor=%s,authorized_at=now(),version=version+1 WHERE tenant=%s AND website=%s AND name=%s""",
            (
                original,
                Jsonb(spec),
                digest,
                origin.url,
                Jsonb(delegated) if delegated else None,
                actor,
                tenant,
                website,
                name,
            ),
        )
        for record in db.execute(
            "SELECT bot FROM bm_workspace WHERE tenant=%s AND website=%s AND sources ? %s ORDER BY bot",
            (tenant, website, name),
        ).fetchall():
            scope = Scope(tenant, record["bot"])
            db.execute(
                "SELECT 1 FROM bm_scope WHERE tenant=%s AND bot=%s FOR UPDATE", (tenant, scope.bot)
            )
            db.execute(
                """UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s AND active
                       AND config->>'source'=%s AND config->>'path'=ANY(%s)""",
                (tenant, scope.bot, name, changed),
            )
            row = db.execute(
                """UPDATE bm_workspace SET mapped=mapped - %s::text, revision=revision+1,stage='queued',error=NULL
                       WHERE tenant=%s AND bot=%s RETURNING revision""",
                (name, tenant, scope.bot),
            ).fetchone()
            self.event(
                db,
                scope,
                row["revision"],
                actor,
                "source_update",
                {"source": name, "version": expected + 1, "changed_paths": changed},
            )
        return {"source": name, "version": expected + 1, "changed_paths": changed}

    def versions(self, scope):
        with self.connect() as db:
            return [
                r["revision"]
                for r in db.execute(
                    "SELECT revision FROM bm_publication WHERE tenant=%s AND bot=%s ORDER BY revision DESC",
                    (scope.tenant, scope.bot),
                )
            ]

    def create(
        self,
        tenant: UUID,
        name: str,
        website: str,
        sources: list[str],
        actor: str,
        request_id: UUID | None = None,
        description: str = "",
        documents: list | None = None,
    ) -> Scope:
        site = self.sites_for(tenant).get(website)
        if (
            not name.strip()
            or not site
            or len(set(sources)) != len(sources)
            or not set(sources) <= site.sources.keys()
        ):
            raise ValueError("Choose a verified site and registered sources")
        from .knowledge import validate_documents

        docs = validate_documents(documents or [])
        creation = {"website": website, "authorized_sources": sources}
        if description or docs:
            creation.update(description=description, document_hashes=[d["digest"] for d in docs])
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
                        creation,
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
                """INSERT INTO bm_workspace(tenant,bot,name,website,sources,stage,request_id,description,documents)
                VALUES (%s,%s,%s,%s,%s,'queued',%s,%s,%s)""",
                (
                    tenant,
                    scope.bot,
                    name.strip(),
                    website,
                    Jsonb(sources),
                    request_id,
                    description,
                    Jsonb(docs),
                ),
            )
            self.event(db, scope, 1, actor, "create", creation)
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
        site = self.sites_for(scope.tenant)[row["website"]]
        page, profile, mapped = row["page"], row["profile"], row["mapped"]
        if page is None:
            from .knowledge import ingest

            page = asdict(ingest(site.origin, site.challenge, row["documents"]))
        elif profile is None:
            with self.inference(scope) as generator:
                profile = understand(generator, Page(**page), row["description"]).model_dump()
            from .knowledge import conflicting_claims, index_passages

            page["conflicts"] = conflicting_claims(
                page["passages"], page.get("citations") or [page["url"]] * len(page["passages"])
            )
            page["index"] = index_passages(page["passages"], profile.get("facts", []))
        else:
            pending = [s for s in row["sources"] if s not in mapped]
            if pending:
                name = pending[0]
                source = site.sources[name]
                spec = source.spec or json.loads(
                    fetch(source.origin, source.spec_path, "application/json")
                )
                options = discover(
                    Page(**page),
                    name,
                    spec,
                    semantic_review=True,
                    registered_origin=source.origin if source.spec else None,
                    delegated=source.delegated,
                    service=self.registry.services.policy(scope.tenant, row["website"], name)
                    if source.spec
                    else None,
                )
                with self.inference(scope) as generator:
                    options = map_candidates(
                        generator, Profile.model_validate(profile), options, spec
                    )
                mapped[name] = []
                for i, proposal in enumerate(options):
                    m = proposal.manifest
                    if (
                        m
                        and source.public_reads is not None
                        and (
                            not m.get("proposed_fields")
                            or not set(m["proposed_fields"])
                            <= source.public_reads.get(proposal.path, set())
                        )
                    ):
                        proposal = Proposal(
                            name,
                            proposal.path,
                            "excluded",
                            "Outside the registered public-read policy",
                        )
                    if proposal.manifest and source.version:
                        proposal.manifest["source_revision"] = source.version
                    mapped[name].append(
                        {
                            **asdict(proposal),
                            "id": f"{name}.{i}",
                            "decision": None,
                            "inventory": inventory(
                                spec, proposal.path, proposal.method, proposal.manifest
                            ),
                        }
                    )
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
        target: int | None = None,
        documents: list | None = None,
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
            if action == "knowledge":
                from .knowledge import validate_documents

                if stage not in {"review", "published", "failed"}:
                    raise Conflict("Wait for the current onboarding step to finish")
                docs = row["documents"] if documents is None else validate_documents(documents)
                db.execute(
                    """UPDATE bm_workspace SET documents=%s,page=NULL,profile=NULL
                    WHERE tenant=%s AND bot=%s""",
                    (Jsonb(docs), scope.tenant, scope.bot),
                )
                mapped, stage = {}, "queued"
                detail = {"document_hashes": [doc["digest"] for doc in docs]}
            elif action == "decision":
                if stage != "review":
                    raise Conflict("Review is unavailable at this stage")
                p = next((p for p in proposals if p["id"] == candidate), None)
                if not p or p["status"] == "excluded" or decision not in {"approved", "rejected"}:
                    raise ValueError("Invalid review decision")
                if decision == "approved" and (not attest or p["status"] != "candidate"):
                    raise ValueError("Only an attested public read can be approved")
                if clarification and (p["status"] != "clarify" or len(clarification) > 500):
                    raise ValueError("Invalid clarification")
                p.pop("authorized_grant", None)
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
            elif action == "withdraw":
                grant = db.execute(
                    "UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s AND id=%s AND active RETURNING name",
                    (scope.tenant, scope.bot, UUID(candidate)),
                ).fetchone()
                if not grant:
                    raise Conflict("Grant already withdrawn")
                for p in proposals:
                    if (p["manifest"] or {}).get("name") == grant[0]:
                        p["decision"] = "rejected"
                if stage == "published":
                    stage = "review"
                detail = {"revoked_grant": candidate}
            elif action == "publish":
                if stage != "review" or not row["profile"]:
                    raise Conflict("Complete discovery and review first")
                if any(p["status"] == "candidate" and not p["decision"] for p in proposals):
                    raise Conflict("Approve or reject every candidate before publishing")
                existing = {
                    r[0]: (r[1], r[2])
                    for r in db.execute(
                        "SELECT name,id,config FROM bm_grant WHERE tenant=%s AND bot=%s AND active",
                        (scope.tenant, scope.bot),
                    )
                }
                grants = {}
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
                    policy = (
                        self.sites_for(scope.tenant)[row["website"]]
                        .sources[p["source"]]
                        .public_reads
                    )
                    if policy is not None and not set(fields) <= policy.get(p["path"], set()):
                        raise Conflict("Source policy changed; review required")
                    config = approved_config(proposal, fields, True)
                    if config.get("service"):
                        self.registry.services.current(config["service"])
                    if config.get("delegated") and config["delegated"]["expires"] <= time.time():
                        raise Conflict("Identity validation has expired")
                    config["origin"] = (
                        self.sites_for(scope.tenant)[row["website"]].sources[p["source"]].origin.url
                    )
                    current = existing.get(config["name"])
                    if p.get("authorized_grant") and (
                        not current or str(current[0]) != p["authorized_grant"]
                    ):
                        raise Conflict("Grant withdrawn. Record a fresh owner decision.")
                    published_grant = (
                        current[0]
                        if current and current[1] == config
                        else self.registry.publish_in_transaction(db, scope, config["name"], config)
                    )
                    grants[config["name"]] = str(published_grant)
                    p["authorized_grant"] = str(published_grant)
                db.execute(
                    "UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s AND active AND NOT (name=ANY(%s))",
                    (scope.tenant, scope.bot, list(grants)),
                )
                published, stage = revision + 1, "published"
                db.execute(
                    "INSERT INTO bm_publication(tenant,bot,revision,snapshot) VALUES (%s,%s,%s,%s)",
                    (
                        scope.tenant,
                        scope.bot,
                        published,
                        Jsonb(
                            {
                                "page": row["page"],
                                "profile": row["profile"],
                                "mapped": mapped,
                                "grants": grants,
                            }
                        ),
                    ),
                )
            elif action == "rollback":
                if not published or target == published:
                    raise Conflict("Choose another publication while the bot is live")
                old = db.execute(
                    "SELECT snapshot FROM bm_publication WHERE tenant=%s AND bot=%s AND revision=%s",
                    (scope.tenant, scope.bot, target),
                ).fetchone()
                if not old:
                    raise Conflict("Unknown publication")
                snapshot = old[0]
                # Restore the intersection of immutable historical grant IDs and current authority.
                # A pre-migration snapshot cannot establish a historical grant identity.
                previous = snapshot.get("grants", {})
                grants = {}
                for grant, name in db.execute(
                    "SELECT id,name FROM bm_grant WHERE tenant=%s AND bot=%s AND active",
                    (scope.tenant, scope.bot),
                ).fetchall():
                    if previous.get(name) == str(grant):
                        grants[name] = str(grant)
                    else:
                        db.execute(
                            "UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s AND id=%s",
                            (scope.tenant, scope.bot, grant),
                        )
                for p in proposals:
                    if (
                        p["decision"] == "approved"
                        and (p["manifest"] or {}).get("name") not in grants
                    ):
                        p["decision"] = None
                for items in snapshot["mapped"].values():
                    for p in items:
                        if (
                            p["decision"] == "approved"
                            and (p["manifest"] or {}).get("name") not in grants
                        ):
                            p["decision"] = "rejected"
                snapshot["grants"] = grants
                published = revision + 1
                if stage == "published":
                    stage = "review"
                db.execute(
                    "INSERT INTO bm_publication(tenant,bot,revision,snapshot) VALUES(%s,%s,%s,%s)",
                    (scope.tenant, scope.bot, published, Jsonb(snapshot)),
                )
                detail = {"restored_from": target, "retained_tools": sorted(grants)}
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
                    or source not in self.sites_for(scope.tenant)[row["website"]].sources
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

    @contextmanager
    def chat_turn(self, scope, viewer):
        with self.connect() as db:
            db.autocommit = True
            locked = db.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS ok",
                ("chat:" + str(scope.bot) + viewer.hex(),),
            ).fetchone()["ok"]
            if not locked:
                raise Conflict("A message from this viewer is already running")
            with db.transaction():
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended('botmerge:chat-rate',0))")
                db.execute(
                    "DELETE FROM bm_chat_admission WHERE admitted_at<=clock_timestamp()-interval '60 seconds'"
                )
                counts = db.execute(
                    """SELECT count(*) AS total,
                    count(*) FILTER(WHERE tenant=%s) AS tenant_count,
                    count(*) FILTER(WHERE tenant=%s AND viewer=%s) AS viewer_count
                    FROM bm_chat_admission""",
                    (scope.tenant, scope.tenant, viewer),
                ).fetchone()
                if (
                    counts["total"] >= 10
                    or counts["tenant_count"] >= 8
                    or counts["viewer_count"] >= 6
                ):
                    raise RateLimited()
                db.execute(
                    "INSERT INTO bm_chat_admission(tenant,viewer) VALUES (%s,%s)",
                    (scope.tenant, viewer),
                )
            yield

    def publication(self, scope):
        with self.connect() as db:
            row = db.execute(
                "SELECT published_revision FROM bm_workspace WHERE tenant=%s AND bot=%s",
                (scope.tenant, scope.bot),
            ).fetchone()
        if not row or not row["published_revision"]:
            raise Missing("Chatbot has no active publication")
        with self._publication_lock:
            return self._published(scope, row["published_revision"])

    def _read_publication(self, scope, revision):
        with self.connect() as db:
            row = db.execute(
                """SELECT w.website,p.revision,p.snapshot FROM bm_publication p
            JOIN bm_workspace w USING(tenant,bot) WHERE p.tenant=%s AND p.bot=%s AND p.revision=%s""",
                (scope.tenant, scope.bot, revision),
            ).fetchone()
        if not row:
            raise Missing("Chatbot has no active publication")
        from .knowledge import conflicting_claims, index_passages

        stored = row["snapshot"]["page"]
        prepared = dict(stored)
        if stored.get("index") is None:
            prepared["index"] = index_passages(
                stored["passages"], row["snapshot"]["profile"].get("facts", [])
            )
        if "conflicts" not in stored:
            citations = stored.get("citations") or [stored["url"]] * len(stored["passages"])
            prepared["conflicts"] = conflicting_claims(stored["passages"], citations)
        row["page"] = Page(**prepared)
        return row
