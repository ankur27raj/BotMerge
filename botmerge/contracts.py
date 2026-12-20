"""Inert OpenAPI import and a bounded compiler for public, parameterized GETs."""

import hashlib
import json
import re
from collections import defaultdict, deque
from datetime import date
from urllib.parse import quote, urlencode, urlsplit

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from openapi_spec_validator import validate
from openapi_spec_validator.validation.exceptions import OpenAPIValidationError
from yaml.tokens import AliasToken, AnchorToken, TagToken

from .transport import Origin, check_path

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")
SEGMENT = re.compile(r"[A-Za-z0-9_,.~-]{1,128}")
PRIVATE = re.compile(
    r"password|secret|credential|api.?key|access.?token|authorization|internal|private|redirect|callback|webhook|^url$|^host$",
    re.IGNORECASE,
)
MAX_PROJECTION = 24
MAX_SCALAR_SELECTION = 16
MAX_SERIES_SELECTION = 8
VERBS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}


def parse_spec(text):
    if len(text.encode()) > 1024 * 1024:
        raise ValueError("Specification exceeds 1 MiB")
    try:
        try:
            spec = json.loads(text)
        except json.JSONDecodeError:
            if any(isinstance(t, (AliasToken, AnchorToken, TagToken)) for t in yaml.scan(text)):
                raise ValueError("YAML aliases, anchors and tags are unsupported")
            spec = yaml.safe_load(text)
    except (yaml.YAMLError, RecursionError):
        raise ValueError("Invalid or excessively nested specification") from None
    seen = 0

    def inspect(node, depth):
        nonlocal seen
        seen += 1
        if seen > 90000 or depth > 48:
            raise ValueError("Specification exceeds inspection limits")
        if isinstance(node, dict):
            if any(
                key in node
                for key in ("$dynamicRef", "$id", "$schema", "operationRef", "externalValue")
            ):
                raise ValueError("Only local inline references are supported")
            if "$ref" in node and not str(node["$ref"]).startswith("#/components/"):
                raise ValueError("Only local inline references are supported")
            for k, v in node.items():
                if not isinstance(k, str):
                    raise ValueError("Expected a string key")  # noqa: TRY004 -- owner input validation
                inspect(v, depth + 1)
        elif isinstance(node, list):
            for v in node:
                inspect(v, depth + 1)

    inspect(spec, 0)
    if (
        not isinstance(spec, dict)
        or not re.fullmatch(r"3\.[01]\.\d+", str(spec.get("openapi")))
        or not isinstance(spec.get("paths"), dict)
        or len(spec["paths"]) > 256
    ):
        raise ValueError("Expected bounded OpenAPI 3.0 or 3.1")
    try:
        validate(spec)
    except (
        OpenAPIValidationError,
        SchemaError,
        ValueError,
        LookupError,
        TypeError,
        RecursionError,
    ):
        raise ValueError("Specification failed OpenAPI validation") from None
    return spec


def deref(spec, obj):
    seen: set[str] = set()
    while isinstance(obj, dict) and "$ref" in obj:
        ref = obj["$ref"]
        if ref in seen or len(seen) > 12 or not ref.startswith("#/components/"):
            raise ValueError("Unsupported reference")
        seen.add(ref)
        obj = spec
        for part in ref[2:].split("/"):
            obj = obj[part.replace("~1", "/").replace("~0", "~")]
    if not isinstance(obj, dict):
        raise ValueError("Expected schema object")  # noqa: TRY004 -- rejected operation
    return obj


def inventory(spec, path, method, manifest):
    item = deref(spec, spec["paths"][path])
    op = item[method.lower()]
    params = {}
    for raw in [*item.get("parameters", []), *op.get("parameters", [])]:
        p = deref(spec, raw)
        params[p["name"], p["in"]] = {
            "name": p["name"],
            "location": p["in"],
            "required": bool(p.get("required")),
        }
    if manifest and "parameters" in manifest:
        params = {key: p for key, p in params.items() if key[0] in manifest["parameters"]}
    security = op.get("security", spec.get("security", []))
    return {
        "inputs": list(params.values()),
        "auth": sorted({scheme for alternative in security for scheme in alternative}),
        "description": str(op.get("summary") or op.get("description") or "")[:500],
    }


def scalar(spec, raw, depth=0):
    if depth > 4:
        raise ValueError("Nested input union")
    raw = deref(spec, raw)
    if "oneOf" in raw or "anyOf" in raw:
        branches = [scalar(spec, b, depth + 1) for b in raw.get("oneOf", raw.get("anyOf", []))]
        if not branches or not all(b.get("type") == "string" and "enum" in b for b in branches):
            raise ValueError("Unsupported input alternatives")
        return {"type": "string", "enum": sorted({s for b in branches for s in b["enum"]})}
    typ = raw.get("type")
    if typ not in ("integer", "number", "boolean", "string"):
        raise ValueError("Unsupported input type")
    # User-supplied regular expressions are never executed by the gateway.
    allowed = {
        "type",
        "enum",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "description",
        "example",
        "examples",
        "title",
        "default",
        "format",
        "deprecated",
        "nullable",
    }
    if set(raw) - allowed:
        raise ValueError("Unsupported input constraint")
    shape = {
        k: v
        for k, v in raw.items()
        if k in {"type", "enum", "minimum", "maximum", "minLength", "maxLength"}
    }
    if typ == "string" and raw.get("format") == "date":
        shape["format"] = "date"
    return shape


def iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def canonical_fields(available, requested):
    """A root array has no named parent. Accept its exact row-relative paths."""
    if available and all(path.startswith("[].") for path in available):
        return [key if key.startswith("[].") else "[]." + key for key in requested]
    return requested


def response_fields(spec, schema):
    leaves = {}
    # Inspect shallow fields across sibling groups before spending the budget
    # on deeply nested series. Bound queued work even for repeated references.
    pending: deque[tuple[dict, str, int]] = deque([(schema, "", 0)])
    remaining = 4096
    while pending and remaining:
        raw, path, depth = pending.popleft()
        remaining -= 1
        node = deref(spec, raw)
        typ = node.get("type")
        if typ in ("number", "integer", "boolean", "string") and path:
            leaves[path] = {"type": typ}
        elif depth >= 8 or len(pending) >= remaining:
            continue
        elif typ == "array" and "items" in node:
            pending.append((node["items"], path + "[]", depth + 1))
        elif typ == "object" or "properties" in node:
            for k, v in node.get("properties", {}).items():
                if len(pending) >= remaining:
                    break
                if IDENT.fullmatch(k) and not PRIVATE.search(k):
                    pending.append((v, (path + "." if path else "") + k, depth + 1))

    return leaves


def _unit_sources(leaves):
    """Only pair numeric scalars with unambiguous, documented string companions."""
    sources = {}
    for field, schema in leaves.items():
        if schema["type"] not in ("number", "integer") or "[]" in field:
            continue
        group, _, member = field.rpartition(".")
        candidates = {field + "_unit", "units." + field}
        if group:
            candidates.add(group + "_units." + member)
        matches = [k for k in candidates if leaves.get(k, {}).get("type") == "string"]
        if len(matches) == 1:
            sources[field] = matches[0]
    return sources


def _field_selector(spec, parameter, schema):
    """Support finite, explicitly enumerated form query arrays. Never expose these as tool inputs."""
    if (
        parameter.get("style", "form") != "form"
        or parameter.get("allowReserved")
        or set(schema)
        - {
            "type",
            "items",
            "minItems",
            "maxItems",
            "uniqueItems",
            "description",
            "title",
            "example",
            "examples",
            "default",
        }
    ):
        return None
    items = deref(spec, schema.get("items", {}))
    if items.get("type") != "string" or not items.get("enum") or len(items["enum"]) > 1024:
        return None
    shape = scalar(spec, items)
    shape.pop("enum")
    validator = Draft202012Validator(shape)
    choices = [
        v
        for v in items["enum"]
        if isinstance(v, str)
        and IDENT.fullmatch(v)
        and not PRIVATE.search(v)
        and validator.is_valid(v)
    ]
    return {
        "values": choices,
        "explode": parameter.get("explode", True),
        "minimum": max(1, schema.get("minItems", 1)),
        "maximum": min(MAX_SCALAR_SELECTION, schema.get("maxItems", MAX_SCALAR_SELECTION)),
    }


def _bind_fields(leaves, arrays):
    """Resolve structural dependencies from documented group and member names."""
    # A same-named query array controls its response group. An enumerated flat
    # projection must name actual top-level fields and have a unique selector.
    if not arrays:
        return {}
    bound = {}
    groups = {field.split(".")[0].removesuffix("[]") for field in leaves if "." in field}
    flat = {field.removesuffix("[]") for field in leaves if "." not in field}
    flat_options: dict[str, list[str]] = defaultdict(list)
    controlled = groups & arrays.keys()
    for name, selector in arrays.items():
        if selector and name not in groups and set(selector["values"]) <= flat:
            for key in set(selector["values"]):
                flat_options[key].append(name)
    for field in list(leaves):
        root, dot, member = field.partition(".")
        root = root.removesuffix("[]")
        if dot and root in arrays:
            key = member.removesuffix("[]")
            matches = [root] if arrays[root] and key in arrays[root]["values"] else []
        elif dot and any(root.startswith(name + "_") for name in controlled):
            # Sibling metadata groups can depend on a selection but are not
            # themselves documented selectable groups.
            matches = []
        elif not dot:
            key = root
            matches = flat_options[root]
            if not matches:
                continue
        else:
            continue
        if len(matches) != 1:
            del leaves[field]
            continue
        name = matches[0]
        bound[field] = {"parameter": name, "value": key}
    return bound


def selector_query(manifest, fields):
    """Resolve only the selected projection, including after narrower approval."""
    if "selectors" not in manifest:
        return {}
    values: dict[str, set[str]] = defaultdict(set)
    for field in fields:
        link = manifest["field_selectors"].get(field)
        if link:
            name, value = link["parameter"], link["value"]
            selector = manifest["selectors"].get(name)
            if (
                not selector
                or name in manifest["parameters"]
                or not IDENT.fullmatch(name)
                or PRIVATE.search(name)
                or value not in selector["values"]
                or not IDENT.fullmatch(value)
                or PRIVATE.search(value)
            ):
                raise ValueError("Invalid response selector")
            values[name].add(value)
    result = {}
    for name, members in values.items():
        selector = manifest["selectors"][name]
        if not selector["minimum"] <= len(members) <= selector["maximum"]:
            raise ValueError("Response selection exceeds documented or local bounds")
        result[name] = sorted(members)
    return result


def reviewed_projection(manifest: dict, fields: list[str]) -> dict:
    """Rebuild an explicitly edited draft from the filtered contract only."""
    if (
        "operation_summary" not in manifest
        or not 1 <= len(fields) <= MAX_PROJECTION
        or len(set(fields)) != len(fields)
        or not set(fields) <= manifest["response_fields"].keys()
    ):
        raise ValueError("Invalid response field selection")
    if set(fields) == set(manifest["proposed_fields"]):
        return manifest
    result = {**manifest, "proposed_fields": sorted(fields)}
    if "selectors" in result:
        result["fixed_query"] = selector_query(result, fields)
    # A different group may invalidate both generated usage phrases.
    title = manifest["operation_summary"]
    result["usage"] = {"use_when": title, "avoid_when": "Requests outside the approved fields"}
    result["description"] = title + " Returns " + ", ".join(result["proposed_fields"]) + "."
    return result


def compile_read(
    spec, origin: Origin, path, item, op, source, *, delegated=None, service=None, public_reads=None
):
    hosts = op.get("servers", item.get("servers", spec.get("servers", [])))
    bases = set()
    for host in hosts:
        address = host.get("url", "")
        url = urlsplit(address)
        if (
            f"{url.scheme}://{url.netloc}" == origin.url
            and not url.query
            and not url.fragment
            and re.fullmatch(r"/[a-zA-Z0-9_./~-]*", url.path or "/")
            and "//" not in url.path
            and not any(c.isspace() for c in address)
        ):
            check_path(url.path or "/")
            bases.add(url.path.rstrip("/"))
    if hosts and len(bases) != 1:
        raise ValueError("No unique declared server matches the authorized origin")
    base = next(iter(bases), "")
    if base and (delegated or service or public_reads is not None):
        raise ValueError("A prefixed path requires an explicit operation policy")
    security = op.get("security", spec.get("security", []))

    def managed_header(requirement):
        for scheme in requirement:
            definition = deref(
                spec, spec.get("components", {}).get("securitySchemes", {}).get(scheme, {})
            )
            if (
                definition.get("type"),
                definition.get("in"),
                str(definition.get("name", "")).lower(),
            ) != ("apiKey", "header", "user-agent"):
                return False
        return True

    service_auth = None
    if service and path in service["operations"]:
        name = service["scheme"]
        definition = deref(
            spec, spec.get("components", {}).get("securitySchemes", {}).get(name, {})
        )
        flow = definition.get("flows", {}).get("clientCredentials", {})
        if (
            origin.url != service["origin"]
            or definition.get("type") != "oauth2"
            or flow.get("tokenUrl") != service["token_url"]
            or len(security) != 1
            or set(security[0]) != {name}
            or set(security[0][name]) != set(service["scopes"])
            or not set(service["scopes"]) <= set(flow.get("scopes", {}))
            or delegated
            and delegated["path"] == path
        ):
            raise ValueError("Service policy differs from documented OAuth flow")
        service_auth = service
    binding = None
    if delegated and delegated["origin"] == origin.url and delegated["path"] == path:
        scheme = delegated["scheme"]
        definition = deref(
            spec, spec.get("components", {}).get("securitySchemes", {}).get(scheme, {})
        )
        if (
            security == [{scheme: []}]
            and definition.get("type") == "http"
            and str(definition.get("scheme", "")).lower() == "bearer"
        ):
            binding = delegated
        else:
            raise ValueError("Delegated policy differs from declared security")
    if (
        security
        and service_auth is None
        and binding is None
        and not any(managed_header(entry) for entry in security)
    ) or op.get("requestBody"):
        raise ValueError("Requires a protected credential or body")
    if not re.fullmatch(r"/[A-Za-z0-9_/{},.~-]*", path) or "//" in path:
        raise ValueError("Invalid path")
    check_path(path)
    params = {}
    arrays: dict[str, dict | None] = {}
    for entry in [*item.get("parameters", []), *op.get("parameters", [])]:
        p = deref(spec, entry)
        name = p["name"]
        if (
            p.get("in") not in ("path", "query")
            or not IDENT.fullmatch(name)
            or PRIVATE.search(name)
        ):
            if p.get("required") or p.get("in") == "path":
                raise ValueError("Unsupported required parameter")
            continue
        try:
            raw = deref(spec, p["schema"])
            if p["in"] == "query" and raw.get("type") == "array" and not p.get("required"):
                arrays[name] = None
                arrays[name] = _field_selector(spec, p, raw)
                continue
            shape = scalar(spec, raw)
        except (ValueError, KeyError):
            if p.get("required"):
                raise
            continue
        params[name] = {"in": p["in"], "schema": shape, "required": p.get("required", False)}
        example = p.get("example", raw.get("example", raw.get("default")))
        if (
            not binding
            and not service_auth
            and isinstance(example, str)
            and re.fullmatch("[A-Za-z]{2,12}", example)
            and Draft202012Validator(shape).is_valid(example)
        ):
            params[name]["example"] = example
    if {k for k, p in params.items() if p["in"] == "path"} != set(re.findall(r"{([^}]+)}", path)):
        raise ValueError("Path declaration mismatch")
    content = deref(spec, op["responses"]["200"])["content"]
    mime = next(
        (
            k
            for k in content
            if k == "application/json" or re.fullmatch(r"application/[\w.-]+\+json", k)
        ),
        None,
    )
    if not mime:
        raise ValueError("Unsupported response media type")
    leaves = response_fields(spec, content[mime]["schema"])
    # Companion metadata needs its own review. Never extend a provisioned field policy.
    units = {} if service_auth or binding or public_reads is not None else _unit_sources(leaves)
    links = _bind_fields(leaves, arrays)
    units = {k: v for k, v in units.items() if k in leaves and v not in links}

    if service_auth:
        leaves = {k: v for k, v in leaves.items() if k in service_auth["operations"][path]}
    if binding:
        leaves = {k: v for k, v in leaves.items() if k in binding["fields"]}
    if public_reads is not None:
        permitted = public_reads.get(path, set())
        leaves = {k: v for k, v in leaves.items() if k in permitted}
    links = {k: v for k, v in links.items() if k in leaves}
    selectors = {link["parameter"]: arrays[link["parameter"]] for link in links.values()}
    for field, link in links.items():
        if "[]" in field:
            selector = selectors[link["parameter"]]
            if selector is not None:
                selector["maximum"] = min(selector["maximum"], MAX_SERIES_SELECTION)
    if not leaves:
        raise ValueError("No supported response fields")
    opid = op.get("operationId") or "read_" + hashlib.sha256(path.encode()).hexdigest()[:12]
    if not IDENT.fullmatch(opid) or source + "_" + opid in {
        "lookup_then_read",
        "plan_reads",
        "web_search",
        "web_search_then_read",
        "resolve_public_fact",
        "clarify_reference",
    }:
        raise ValueError("Unsupported operation ID")
    inputs = {
        "type": "object",
        "properties": {k: p["schema"] for k, p in params.items()},
        "required": [k for k, p in params.items() if p["required"]],
        "additionalProperties": False,
    }
    Draft202012Validator.check_schema(inputs)
    return {
        **({"service": service_auth} if service_auth else {}),
        **({"delegated": binding} if binding else {}),
        "source": source,
        "name": source + "_" + opid,
        "path": path,
        **({"base_path": base} if base else {}),
        "method": "GET",
        "description": str(op.get("summary") or op.get("description") or "")[:500],
        "input_schema": inputs,
        "parameters": params,
        "response_fields": leaves,
        **({"unit_sources": units} if units else {}),
        **({"selectors": selectors, "field_selectors": links} if links else {}),
        "media_type": mime,
        "origin": origin.url,
        "attribution": str(spec.get("info", {}).get("title", ""))[:160],
        "license": str(spec.get("info", {}).get("license", {}).get("name", ""))[:100],
    }


def build_target(config, args, *, allow_phrase=False):
    schema = config.get("input_schema", {"type": "object", "additionalProperties": False})
    if not Draft202012Validator(schema).is_valid(args):
        raise ValueError("Invalid arguments")
    path = config.get("base_path", "") + config["path"]
    query: dict = {}
    if config.get("selectors"):
        fixed = selector_query(config, config["fields"])
        if fixed != config.get("fixed_query") or fixed.keys() & args.keys():
            raise ValueError("Response selector differs from approval")
        for name, values in fixed.items():
            query[name] = values if config["selectors"][name]["explode"] else ",".join(values)
    for k, v in args.items():
        if config["parameters"][k]["schema"].get("format") == "date" and not iso_date(v):
            raise ValueError("Invalid calendar date")
        s = str(v).lower() if isinstance(v, bool) else str(v)
        phrase = (
            allow_phrase
            and config["parameters"][k]["in"] == "query"
            and len(s) <= 60
            and re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,5}", s)
        )
        if not (SEGMENT.fullmatch(s) or phrase) or s in (".", ".."):
            raise ValueError("Unsupported parameter value")
        if config["parameters"][k]["in"] == "path":
            path = path.replace("{" + k + "}", quote(s, safe=""))
        else:
            query[k] = s
    check_path(path)
    if "{" in path or "}" in path or urlsplit(path).netloc:
        raise ValueError("Incomplete path")
    return path + ("?" + urlencode(query, doseq=True) if query else "")


def project(config, payload, *, optional=()):
    if "response_fields" not in config:
        if not Draft202012Validator(config["schema"]).is_valid(payload):
            raise ValueError("Invalid response")
        return {k: payload[k] for k in config["fields"] if k in payload}

    def read(value, parts, schema, missing_ok):
        if not parts:
            if not Draft202012Validator(schema).is_valid(value):
                raise ValueError("Invalid response field")
            return value
        head, *tail = parts
        if head == "[]":
            if not isinstance(value, list) or len(value) > 256:
                raise ValueError("Array exceeds limit")
            return [read(v, tail, schema, missing_ok) for v in value]
        if missing_ok and not tail and isinstance(value, dict) and value.get(head) is None:
            return None
        if not isinstance(value, dict) or head not in value:
            raise ValueError("Missing approved field")
        return read(value[head], tail, schema, missing_ok)

    return {
        k: read(
            payload,
            k.replace("[]", ".[]").lstrip(".").split("."),
            config["response_fields"][k],
            k in optional,
        )
        for k in config["fields"]
    }
