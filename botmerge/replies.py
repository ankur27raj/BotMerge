"""Plan with approved field names. Render only selected values, locally."""

import re

from google.genai import types

from .contracts import canonical_fields
from .discovery import words
from .policy import Denied


def selection_key(config, key="answer_fields"):
    while key in config.get("input_schema", {}).get("properties", {}):
        key = "_" + key
    return key


def declare_selections(request, entries, matched=(), evidence=()):
    """Add presentation choices to this model request only, never the cached MCP tools."""
    # Prefer detailed descriptions for the most relevant operations. Every read
    # retains its name, summary, argument schema and selectable result fields.
    intent = set(matched)
    ranked = sorted(
        entries,
        key=lambda name: len(intent & words(entries[name][1].get("description", ""))),
        reverse=True,
    )
    detailed = set(ranked[:4])
    for tool in request.config.tools or []:
        for declaration in tool.function_declarations or []:
            if declaration.name not in entries:
                continue
            _, cfg = entries[declaration.name]
            if cfg.get("operation_summary"):
                summary = cfg["operation_summary"][:180]
                usage = cfg.get("usage") if declaration.name in detailed else None
                declaration.description = summary + (
                    f" Use for: {usage['use_when']}. Avoid: {usage['avoid_when']}." if usage else ""
                )
            fields = cfg["fields"]
            choices: dict = {}
            if len(fields) > 1:
                choices[selection_key(cfg)] = {
                    "type": "array",
                    "items": {"type": "string", "enum": fields},
                    "description": "Only the result fields needed to answer this question, in answer order.",
                }
            if evidence:
                choices[selection_key(cfg, "also_cite")] = {
                    "type": "string",
                    "enum": ["none", *map(str, evidence)],
                    "description": "Evidence ID answering a separate knowledge question in this message. Choose none for a live value alone.",
                }
            if not choices:
                continue
            if declaration.parameters_json_schema is not None:
                schema = declaration.parameters_json_schema
                declaration.parameters_json_schema = {
                    **schema,
                    "properties": {**schema.get("properties", {}), **choices},
                    "required": [*schema.get("required", []), *choices],
                }
            else:
                params = declaration.parameters or types.Schema(type=types.Type.OBJECT)
                declaration.parameters = params.model_copy(
                    update={
                        "properties": {
                            **(params.properties or {}),
                            **{
                                key: types.Schema.model_validate(choice)
                                for key, choice in choices.items()
                            },
                        },
                        "required": [*(params.required or []), *choices],
                    }
                )


def select_fields(config, requested):
    allowed = config["fields"]
    if requested is None and len(allowed) == 1:
        return list(allowed)
    if (
        not isinstance(requested, list)
        or not 1 <= len(requested) <= len(allowed)
        or not all(isinstance(key, str) for key in requested)
    ):
        return []
    fields = list(canonical_fields(allowed, requested))
    # A bare leaf must identify exactly one path across the entire contract,
    # including unapproved columns. Approval is still checked on the resolved path.
    paths = config.get("response_fields", {})
    for i, key in enumerate(fields):
        if key not in paths and "." not in key:
            candidates = [path for path in paths if path.endswith("." + key)]
            if len(candidates) == 1 and "[]" not in candidates[0]:
                fields[i] = candidates[0]
    if len(set(fields)) != len(fields) or not set(fields) <= set(allowed):
        return []
    return list(fields)


def focus_fields(config, requested, *, previous, arguments, matched, withheld, terms):
    """Honor a parameter-only refinement and bound an open-ended overview."""
    fields = select_fields(config, requested)
    if not fields:
        return []
    subjects = set(matched) - words(" ".join(arguments))
    if previous and not subjects and not withheld and not {"first", "second", "all"} & set(terms):
        earlier = select_fields(config, previous.get("fields"))
        if earlier:
            return earlier
    if len(fields) <= 3 or "all" in terms:
        return fields
    # A longer list is appropriate when the question identifies multiple
    # properties. Shared group names alone do not count as individual requests.
    named = [f for f in fields if words(f.rsplit(".", 1)[-1]) & subjects]
    # Prefer an explicitly requested scalar to incidental details in child collections.
    direct = [f for f in named if "[]" not in f]
    if direct and not any(words(f.partition("[]")[0]) & subjects for f in named if "[]" in f):
        return direct
    return named or fields[:3]


def _label(name):
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name.replace("[]", ""))
    words = re.sub(r"[._ -]+", " ", words).strip().lower()
    # A measurement level in the identifier qualifies the label, never the value.
    return re.sub(r" (\d+)(mm|cm|m|km|ft)$", r" at \1 \2", words)


def _join(items):
    if len(items) < 3:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _value(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return _join([_value(v) for v in value]) or "none"
    return str(value)


def render_live(config, fields, values, units=None):
    """Materialize only validated names. Never accept model-authored answer text."""
    if not select_fields(config, fields) or not set(fields) <= values.keys():
        raise Denied("Missing approved answer fields")

    # Keep parallel columns from the same array together, preserving row identity.
    groups: dict[str, list[str]] = {}
    for key in fields:
        group, marker, _ = key.partition("[].")
        groups.setdefault((group or "items") if marker else "", []).append(key)
    sentences = []
    for group, keys in groups.items():
        if group:
            labels = [_label(k.split("[].", 1)[1]) for k in keys]
            rows = []
            for row in zip(*(values[k] for k in keys), strict=True):
                rows.append(_join([_value(v) for v in row]))
            if not rows:
                sentences.append(f"I found no matching {_label(group)}.")
            elif len(keys) == 1:
                sentences.append(
                    f"For {_label(group)}, the {labels[0]} values are " + _join(rows) + "."
                )
            else:
                heading = f"Here’s what I found for {_label(group)} ({_join(labels)})"
                sentences.append(heading + ": " + ", ".join(rows) + ".")
            continue
        clauses: list[str] = []
        prefixes = {key.rpartition(".")[0] for key in keys}
        for key in keys:
            name = key.rsplit(".", 1)[-1] if clauses and len(prefixes) == 1 else key
            label, value = _label(name), values[key]
            unit = (units or {}).get(key) if key in config.get("unit_sources", {}) else None
            display = _value(value)
            if unit and type(value) in (float, int):
                display += ("" if unit.startswith(("°", "%", "‰")) else " ") + unit
            if isinstance(value, bool) and label.startswith("is "):
                clauses.append(f"it is {'' if value else 'not '}{label[3:]}")
            elif isinstance(value, bool) and label.startswith("has "):
                clauses.append(f"it {'has' if value else 'does not have'} {label[4:]}")
            elif (
                not unit
                and label.endswith("s")
                and not label.endswith(("us", "ss"))
                and type(value) is int
                and value != 1
            ):
                clauses.append(f"there are {display} {label}")
            else:
                clauses.append(f"the {label} is {display}")
        text = _join(clauses)
        sentences.append(
            text[0].upper() + text[1:] + ("" if text.endswith((".", "?", "!")) else ".")
        )
    return " ".join(sentences)
