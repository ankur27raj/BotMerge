"""Validate a model-selected acyclic plan before disclosure and again before execution."""

import asyncio
import math
import re
from copy import deepcopy
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from . import pathways, public_search
from .contracts import build_target
from .discovery import words
from .policy import Denied
from .replies import focus_fields, render_live, select_fields
from .transport import LiveReadError


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: str
    inputs: list[str]
    fields: list[str]


@dataclass(frozen=True)
class Plan:
    steps: tuple[Step, ...]
    dependencies: tuple[UUID, ...]
    sinks: tuple[int, ...]
    disclosure: str


def catalog(snapshot, entries):
    if snapshot.get("dynamic_policy") != public_search.POLICY:
        return {}
    return {
        name: (grant, cfg)
        for name, (grant, cfg) in entries.items()
        if pathways._public(cfg) and snapshot["grants"].get(name) == str(grant)
    }


def _bindings(step):
    result = {}
    if len(step.inputs) > 12:
        raise Denied("Too many inputs")
    for pair in step.inputs:
        name, separator, ref = pair.partition("=")
        name, ref = name.strip(), ref.strip()
        if not separator or not ref or name in result:
            raise Denied("Invalid binding")
        result[name] = ref
    return result


def _term(refs, ref):
    if ref not in refs:
        raise Denied("Unknown public reference")
    term, _, qualifier = refs[ref][2].partition(",")
    public_search.validate_subject(term)
    if qualifier:
        public_search.validate_subject(qualifier.strip())
    return term, qualifier.strip()


def prepare(steps, entries, refs, arguments, matched, withheld, terms):
    """Normalize model syntax, then focus only terminal fields before asking consent."""
    parsed = []
    for raw in steps:
        step = Step.model_validate(raw)
        if step.tool in {"web_search", "web_search_then_read"}:
            # Inside a plan the search action has one subject and returns only public
            # facts. Its eventual target must still be explicitly bound in a later step.
            inputs = step.inputs
            if len(inputs) == 1 and inputs[0] in refs:
                inputs = ["subject=" + inputs[0]]
            step = Step(tool="web_search", inputs=inputs, fields=step.fields)
        elif step.tool in entries:
            fields = select_fields(entries[step.tool][1], step.fields)
            step = step.model_copy(update={"fields": fields})
        parsed.append(step)

    plan = validate(parsed, entries, refs, arguments)
    for sink in plan.sinks:
        step = parsed[sink - 1]
        cfg = entries[step.tool][1]
        fields = focus_fields(
            cfg,
            step.fields,
            previous=None,
            arguments={},
            matched=matched,
            withheld=withheld,
            terms=terms,
        )
        if not set(fields) <= set(answer_choices(cfg, matched)):
            raise Denied("Unrequested input echo")
        parsed[sink - 1] = step.model_copy(update={"fields": fields})
    return validate(parsed, entries, refs, arguments)


def validate(steps, entries, refs, arguments):
    if not 2 <= len(steps) <= 4:
        raise Denied("Plan limit")
    grants = []
    outputs: dict[str, int] = {}
    used = set()
    supplied = set()
    disclosures = []
    searches: set[tuple[str, str]] = set()
    seen = set()
    for index, step in enumerate(steps, 1):
        bindings = _bindings(step)
        if not step.fields or len(step.fields) > 24 or len(set(step.fields)) != len(step.fields):
            raise Denied("Invalid fields")
        if step.tool == "web_search":
            prop = public_search.properties(step.fields)
            if bindings.keys() != {"subject"} or len(searches) >= 2:
                raise Denied("Invalid search")
            ref = bindings["subject"]
            term, qualifier = _term(refs, ref)
            if (ref, prop) in searches:
                raise Denied("Repeated search")
            searches.add((ref, prop))
            detail = f" (check “{qualifier}” locally)" if qualifier else ""
            disclosures.append(
                f"{index}. Search Wikipedia for “{term}”{detail} and check {', '.join(step.fields)} on Wikidata."
            )
        else:
            if step.tool not in entries or step.tool in seen:
                raise Denied("Unapproved or repeated operation")
            seen.add(step.tool)
            grant, cfg = entries[step.tool]
            if not pathways._public(cfg) or not set(step.fields) <= set(cfg["fields"]):
                raise Denied("Invalid public read")
            grants.append(grant)
            match = bindings.pop("@match", None)
            if match:
                column, _, subject = match.partition(":")
                if (
                    column not in step.fields
                    or "[]." not in column
                    or cfg["response_fields"][column]["type"] != "string"
                    or subject not in refs
                ):
                    raise Denied("Invalid row match")
            if (
                not set(cfg["input_schema"]["required"]) <= bindings.keys()
                or not bindings.keys() <= cfg["parameters"].keys()
            ):
                raise Denied("Incomplete or unknown inputs")
            shown = []
            for key, value in bindings.items():
                if value in outputs:
                    used.add(value)
                    description = "step " + value
                elif value in arguments:
                    supplied.add(value)
                    description = str(arguments[value])
                elif value in refs:
                    term, qualifier = _term(refs, value)
                    if qualifier or cfg["parameters"][key]["schema"].get("type") != "string":
                        raise Denied("Invalid public input")
                    description = f"“{term}”"
                else:
                    raise Denied("Missing input evidence")
                shown.append(f"{key} from {description}")
            suffix = " using " + ", ".join(shown) if shown else ""
            disclosures.append(
                f"{index}. Read {', '.join(step.fields)} at {cfg['origin']}{cfg.get('base_path', '')}{cfg['path']}{suffix}."
            )
        outputs.update({f"{index}.{key}": index for key in step.fields})
    intermediate = {outputs[ref] for ref in used}
    sinks = []
    for index, step in enumerate(steps, 1):
        if index not in intermediate:
            if step.tool == "web_search" or "@match" in _bindings(step):
                raise Denied("Search cannot answer a visitor")
            sinks.append(index)
            continue
        match = _bindings(step).get("@match", "").split(":")[0]
        for key in step.fields:
            if key != match and f"{index}.{key}" not in used:
                raise Denied("Unnecessary intermediate field")
            if "[]" in key and (
                not match or key.count("[]") != 1 or key.split("[].")[0] != match.split("[].")[0]
            ):
                raise Denied("Unresolved row")
    if searches and supplied != arguments.keys():
        raise Denied("Unaccounted for supplied inputs")
    if not grants or len(grants) > 3:
        raise Denied("Read limit")
    return Plan(tuple(steps), tuple(grants), tuple(sinks), " ".join(disclosures))


def _coerce(value, schema):
    kind = schema["type"]
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Invalid number")
    if kind == "string" and type(value) in (int, float):
        return str(value)
    if isinstance(value, str):
        if kind in {"number", "integer"} and re.fullmatch(
            r"-?(?:0|[1-9]\d{0,14})(?:\.\d{1,12})?", value
        ):
            return int(value) if "." not in value else float(value)
        if not re.fullmatch(r"[\w -]{1,80}|-?\d{1,15}\.\d{1,12}", value):
            raise ValueError("Unsafe transferred value")
    return value


async def execute(plan, entries, refs, arguments, access, url, credentials, attempts):
    values = dict(arguments)
    sources = []
    answers = []
    release = pathways.ChainRelease(plan.dependencies)
    async with asyncio.timeout(20):
        for index, step in enumerate(plan.steps, 1):
            bindings = _bindings(step)
            if step.tool == "web_search":
                result = await pathways._read(
                    url,
                    credentials,
                    access,
                    plan.dependencies,
                    public_search.TOOL,
                    plan.dependencies[-1],
                    step.fields,
                    {},
                    attempts,
                    search=_term(refs, bindings["subject"]),
                    dynamic=True,
                )
                if not result.get("source") or not result["data"]:
                    raise LiveReadError()
                sources.append(result["source"])
            else:
                grant, cfg = entries[step.tool]
                match = bindings.pop("@match", None)
                args = {}
                for key, ref in bindings.items():
                    value = refs[ref][2] if ref in refs else values[ref]
                    args[key] = _coerce(value, cfg["parameters"][key]["schema"])
                build_target(cfg, args, allow_phrase=grant == plan.dependencies[0])
                result = await pathways._read(
                    url,
                    credentials,
                    access,
                    plan.dependencies,
                    step.tool,
                    grant,
                    step.fields,
                    args,
                    attempts,
                    dynamic=True,
                )
                sources.extend(
                    filter(
                        None, [step.tool, cfg.get("attribution"), cfg.get("license"), cfg["origin"]]
                    )
                )
                if match:
                    column, subject = match.split(":", 1)
                    rows = [
                        i
                        for i, item in enumerate(result["data"][column])
                        if item.casefold() == refs[subject][2].casefold()
                    ]
                    if len(rows) != 1:
                        raise LiveReadError()
                    result["data"] = {
                        k: (v[rows[0]] if "[]" in k else v) for k, v in result["data"].items()
                    }
                if index in plan.sinks:
                    answers.append(
                        render_live(cfg, step.fields, result["data"], result.get("units"))
                    )
            values.update({f"{index}.{key}": value for key, value in result["data"].items()})
    return {
        "kind": "live",
        "answer": " ".join(answers),
        "citations": list(dict.fromkeys(sources)),
    }, release


def expand(target, bindings, answer_fields):
    """Compile field references into the same plan as explicit steps. Never infer a value."""
    groups: dict[tuple[str, str], list[str]] = {}
    args = []
    for binding in bindings:
        key, _, source = binding.partition("=")
        ref, _, field = source.strip().partition(".")
        if field in public_search.FIELDS:
            group = (ref, public_search.FIELDS[field]["property"])
            fields = groups.setdefault(group, [])
            if field not in fields:
                fields.append(field)
            source = f"{list(groups).index(group) + 1}.{field}"
        args.append(key + "=" + source)
    steps = [
        Step(tool="web_search", inputs=["subject=" + ref], fields=fields)
        for (ref, _), fields in groups.items()
    ]
    return [*steps, Step(tool=target, inputs=args, fields=answer_fields)]


def answer_choices(config, matched):
    """Separate possible answers from fields echoed back by the request."""
    return [
        field
        for field in config["fields"]
        if field not in config["parameters"] or words(field) & set(matched)
    ] or config["fields"]


def declare(request, entries, refs, inputs, history, matched):
    """Offer underspecified operations as plan targets without a direct shortcut."""
    prior = {turn["read"]["name"] for turn in history if "read" in turn}
    indirect = {
        name
        for name, (_, cfg) in entries.items()
        if refs and name not in prior and len(inputs) < len(cfg["input_schema"]["required"])
    }
    for bundle in request.config.tools or []:
        if not bundle.function_declarations:
            continue
        bundle.function_declarations = [
            tool for tool in bundle.function_declarations if tool.name not in indirect
        ]
        for tool in bundle.function_declarations:
            if tool.name not in {"plan_reads", "web_search_then_read"}:
                continue
            schema = deepcopy(tool.parameters_json_schema)
            if not schema:
                continue
            tool.parameters_json_schema = schema
            if tool.name == "plan_reads":
                schema["properties"]["steps"].update(minItems=2, maxItems=4)
                definition = schema["$defs"]["Step"]["properties"]
                definition["tool"]["enum"] = [*entries, "web_search"] if refs else list(entries)
            else:
                schema["properties"]["target"]["enum"] = list(entries)
                choices = sorted(
                    {field for _, cfg in entries.values() for field in answer_choices(cfg, matched)}
                )
                if len(choices) <= 100:
                    schema["properties"]["answer_fields"]["items"]["enum"] = choices
                params = sorted(
                    {key for _, cfg in entries.values() for key in cfg["input_schema"]["required"]}
                )
                sources = [
                    *inputs,
                    *(ref + "." + field for ref in refs for field in public_search.FIELDS),
                ]
                if 0 < len(params) * len(sources) <= 80:
                    schema["properties"]["bindings"]["items"]["enum"] = [
                        key + "=" + value for key in params for value in sources
                    ]

    return indirect
