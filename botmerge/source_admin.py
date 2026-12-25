"""Bot-scoped contract changes and service connections. No network reads inside the guard."""

from hashlib import sha256
from json import dumps

from psycopg.types.json import Jsonb

from .contracts import deref, response_fields
from .intake import analyze, location, validate_input
from .workspace import Conflict


def choices(workspace, source, path):
    """Group documented service GETs by the exact scheme, token endpoint and scope set."""
    spec = source.spec
    groups: dict = {}
    if not spec or source.delegated or source.public_reads is not None:
        return []
    for key, raw in spec["paths"].items():
        if path != "/" and path != key:
            continue
        try:
            op = deref(spec, raw)["get"]
            security = op.get("security", spec.get("security", []))
            if len(security) != 1 or len(security[0]) != 1:
                continue
            name, scopes = next(iter(security[0].items()))
            scheme = deref(spec, spec["components"]["securitySchemes"][name])
            if scheme["type"] != "oauth2" or not scopes:
                continue
            flow = scheme["flows"]["clientCredentials"]
            url = flow["tokenUrl"]
            issuer, route = location(url, workspace.public_origin)
            if (
                route == "/"
                or issuer.local_fixture
                and issuer != source.origin
                or not set(scopes) <= flow["scopes"].keys()
            ):
                continue
            schema = deref(spec, op["responses"]["200"])["content"]["application/json"]["schema"]
            fields = sorted(response_fields(spec, schema))
            if not fields:
                continue
            fingerprint = sha256(
                dumps([source.origin.url, name, url, sorted(scopes)]).encode()
            ).hexdigest()
            policy = groups.setdefault(
                fingerprint,
                {
                    "origin": source.origin.url,
                    "scheme": name,
                    "token_url": url,
                    "scopes": sorted(scopes),
                    "operations": {},
                },
            )
            policy["operations"][key] = fields
        except (ValueError, KeyError, TypeError, StopIteration):
            continue
    return [{"id": k, **v} for k, v in groups.items() if len(dumps(v)) < 23000]


def describe(workspace, scope, row):
    result = []
    for name in row["sources"]:
        source = workspace._source(scope, row, name)
        inline = workspace._inline(row, name) or {}
        managed = row["managed"].get(name, {})
        original = (
            row["intake"]
            if name == row["intake"].get("source")
            else row["intake"].get("lookup", {})
        )
        if original.get("source") != name:
            original = {}
        protected = source.public_reads is not None or bool(source.delegated)
        if not (inline or managed or protected):
            protected = bool(workspace.registry.services.policy(scope.tenant, row["website"], name))
        flows = (
            []
            if protected
            else choices(workspace, source, managed.get("path", inline.get("path", "/")))
        )
        result.append(
            {
                "name": name,
                "origin": source.origin.url,
                "version": source.version or 1,
                "path": managed.get("path", inline.get("path", "/")),
                "editable": not protected,
                "endpoint": managed.get("endpoint")
                or original.get("endpoint")
                or source.origin.url,
                "docs_url": managed.get("docs_url", original.get("docs_url", "")),
                "service": name in row["identities"],
                "flows": [{**v, "operations": list(v["operations"])} for v in flows],
            }
        )
    # Keep the correction form available even when discovery failed before
    # collecting a contract, or the documentation supplied knowledge only.
    for original in (row["intake"], row["intake"].get("lookup", {})):
        name = original.get("source")
        if name and name not in row["sources"]:
            result.append(
                {
                    "name": name,
                    "origin": original["endpoint"] or original["docs_url"],
                    "version": 0,
                    "path": "/",
                    "editable": True,
                    "endpoint": original["endpoint"],
                    "docs_url": original["docs_url"],
                    "service": name in row["identities"],
                    "flows": [],
                }
            )
    return result


def ready(workspace, scope, body):
    row = workspace.get(scope)
    if row["revision"] != body.revision or row["stage"] not in ("review", "published", "failed"):
        raise Conflict("Wait for discovery or refresh the current draft.")
    return row


def commit(workspace, scope, actor, row, name, action, *, rebuild=False, remap=True):
    """Invalidate the affected grants and update the draft in a single transaction."""
    if rebuild:
        row["sources"] = [s for s in row["sources"] if not workspace._inline(row, s)]
        row.update(collected={}, page=None, profile=None, mapped={})
    else:
        row["mapped"].pop(name, None)
    stage = "queued" if rebuild or not row["profile"] else "mapping" if remap else "review"
    with workspace.registry.guard(scope) as db:
        if not db.execute(
            """UPDATE bm_workspace SET revision=revision+1,stage=%s,
            managed=%s,identities=%s, mapped=%s, sources=%s,intake=%s,collected=%s,
            page=%s,profile=%s,error=NULL WHERE tenant=%s AND bot=%s AND revision=%s RETURNING revision""",
            (
                stage,
                Jsonb(row["managed"]),
                Jsonb(row["identities"]),
                Jsonb(row["mapped"]),
                Jsonb(row["sources"]),
                Jsonb(row["intake"]),
                Jsonb(row["collected"]),
                Jsonb(row["page"]) if row["page"] else None,
                Jsonb(row["profile"]) if row["profile"] else None,
                scope.tenant,
                scope.bot,
                row["revision"],
            ),
        ).fetchone():
            raise Conflict("Source changed. Refresh the draft.")
        db.execute(
            """UPDATE bm_grant SET active=false WHERE tenant=%s AND bot=%s
                     AND active AND config->>'source'=%s""",
            (scope.tenant, scope.bot, name),
        )
        workspace.event(
            db,
            scope,
            row["revision"] + 1,
            actor,
            action,
            {"source": name, "version": row["managed"].get(name, {}).get("version")},
        )


def edit(workspace, scope, actor, body):
    row = ready(workspace, scope, body)
    name = body.source
    connections = describe(workspace, scope, row)
    current = next((s for s in connections if s["name"] == name), None)
    if (body.action == "add") == bool(current):
        raise Conflict("Choose a new source name or edit a connected source.")
    if not current and len(connections) >= 8:
        raise Conflict("Check the name or disconnect a source first. The limit is eight.")
    if current and body.action == "replace" and not current["editable"]:
        raise Conflict("Managed access cannot be replaced with a public contract.")
    rebuild = False
    if current:
        if name in row["sources"]:
            row["sources"].remove(name)
        row["managed"].pop(name, None)
        if name == row["intake"].get("source"):
            row["intake"] = {k: v for k, v in row["intake"].items() if k == "lookup"}
            row["collected"].pop("api", None)
            rebuild = True
        if name == row["intake"].get("lookup", {}).get("source"):
            row["intake"].pop("lookup")
            row["collected"].pop("lookup", None)
            rebuild = True
        if any(
            c == "API documentation · " + name
            for c in (row["page"] or {}).get("citations", []) or []
        ):
            rebuild = True
    if body.action == "remove":
        if not (
            set(row["sources"]) - {row["intake"].get("lookup", {}).get("source")}
            or row["website"]
            or row["documents"]
            or "source" in row["intake"]
        ):
            raise Conflict("Add another source or document before removing the last one.")
    else:
        inputs = validate_input(
            workspace.public_origin, body.endpoint, body.docs_url, body.spec, name
        )
        if not inputs:
            raise Conflict("Add an endpoint, OpenAPI URL or file.")
        item = analyze(inputs, workspace.public_origin)
        contract = item["contract"]
        if not contract or item["warning"]:
            raise Conflict(item["warning"] or "A readable OpenAPI contract is required.")
        for other in row["sources"]:
            candidate = workspace._source(scope, row, other)
            if (
                candidate.origin.url == contract["origin"]
                and candidate.spec == contract["spec"]
                and (row["managed"].get(other) or workspace._inline(row, other) or {}).get(
                    "path", "/"
                )
                == contract["path"]
            ):
                raise Conflict("This API contract is already connected.")
        if body.validation:
            if not body.spec or not row["website"]:
                raise Conflict("For delegated access, supply the original file and a website.")
            contract["delegated"] = workspace.registry.broker.policy(
                body.validation, scope.tenant, row["website"], name, contract["origin"], body.spec
            )
        row["managed"][name] = {
            **contract,
            "version": 1 if not current else current["version"] + 1,
            "docs_url": body.docs_url,
            "endpoint": body.endpoint,
        }
        row["sources"].append(name)
    old = row["identities"].pop(name, None)
    commit(
        workspace,
        scope,
        actor,
        row,
        name,
        "source_" + body.action,
        rebuild=rebuild or not row["page"],
        remap=body.action != "remove",
    )
    if old:
        workspace.registry.services.discard(old["reference"])


def authenticate(workspace, scope, actor, body):
    row = ready(workspace, scope, body)
    name = body.source
    info = next((s for s in describe(workspace, scope, row) if s["name"] == name), None)
    if not info or not info["editable"]:
        raise Conflict("No editable service connection.")
    services = workspace.registry.services
    old = row["identities"].pop(name, None)
    policy = None
    if body.disconnect:
        if not old:
            raise Conflict("Service already disconnected.")
    else:
        if name not in row["sources"]:
            raise Conflict("Supply a readable contract before connecting a service.")
        source = workspace._source(scope, row, name)
        flow = next(
            (f for f in choices(workspace, source, info["path"]) if f["id"] == body.flow), None
        )
        if not flow or not body.client_id.strip() or not body.client_secret.strip():
            raise Conflict("Choose a documented OAuth flow and supply both credentials.")
        flow.pop("id")
        policy = services.store(flow, body.client_id, body.client_secret)
        row["identities"][name] = policy
    try:
        commit(
            workspace,
            scope,
            actor,
            row,
            name,
            "service_connect" if policy else "service_disconnect",
        )
    except Exception:
        if policy:
            services.discard(policy["reference"])
        raise
    if old:
        services.discard(old["reference"])
