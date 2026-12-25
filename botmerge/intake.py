"""Owner source inputs. Read documentation only, never probe an operation."""

import re
from urllib.parse import urlsplit

from .contracts import deref, parse_spec
from .knowledge import chunks, clean_html, robots
from .transport import Origin, check_path, fetch

DOC_TYPES = (
    "application/json",
    "application/yaml",
    "application/x-yaml",
    "text/yaml",
    "text/plain",
    "text/html",
    "application/vnd.oai.openapi+json",
)
NEED_SPEC = "Add an OpenAPI 3.0 or 3.1 JSON or YAML file or documentation URL for this API."
NEED_ORIGIN = "Supply the exact API origin to enable review of live reads."


class InputGap(ValueError):
    """Only fixed, owner-visible diagnostics. Never include input or provider errors."""


def location(address, resolve):
    u = urlsplit(address)
    path = u.path or "/"
    if (
        not re.fullmatch(r"[a-zA-Z0-9.:\[\]-]+", u.netloc)
        or u.port == 0
        or u.query
        or u.fragment
        or not re.fullmatch(r"/[a-zA-Z0-9_./~-]*", path)
        or any(ord(c) <= 32 for c in address)
    ):
        raise ValueError("Use an HTTPS URL without credentials, queries or fragments")
    check_path(path)
    return resolve(f"{u.scheme}://{u.netloc}"), path


def validate_input(resolve, endpoint, docs_url, spec, source):
    if not (endpoint or docs_url or spec):
        return {}
    for url in (endpoint, docs_url):
        if url:
            location(url, resolve)
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", source):
        raise ValueError("Invalid source identifier")
    return {
        "endpoint": endpoint,
        "docs_url": docs_url,
        "source": source,
        "spec": parse_spec(spec) if spec else None,
    }


def read_link(origin, path):
    if not robots(origin).can_fetch("BotMerge", origin.url + path):
        raise InputGap("Documentation access is restricted. Upload an authorized copy.")
    raw = fetch(origin, path, DOC_TYPES, max_bytes=1048576)
    text = raw.decode("utf-8-sig").strip()
    if text.startswith("<"):
        _, body = clean_html(raw)
        return None, list(chunks(body.get_text("\n", strip=True)))[:120]
    if text.startswith(("{", "[")) or re.search(r"(?m)^openapi\s*:", text):
        return parse_spec(text), []
    if path.lower().endswith((".json", ".yaml", ".yml")):
        raise InputGap(NEED_SPEC)
    return None, list(chunks(text))[:120]


def analyze(inputs, resolve):
    endpoint, url = inputs["endpoint"], inputs["docs_url"]
    origin, path = location(endpoint, resolve) if endpoint else (None, "/")
    spec = inputs["spec"]
    result: dict = {"rows": [], "warning": "", "contract": None}
    if url or not spec:
        doc_origin, doc_path = location(url, resolve) if url else (origin, "/openapi.json")
        try:
            linked, lines = read_link(doc_origin, doc_path)
        except (ValueError, OSError):
            result["warning"] = "Could not read the documentation. " + NEED_SPEC
        else:
            if spec and linked and spec != linked:
                raise InputGap(
                    "The linked and uploaded specifications differ. Supply one current contract."
                )
            spec = spec or linked
            if url:
                result["rows"] = [(line, url) for line in lines]
    if not spec:
        result["warning"] = result["warning"] or NEED_SPEC
        return result
    if not origin:
        # A declaration is a proposal only. Require an explicit user URL for any fixture.
        servers = spec.get("servers", [])
        if len(servers) == 1:
            try:
                origin, _ = location(servers[0]["url"], Origin)
            except ValueError:
                origin = None
        if not origin:
            result["warning"] = NEED_ORIGIN
    if origin and path != "/":
        # An explicit URL includes the server base. Match it against the same
        # approved server the compiler will use, never a second destination.
        servers = spec.get("servers", [])
        if len(servers) == 1:
            server = urlsplit(servers[0].get("url", ""))
            base = server.path.rstrip("/")
            if base and f"{server.scheme}://{server.netloc}" == origin.url:
                if path == base:
                    path = "/"
                elif path.startswith(base + "/"):
                    path = path[len(base) :]
                else:
                    raise InputGap("The endpoint must include the declared API base path.")
    if path != "/" and path not in spec["paths"]:
        raise InputGap(
            "The API endpoint path is absent from the specification. Check the path or supply the API origin."
        )
    result["summaries"] = contract_summary(spec, inputs["source"], path)
    if origin:
        result["contract"] = {
            "name": inputs["source"],
            "origin": origin.url,
            "path": path,
            "spec": spec,
        }
    return result


def contract_summary(spec, name, path="/"):
    paths = [path] if path != "/" else list(spec["paths"])
    # A contract alone can establish tasks, never current values or permissions.
    descriptions = []
    for key in paths:
        op = deref(spec, spec["paths"][key]).get("get", {})
        if not op:
            continue
        security = op.get("security", spec.get("security", []))
        if security:
            # A documented service task may supply discovery context before credentials
            # exist. Only the gateway can activate a reviewed OAuth read.
            if len(security) != 1 or len(security[0]) != 1:
                continue
            scheme = next(iter(security[0]))
            definition = deref(
                spec, spec.get("components", {}).get("securitySchemes", {}).get(scheme, {})
            )
            if definition.get("type") != "oauth2" or not definition.get("flows", {}).get(
                "clientCredentials"
            ):
                continue
        text = " ".join(str(op.get(k) or "") for k in ("summary", "description"))
        descriptions.extend(chunks(text[:800]))
    info = spec["info"]
    return [
        (line, "API documentation · " + name)
        for line in [*chunks(str(info.get("description") or "")[:800]), *descriptions][:48]
    ]
