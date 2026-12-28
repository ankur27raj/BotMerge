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
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import psycopg
from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .blueprint import compile_prompt
from .contracts import VERBS, inventory, parse_spec, reviewed_projection
from .discovery import Page, Proposal, approved_config, discover
from .inference import Generator, Profile, map_candidates, understand
from .intake import InputGap, analyze, contract_summary, validate_input
from .pathways import suggestions
from .policy import Denied, Registry, Scope
from .public_search import POLICY
from .settings import read_private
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
        self.key_directory: Path | None = None
        self.primary_tenant: UUID | None = None
        self.generator = generator
        self._published = lru_cache(maxsize=64)(self._read_publication)
        self._publication_lock = Lock()

    def connect(self):
        return psycopg.connect(self.registry.dsn, row_factory=dict_row)

    def initialize(self):
        self.registry.initialize()
        with self.connect() as db:
            db.execute(Path(__file__).with_name("workspace.sql").read_text())

    @staticmethod
    def password_hash(password: str):
        if len(password) < 12:
            raise ValueError("Use at least 12 characters")
        kdf = Argon2id(
            salt=secrets.token_bytes(16), length=32, iterations=3, lanes=1, memory_cost=65536
        )
        return kdf.derive_phc_encoded(password.encode())

    def create_owner(self, name: str, password: str):
        encoded = self.password_hash(password)
        with self.connect() as db:
            created = db.execute(
                "INSERT INTO bm_owner VALUES (%s,%s,%s) ON CONFLICT(name) DO NOTHING RETURNING tenant",
                (uuid4(), name, encoded),
            )
            if not created.fetchone():
                raise Conflict("Workspace already configured. Sign in to continue.")

    def change_password(self, tenant, current, replacement):
        encoded = self.password_hash(replacement)
        with self.connect() as db:
            row = db.execute(
                "SELECT password_hash FROM bm_owner WHERE tenant=%s FOR UPDATE", (tenant,)
            ).fetchone()
            try:
                Argon2id.verify_phc_encoded(current.encode(), row["password_hash"])
            except InvalidKey:
                raise Denied("Invalid password") from None
            db.execute("UPDATE bm_owner SET password_hash=%s WHERE tenant=%s", (encoded, tenant))
            db.execute("DELETE FROM bm_session WHERE tenant=%s", (tenant,))

    def login(self, name: str, password: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM bm_owner WHERE name=%s FOR SHARE", (name,)).fetchone()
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

    def register_site(self, tenant, website):
        website = website.strip().removesuffix("/")
        origin = self.public_origin(website)
        parsed = urlsplit(origin.url)
        if (
            parsed.path
            or parsed.port == 0
            or not re.fullmatch(r"[a-zA-Z0-9.:\[\]-]+", parsed.netloc)
        ):
            raise ValueError("Enter the website origin")
        with self.connect() as db:
            # Registration grants no proof of ownership. Retain earlier verification records.
            db.execute(
                """INSERT INTO bm_site(tenant,website,challenge,registered_at)
                VALUES (%s,%s,'',now()) ON CONFLICT(tenant,website)
                DO UPDATE SET registered_at=now() WHERE bm_site.registered_at IS NULL""",
                (tenant, website),
            )
        return {"website": website}

    def sites_for(self, tenant):
        sites = {url: Site(site.origin, dict(site.sources)) for url, site in self.sites.items()}
        with self.connect() as db:
            for row in db.execute(
                """SELECT website FROM bm_site WHERE tenant=%s
                AND (verified OR registered_at IS NOT NULL)""",
                (tenant,),
            ):
                url = row["website"]
                if url not in sites:
                    sites[url] = Site(self.public_origin(url), {})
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
            raise Conflict("Choose a registered site and a new source identifier")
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
            self._insert_source(db, tenant, website, name, origin, original, spec, actor, delegated)
        return {
            "source": name,
            "operations": sum(len(set(v) & VERBS) for v in spec["paths"].values()),
        }

    @staticmethod
    def _insert_source(db, tenant, website, name, origin, original, spec, actor, delegated=None):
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
            "SELECT bot FROM bm_workspace WHERE tenant=%s AND website=%s AND sources ? %s AND intake->>'source' IS DISTINCT FROM %s AND NOT managed ? %s AND intake->'lookup'->>'source' IS DISTINCT FROM %s ORDER BY bot",
            (tenant, website, name, name, name, name),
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
        *,
        endpoint: str = "",
        docs_url: str = "",
        lookup_endpoint: str = "",
        lookup_docs_url: str = "",
        spec: str = "",
        source_name: str = "api",
    ) -> Scope:
        site = self.sites_for(tenant).get(website)
        if (
            not name.strip()
            or (website and not site)
            or (
                sources
                and (
                    not site
                    or len(set(sources)) != len(sources)
                    or not set(sources) <= site.sources.keys()
                )
            )
        ):
            raise ValueError("Choose a registered site and registered sources")
        intake = validate_input(self.public_origin, endpoint, docs_url, spec, source_name)
        if intake and (source_name in sources or len(sources) >= 8):
            raise ValueError("Choose a separate source identifier")
        lookup = validate_input(self.public_origin, lookup_endpoint, lookup_docs_url, "", "lookup")
        if lookup:
            if not intake or source_name == "lookup" or "lookup" in sources or len(sources) > 6:
                raise ValueError("Add a separate primary API for the public lookup")
            intake["lookup"] = lookup
        if not (website or documents or intake):
            raise ValueError("Add a website, endpoint, documentation link or file")
        from .knowledge import validate_documents

        docs = validate_documents(documents or [])
        creation = {"website": website, "authorized_sources": sources}
        if intake:
            creation["intake_hash"] = self.digest(json.dumps(intake, sort_keys=True)).hex()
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
            # Keep explicit website + origin + original contract imports in the
            # versioned registry, under the same operator policy as /v1/sources.
            if site and spec and endpoint and not docs_url and urlsplit(endpoint).path in ("", "/"):
                if source_name in site.sources:
                    raise Conflict("Source identifier already registered")
                self._insert_source(
                    db,
                    tenant,
                    website,
                    source_name,
                    self.public_origin(endpoint.removesuffix("/")),
                    spec,
                    intake["spec"],
                    actor,
                )
                sources = [*sources, source_name]
                intake = {"lookup": lookup} if lookup else {}
            db.execute("INSERT INTO bm_scope VALUES (%s,%s)", (tenant, scope.bot))
            db.execute(
                """INSERT INTO bm_workspace(tenant,bot,name,website,sources,stage,request_id,description,documents,intake)
                VALUES (%s,%s,%s,%s,%s,'queued',%s,%s,%s,%s)""",
                (
                    tenant,
                    scope.bot,
                    name.strip(),
                    website,
                    Jsonb(sources),
                    request_id,
                    description,
                    Jsonb(docs),
                    Jsonb(intake),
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

    def reserve_generation(self, tenant=None):
        # Lock the shared daily row first. Refused tester reservations roll back
        # both counters, including when a provider retry races another worker.
        with self.connect() as db:
            reservation = db.execute("""INSERT INTO bm_model_budget VALUES
               ((now() AT TIME ZONE 'America/Los_Angeles')::date,1) ON CONFLICT(day)
               DO UPDATE SET attempts=bm_model_budget.attempts+1 WHERE bm_model_budget.attempts<60
               RETURNING day""").fetchone()
            if not reservation:
                raise Conflict("Daily demo inference allowance reached")
            if self.primary_tenant is None or tenant == self.primary_tenant:
                return
            if tenant is None:
                raise Denied("Workspace required")
            day = reservation["day"]
            if not db.execute(
                """INSERT INTO bm_tester_budget VALUES (%s,%s,1)
                ON CONFLICT(day,tenant) DO UPDATE SET attempts=bm_tester_budget.attempts+1
                WHERE bm_tester_budget.attempts<12 RETURNING attempts""",
                (day, tenant),
            ).fetchone():
                raise Conflict("Your workspace has used its 12 daily AI requests.")
            if (
                db.execute(
                    "SELECT SUM(attempts) AS total FROM bm_tester_budget WHERE day=%s", (day,)
                ).fetchone()["total"]
                > 48
            ):
                raise Conflict("The shared testing allowance has been used for today.")

    def _reserve_retry(self, tenant=None):
        try:
            self.reserve_generation(tenant)
        except Conflict:
            return False
        return True

    @contextmanager
    def inference(self, scope):
        tenant = scope.tenant if scope else None
        self.reserve_generation(tenant)
        from .orchestration import AdkGeneration

        if self.key_directory and self.runtime:
            generator: Generator = AdkGeneration(
                workspace_key=read_private(self.key_directory / str(scope.tenant))
            )
        else:
            generator = self.generator()
        if isinstance(generator, AdkGeneration):
            generator.reserve_retry = lambda: self._reserve_retry(tenant)
        try:
            yield generator
        finally:
            if hasattr(generator, "close"):
                generator.close()
            with self.connect() as db:
                for receipt in getattr(generator, "usage", []):
                    db.execute(
                        "INSERT INTO bm_inference(tenant,bot,receipt,created_at) VALUES (%s,%s,%s,clock_timestamp())",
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
                    if isinstance(exc, (Conflict, InputGap)):
                        message = str(exc)
                    with self.connect() as tx:
                        if (
                            row["stage"] in ("mapping", "understanding")
                            and self.runtime
                            and not isinstance(exc, Conflict)
                        ):
                            last = tx.execute(
                                "SELECT receipt FROM bm_inference WHERE tenant=%s AND bot=%s ORDER BY created_at DESC LIMIT 1",
                                (scope.tenant, scope.bot),
                            ).fetchone()
                            if last and last["receipt"].get("http_status") in (401, 403):
                                message = "Gemini denied access. Check the billing-disabled project key in Gemini settings, then retry."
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

    def _collect(self, scope, row, site):
        from .knowledge import combine, crawl, read_documents
        from .orchestration import read_sources

        jobs: dict[str, Callable] = {}
        if site:
            jobs["website"] = lambda: crawl(site.origin)
        if row["documents"]:
            jobs["documents"] = lambda: read_documents(row["documents"])
        if "lookup" in row["intake"]:
            jobs["lookup"] = lambda: analyze(row["intake"]["lookup"], self.public_origin)
        if "source" in row["intake"]:
            jobs["api"] = lambda: analyze(row["intake"], self.public_origin)
        elif row["sources"]:

            def registered_docs():
                summaries = []
                for name in row["sources"]:
                    source = self._source(scope, row, name)
                    if source.spec:
                        summaries.extend(
                            contract_summary(
                                source.spec, name, row["managed"].get(name, {}).get("path", "/")
                            )
                        )
                return {"summaries": summaries, "warning": "", "contract": None}

            jobs["api"] = registered_docs

        def save(name, data):
            with self.connect() as db:
                db.execute(
                    """UPDATE bm_workspace SET collected=collected || %s
                    WHERE tenant=%s AND bot=%s AND revision=%s""",
                    (Jsonb({name: data}), scope.tenant, scope.bot, row["revision"]),
                )

        read_sources({k: v for k, v in jobs.items() if k not in row["collected"]}, save)
        latest = self.get(scope)
        if latest["revision"] != row["revision"]:
            raise Conflict("Inputs changed during onboarding")
        collected = latest["collected"]
        api = collected.get("api", {})
        web, docs = collected.get("website", {}), collected.get("documents", [])
        extra = api.get("rows", [])
        if not (web.get("rows") or docs or extra):
            extra = api.get("summaries", [])
        if not (web.get("rows") or docs or extra):
            # An unavailable linked contract must be re-fetched on retry.
            if api:
                with self.connect() as db:
                    db.execute(
                        """UPDATE bm_workspace SET collected=collected - 'api'
                        WHERE tenant=%s AND bot=%s AND revision=%s""",
                        (scope.tenant, scope.bot, row["revision"]),
                    )
            raise InputGap(
                api.get("warning") or "Add readable business content or documented read summaries."
            )
        row["collected"] = {}
        for key in ("api", "lookup"):
            if key not in collected:
                continue
            item = collected[key]
            if item["contract"]:
                row["sources"].append(item["contract"]["name"])
            if key == "lookup":
                extra = [*extra, *item.get("summaries", [])]
            row["collected"][key] = {"warning": item["warning"], "contract": item["contract"]}
        return asdict(combine(row["website"], web, docs, extra))

    @staticmethod
    def _inline(row, name):
        for key in ("api", "lookup"):
            contract = row["collected"].get(key, {}).get("contract")
            if contract and contract["name"] == name:
                return contract
        return None

    def _source(self, scope, row, name):
        if name in row["managed"]:
            data = row["managed"][name]
            return Source(
                self.public_origin(data["origin"]),
                "",
                None,
                data["spec"],
                data.get("delegated"),
                data["version"],
            )
        contract = self._inline(row, name)
        if contract and name == contract["name"]:
            return Source(self.public_origin(contract["origin"]), "", None, contract["spec"])
        return self.sites_for(scope.tenant)[row["website"]].sources[name]

    def _step(self, scope, row):
        page, profile, mapped = row["page"], row["profile"], row["mapped"]
        if page is None:
            page = self._collect(scope, row, self.sites_for(scope.tenant).get(row["website"]))
        elif profile is None:
            with self.inference(scope) as generator:
                profile = understand(generator, Page(**page), row["description"]).model_dump()
            from .knowledge import conflicting_claims, index_passages, policy_links

            page["conflicts"] = conflicting_claims(
                page["passages"], page.get("citations") or [page["url"]] * len(page["passages"])
            )
            page["index"] = index_passages(
                page["passages"], profile["facts"], profile["terminology"]
            )
            page["policies"] = policy_links(profile["facts"])
        else:
            pending = [s for s in row["sources"] if s not in mapped]
            if not pending:
                pending = [
                    s for s in row["sources"] if any(p["status"] == "pending" for p in mapped[s])
                ]
            if pending:
                name = pending[0]
                source = self._source(scope, row, name)
                inline = self._inline(row, name) or row["managed"].get(name)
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
                    public_reads=source.public_reads,
                    service=row["identities"].get(name)
                    or (
                        self.registry.services.policy(scope.tenant, row["website"], name)
                        if source.spec and not inline
                        else None
                    ),
                )
                if inline:
                    allowed_path = inline["path"]
                    if allowed_path != "/":
                        options = [p for p in options if p.path == allowed_path]
                prior = mapped.get(name, [])
                slots = {
                    (p["path"], p["method"]): i
                    for i, p in enumerate(prior)
                    if p["status"] == "pending"
                }
                if prior:
                    options = [p for p in options if (p.path, p.method) in slots]
                    if len(options) != len(slots):
                        raise Conflict("Contract changed. Refresh the source before continuing.")
                with self.inference(scope) as generator:
                    options = map_candidates(
                        generator, Profile.model_validate(profile), options, spec
                    )
                mapped[name] = prior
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
                    if slots:
                        i = slots[proposal.path, proposal.method]
                    else:
                        mapped[name].append({})
                    mapped[name][i] = {
                        **asdict(proposal),
                        "id": f"{name}.{i}",
                        "decision": None,
                        "inventory": inventory(
                            spec, proposal.path, proposal.method, proposal.manifest
                        ),
                    }
        stage = (
            "understanding"
            if profile is None
            else "mapping"
            if set(row["sources"]) - mapped.keys()
            else "review"
        )
        with self.connect() as db:
            db.execute(
                """UPDATE bm_workspace SET page=%s,profile=%s,mapped=%s,stage=%s,sources=%s,collected=%s,revision=revision+1
                          WHERE tenant=%s AND bot=%s AND revision=%s""",
                (
                    Jsonb(page),
                    Jsonb(profile) if profile else None,
                    Jsonb(mapped),
                    stage,
                    Jsonb(row["sources"]),
                    Jsonb(row["collected"]),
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
        fields: list[str] | None = None,
        attest: bool = False,
        source: str = "",
        clarification: str = "",
        target: int | None = None,
        routes: list[str] | None = None,
        dynamic_reads: bool = False,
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
                if not (docs or row["website"] or row["intake"] or row["managed"]):
                    raise Conflict("Keep at least one source")
                if row["intake"]:
                    sources = [s for s in sources if not self._inline(row, s)]
                db.execute(
                    """UPDATE bm_workspace SET documents=%s,page=NULL,profile=NULL,collected='{}'
                    WHERE tenant=%s AND bot=%s""",
                    (Jsonb(docs), scope.tenant, scope.bot),
                )
                mapped, stage = {}, "queued"
                detail = {"document_hashes": [doc["digest"] for doc in docs]}
            elif action == "decision":
                if stage != "review":
                    raise Conflict("Review is unavailable at this stage")
                p = next((p for p in proposals if p["id"] == candidate), None)
                if (
                    not p
                    or p["status"] in {"excluded", "pending"}
                    or decision not in {"approved", "rejected"}
                ):
                    raise ValueError("Invalid review decision")
                if decision == "approved" and (not attest or p["status"] != "candidate"):
                    raise ValueError("Only an attested public read can be approved")
                if clarification and (p["status"] != "clarify" or len(clarification) > 500):
                    raise ValueError("Invalid clarification")
                if fields is not None:
                    if decision != "approved" or p["decision"] == "approved":
                        raise ValueError("Field changes require a new approval")
                    policy = self._source(scope, row, p["source"]).public_reads
                    if policy is not None and not set(fields) <= policy.get(p["path"], set()):
                        raise ValueError("Selection outside the registered policy")
                    p["manifest"] = reviewed_projection(p["manifest"], fields)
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
                if dynamic_reads:
                    detail["dynamic_policy"] = POLICY
                available = suggestions(mapped)
                if routes and (len(routes) > 8 or not set(routes) <= available.keys()):
                    raise Conflict("Review the current transfer options")
                approved_routes = {key: available[key] for key in routes or []}
                if approved_routes:
                    detail["routes"] = approved_routes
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
                    registered = self._source(scope, row, p["source"])
                    policy = registered.public_reads
                    if policy is not None and not set(fields) <= policy.get(p["path"], set()):
                        raise Conflict("Source policy changed; review required")
                    config = approved_config(proposal, fields, True)
                    if config.get("service"):
                        self.registry.services.current(config["service"])
                    if config.get("delegated") and config["delegated"]["expires"] <= time.time():
                        raise Conflict("Identity validation has expired")
                    config["origin"] = registered.origin.url
                    if config["name"] in grants:
                        raise Conflict(
                            "Two operations produce the same tool name. Use distinct source identifiers."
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
                                "prompt": compile_prompt(row["profile"]),
                                "mapped": mapped,
                                "grants": grants,
                                "routes": approved_routes,
                                **({"dynamic_policy": POLICY} if dynamic_reads else {}),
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
                # Rollback must not reinstate permission for a transfer that has since been disabled.
                if (
                    snapshot.get("dynamic_policy")
                    and not db.execute(
                        """SELECT 1 FROM bm_publication WHERE tenant=%s AND bot=%s AND revision=%s
                       AND snapshot->>'dynamic_policy'=%s""",
                        (scope.tenant, scope.bot, published, POLICY),
                    ).fetchone()
                ):
                    snapshot.pop("dynamic_policy")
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
                    or len(sources) >= 8
                    or source in sources
                    or not row["website"]
                    or source == row["intake"].get("source")
                    or source == row["intake"].get("lookup", {}).get("source")
                    or source not in self.sites_for(scope.tenant)[row["website"]].sources
                ):
                    raise Conflict("Source cannot be added")
                sources.append(source)
                stage = "mapping"
                detail = {"authorized_source": source}
            elif action == "continue":
                if stage not in {"review", "published"} or not any(
                    p["status"] == "pending" for p in proposals
                ):
                    raise Conflict("No remaining review batch")
                stage = "mapping"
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

    def invite(self, scope, revision, website, *, installation=None):
        expires = int(time.time()) + 600
        token = f"{expires}.{secrets.token_urlsafe(24)}"
        if installation:
            token = "site." + token
        payload = f"embed|{scope.tenant}|{scope.bot}|{revision}|{website}|{token}"
        if installation:
            payload += "|" + installation
        signature = hmac.digest(self.invite_key, payload.encode(), "sha256").hex()
        return f"{token}.{signature}"

    def admit_viewer(
        self, bot: UUID, invite: str | None, owner_token: str, *, preview_tenant: UUID | None = None
    ):
        with self.connect() as db:
            row = db.execute(
                "SELECT tenant,website,published_revision,installation FROM bm_workspace WHERE bot=%s AND published_revision IS NOT NULL FOR SHARE",
                (bot,),
            ).fetchone()
            if not row:
                raise Missing()
            scope = Scope(row["tenant"], bot)
            installation = None
            preview_session = None
            website = row["website"]
            if invite:
                external = invite.startswith("site.")
                if external:
                    host = row["installation"]
                    if host.get("until", 0) <= time.time():
                        raise Denied("Site verification required")
                    installation = host["proof"]
                    website = host["origin"]
                parts = invite.removeprefix("site.").split(".")
                if (
                    len(parts) != 3
                    or not parts[0].isdigit()
                    or len(parts[0]) > 12
                    or int(parts[0]) < time.time()
                ):
                    raise Denied("Invitation expired")
                token, signature = invite.rsplit(".", 1)
                payload = (
                    f"embed|{scope.tenant}|{bot}|{row['published_revision']}|{website}|{token}"
                )
                if installation:
                    payload += "|" + installation
                expected = hmac.digest(self.invite_key, payload.encode(), "sha256").hex()
                if not signature.isascii() or not hmac.compare_digest(expected, signature):
                    raise Denied("Invalid invitation")
            else:
                if preview_tenant is None:
                    preview_session = self.digest(owner_token)
                    user = db.execute(
                        "SELECT tenant FROM bm_session WHERE digest=%s AND expires_at>clock_timestamp() FOR SHARE",
                        (preview_session,),
                    ).fetchone()
                    preview_tenant = user["tenant"] if user else None
                if preview_tenant != scope.tenant:
                    raise Denied("An invitation or owner preview is required")
                invite = secrets.token_urlsafe()
            session = secrets.token_urlsafe(32)
            db.execute("DELETE FROM bm_viewer WHERE expires_at<=now()")
            receipt = db.execute(
                """INSERT INTO bm_viewer(digest,invite_digest,tenant,bot,expires_at,installation,preview_session)
                VALUES (%s,%s,%s,%s,LEAST(now()+interval '20 minutes',
                        (SELECT expires_at FROM bm_session WHERE digest=%s)),%s,%s)
                ON CONFLICT DO NOTHING RETURNING tenant""",
                (
                    self.digest(session),
                    self.digest(invite),
                    scope.tenant,
                    bot,
                    preview_session,
                    installation,
                    preview_session,
                ),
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
        if "prompt" not in row["snapshot"]:
            row["snapshot"]["prompt"] = compile_prompt(row["snapshot"]["profile"])
        row["page"] = Page(**prepared)
        return row
