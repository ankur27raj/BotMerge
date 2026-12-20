"""Postgres ordering primitive for approved dispatch and single-use release."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class Scope:
    tenant: UUID
    bot: UUID


@dataclass(frozen=True)
class ViewerAccess:
    scope: Scope
    viewer_digest: bytes
    revision: int


@dataclass(frozen=True)
class TurnAccess:
    viewer: ViewerAccess
    bindings: dict[UUID, str]
    expected: UUID | None = None
    fields: tuple[str, ...] = ()
    dependencies: tuple[UUID, ...] = ()
    optional: tuple[str, ...] = ()
    search: tuple[str, str] | None = None
    dynamic: bool = False


@dataclass(frozen=True)
class DelegatedRelease:
    grant: UUID
    binding: str


class Denied(Exception):
    pass


class Registry:
    def __init__(self, dsn: str):
        from .bridge import CredentialBroker
        from .service_oauth import ServiceOAuth

        self.broker = CredentialBroker()
        self.services = ServiceOAuth()
        self.dsn = dsn
        self._manifests = lru_cache(maxsize=128)(self._read_manifests)
        self._manifest_lock = Lock()

    def initialize(self) -> None:
        with psycopg.connect(self.dsn) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS bm_scope (
                       tenant uuid NOT NULL, bot uuid NOT NULL, PRIMARY KEY(tenant, bot))""")
            db.execute("""CREATE TABLE IF NOT EXISTS bm_grant (
                       tenant uuid NOT NULL, bot uuid NOT NULL, id uuid NOT NULL,
                       name text NOT NULL, config jsonb NOT NULL, active boolean NOT NULL,
                       PRIMARY KEY(tenant, bot, id),
                       FOREIGN KEY(tenant,bot) REFERENCES bm_scope(tenant,bot))""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS bm_active_tool
                       ON bm_grant(tenant,bot,name) WHERE active""")

    def create(self, scope: Scope) -> None:
        with psycopg.connect(self.dsn) as db:
            db.execute(
                "INSERT INTO bm_scope VALUES (%s,%s) ON CONFLICT DO NOTHING",
                (scope.tenant, scope.bot),
            )

    @contextmanager
    def guard(self, scope: Scope) -> Iterator[psycopg.Connection]:
        with psycopg.connect(self.dsn) as db:
            db.execute("SET LOCAL lock_timeout = '2s'")
            row = db.execute(
                "SELECT bot FROM bm_scope WHERE tenant=%s AND bot=%s FOR UPDATE",
                (scope.tenant, scope.bot),
            ).fetchone()
            if not row:
                raise Denied("Unknown scope")
            yield db

    def publish(self, scope: Scope, name: str, config: dict) -> UUID:
        with self.guard(scope) as db:
            return self.publish_in_transaction(db, scope, name, config)

    @staticmethod
    def publish_in_transaction(db, scope: Scope, name: str, config: dict) -> UUID:
        grant = uuid4()
        db.execute(
            "UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s AND name=%s",
            (scope.tenant, scope.bot, name),
        )
        db.execute(
            "INSERT INTO bm_grant VALUES (%s,%s,%s,%s,%s,true)",
            (scope.tenant, scope.bot, grant, name, Jsonb(config)),
        )
        return grant

    def revoke(self, scope: Scope, grant: UUID) -> None:
        with self.guard(scope) as db:
            db.execute(
                "UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s AND id=%s",
                (scope.tenant, scope.bot, grant),
            )

    def active(self, scope: Scope) -> dict:
        with psycopg.connect(self.dsn) as db:
            rows = db.execute(
                """SELECT name,id,config FROM bm_grant
                WHERE tenant=%s AND bot=%s AND active ORDER BY name""",
                (scope.tenant, scope.bot),
            )
            return {name: (grant, config) for name, grant, config in rows}

    def shared_tools(self, scope):
        with psycopg.connect(self.dsn) as db:
            ids = tuple(
                r[0]
                for r in db.execute(
                    """SELECT id FROM bm_grant WHERE tenant=%s AND bot=%s AND active ORDER BY name""",
                    (scope.tenant, scope.bot),
                )
            )
        with self._manifest_lock:
            return self._manifests(scope, ids)

    def _read_manifests(self, scope, ids):
        with psycopg.connect(self.dsn) as db:
            return {
                name: (grant, config)
                for name, grant, config in db.execute(
                    "SELECT name,id,config FROM bm_grant WHERE tenant=%s AND bot=%s AND id=ANY(%s) ORDER BY name",
                    (scope.tenant, scope.bot, list(ids)),
                )
            }

    def admit(
        self,
        scope: Scope,
        grant: UUID,
        handoff: Callable[[], None],
        *,
        viewer: ViewerAccess | None = None,
        dependencies: tuple[UUID, ...] = (),
        dynamic: bool = False,
    ) -> None:
        with self.guard(scope) as db:
            required = {grant, *dependencies}
            row = db.execute(
                """SELECT count(*) FROM bm_grant WHERE tenant=%s AND bot=%s
                AND id=ANY(%s) AND active""",
                (scope.tenant, scope.bot, list(required)),
            ).fetchone()
            allowed = row and row[0] == len(required)
            if viewer is not None and (
                viewer.scope != scope
                or not db.execute(
                    """SELECT 1 FROM bm_viewer v JOIN bm_workspace w USING(tenant,bot)
                    WHERE v.tenant=%s AND v.bot=%s AND v.digest=%s AND
                    v.expires_at>clock_timestamp() AND w.published_revision=%s FOR SHARE OF v""",
                    (scope.tenant, scope.bot, viewer.viewer_digest, viewer.revision),
                ).fetchone()
            ):
                raise Denied("Viewer authorization withdrawn")
            if dynamic:
                from .public_search import POLICY

                if (
                    viewer is None
                    or not dependencies
                    or not db.execute(
                        """SELECT 1 FROM bm_publication p WHERE p.tenant=%s AND p.bot=%s AND p.revision=%s
                    AND p.snapshot->>'dynamic_policy'=%s AND
                    (SELECT count(*) FROM bm_grant g WHERE g.tenant=p.tenant AND g.bot=p.bot AND
                      g.active AND g.id=ANY(%s) AND g.config->>'method'='GET'
                      AND NOT g.config ? 'service' AND NOT g.config ? 'delegated'
                      AND p.snapshot->'grants'->>g.name=g.id::text)=%s""",
                        (
                            scope.tenant,
                            scope.bot,
                            viewer.revision,
                            POLICY,
                            list(required),
                            len(required),
                        ),
                    ).fetchone()
                ):
                    raise Denied("Public transfer withdrawn")
            if not allowed:
                raise Denied("Authorization withdrawn")
            handoff()
