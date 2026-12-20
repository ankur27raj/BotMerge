"""One shared, read-only search provider. Only the private MCP server executes it."""

import hashlib
import json
import math
import re
import time
from pathlib import Path
from urllib.parse import urlencode

from .policy import Denied
from .transport import Origin, fetch

_SPEC = (Path(__file__).resolve().parent.parent / "config" / "public_search.json").read_bytes()
FIELDS = json.loads(_SPEC)
POLICY = "public-plan-v1:" + hashlib.sha256(_SPEC).hexdigest()
INDEX = Origin("https://en.wikipedia.org")
DATA = Origin("https://www.wikidata.org")
TOOL = "resolve_public_fact"


def validate_subject(term):
    if (
        not isinstance(term, str)
        or not 2 <= len(term) <= 60
        or not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,3}", term)
        or any(len(word) > 28 for word in term.split())
    ):
        raise Denied("Invalid public subject")


def properties(fields):
    if not fields or len(set(fields)) != len(fields) or not set(fields) <= FIELDS.keys():
        raise Denied("Invalid public attribute")
    ids = {FIELDS[name]["property"] for name in fields}
    if len(ids) != 1:
        raise Denied("One public property per search")
    return ids.pop()


def _entity(response, term, qualifier):
    pages = response.get("query", {}).get("pages", [])
    matches = set()
    for page in pages:
        if page.get("ns") != 0:
            continue
        props = page.get("pageprops", {})
        title = page.get("title", "").casefold()
        root = re.split(r", | \(", title, 1)[0]
        if (title if not qualifier else root) != term.casefold():
            continue
        if qualifier and not re.search(
            r"(?<!\w)" + re.escape(qualifier.casefold()) + r"(?!\w)",
            title + " " + page.get("description", "").casefold(),
        ):
            continue
        if "disambiguation" in props:
            return None
        entity = props.get("wikibase_item", "")
        if re.fullmatch("Q[1-9][0-9]{0,11}", entity):
            matches.add(entity)
    return matches.pop() if len(matches) == 1 else None


def _values(response, entity, prop, fields):
    claims = response.get("claims", {}).get(prop, [])
    rows = []
    for claim in claims:
        if claim.get("rank") == "deprecated":
            continue
        if (
            claim.get("rank") not in {"normal", "preferred"}
            or claim.get("qualifiers")
            or claim.get("id", "").split("$", 1)[0].upper() != entity
            or "$" not in claim.get("id", "")
        ):
            return None
        snak = claim.get("mainsnak", {})
        if snak.get("property") != prop or snak.get("snaktype") != "value":
            return None
        data = snak.get("datavalue", {})
        row = {}
        for key in fields:
            schema = FIELDS[key]
            value = data.get("value")
            if "member" in schema:
                if (
                    snak.get("datatype") != schema["type"]
                    or data.get("type") != "globecoordinate"
                    or not isinstance(value, dict)
                    or value.get("globe")
                    not in {
                        "http://www.wikidata.org/entity/Q2",
                        "https://www.wikidata.org/entity/Q2",
                    }
                ):
                    return None
                value = value.get(schema["member"])
                if (
                    not isinstance(value, (float, int))
                    or isinstance(value, bool)
                    or not math.isfinite(value)
                    or not schema["min"] <= value <= schema["max"]
                ):
                    return None
            elif (
                data.get("type") != "string"
                or not isinstance(value, str)
                or not re.fullmatch(schema["pattern"], value)
            ):
                return None
            row[key] = value
        rows.append(row)
    if rows and all(row == rows[0] for row in rows):
        return rows[0]
    return None


def search(term, qualifier, fields, admit, attempts):
    """Search article text, then resolve one structured claim on the matched item."""
    validate_subject(term)
    if qualifier:
        validate_subject(qualifier)
    prop = properties(fields)
    deadline = time.monotonic() + 8

    def request(origin, **query):
        target = "/w/api.php?" + urlencode({"format": "json", "formatversion": 2, **query})
        attempts.append("search_failed")
        raw = fetch(
            origin, target, "application/json", admit=admit, deadline=deadline, max_bytes=65536
        )
        result = json.loads(raw)
        if not isinstance(result, dict) or "error" in result:
            raise ValueError("Unavailable search")
        attempts[-1] = "search_received"
        return result

    response = request(
        INDEX,
        action="query",
        generator="search",
        gsrsearch=term,
        gsrnamespace=0,
        gsrlimit=8,
        prop="pageprops|description",
        ppprop="wikibase_item|disambiguation",
    )
    entity = _entity(response, term, qualifier)
    if entity:
        result = request(DATA, action="wbgetclaims", entity=entity, property=prop)
        values = _values(result, entity, prop, fields)
        if values:
            return values, DATA.url + "/wiki/" + entity
    return {}, None
