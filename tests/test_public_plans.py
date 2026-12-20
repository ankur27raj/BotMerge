"""No live inference or external network. Exercise native ADK, private MCP and grant checks."""

import json
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from google.adk.models import Gemini
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from botmerge import intake, mcp_runtime, planning, public_search
from botmerge.planning import Step
from botmerge.policy import Denied
from demo.run import endpoint
from demo.workspace import platform


def statement(code):
    return {
        "rank": "normal",
        "id": "q32$unique",
        "mainsnak": {
            "snaktype": "value",
            "property": "P297",
            "datavalue": {"type": "string", "value": code},
        },
    }


def test_verify_search_results():
    page = {"ns": 0, "title": "Sample", "pageprops": {"wikibase_item": "Q32"}}

    def match(*pages):
        return public_search._entity({"query": {"pages": list(pages)}}, "Sample", "")

    assert match(page) == "Q32"
    assert match(page, {**page, "pageprops": {"wikibase_item": "Q33"}}) is None
    assert match({**page, "pageprops": {"wikibase_item": "Q32", "disambiguation": ""}}) is None
    assert match({**page, "title": "Not Sample"}) is None

    def read(*items):
        return public_search._values(
            {"claims": {"P297": list(items)}}, "Q32", "P297", ["iso_3166_country_alpha2"]
        )

    assert read(statement("AB")) == {"iso_3166_country_alpha2": "AB"}
    assert not read(statement("AA"), statement("BB"))
    assert not read({**statement("AA"), "rank": "deprecated"})
    assert not read({**statement("AA"), "qualifiers": {"invalid": []}})
    assert not read({**statement("AA"), "id": "Q321$other"})
    assert not read(statement("https://attacker.test"))


def contract():
    def operation(name, param, field):
        spec = {"type": "object", "properties": {field: {"type": "integer"}}}
        return {
            "get": {
                "operationId": name,
                "summary": "Find stock by " + param,
                "parameters": [
                    {
                        "name": param,
                        "required": True,
                        "in": "query",
                        "schema": {"type": "string" if param == "region" else "integer"},
                    }
                ],
                "responses": {
                    "200": {
                        "description": "Public read",
                        "content": {"application/json": {"schema": spec}},
                    }
                },
            }
        }

    return {
        "openapi": "3.1.0",
        "info": {"title": "Inventory", "version": "1"},
        "servers": [{"url": "https://inventory.example"}],
        "paths": {
            "/branch": operation("branch", "region", "depot"),
            "/stock": operation("inventory", "siteId", "available"),
        },
    }


def steps():
    return [
        Step(tool="web_search", inputs=["subject=ref1"], fields=["iso_3166_country_alpha2"]),
        Step(tool="api_branch", inputs=["region=1.iso_3166_country_alpha2"], fields=["depot"]),
        Step(tool="api_inventory", inputs=["siteId=2.depot"], fields=["available"]),
    ]


def test_plan_rejects_unapproved_inputs_and_cycles():
    cfg = {
        "origin": "https://service.example",
        "method": "GET",
        "input_schema": {"required": ["region"]},
        "parameters": {"region": {"schema": {"type": "string"}}},
        "fields": ["depot"],
        "path": "/branch",
        "response_fields": {"depot": {"type": "integer"}},
    }
    grant = uuid4()
    entries = {"api_branch": (grant, cfg)}
    snapshot = {"grants": {"api_branch": str(grant)}}
    assert not planning.catalog(snapshot, entries)
    snapshot["dynamic_policy"] = public_search.POLICY
    assert planning.catalog(snapshot, entries) == entries
    assert not planning.catalog(snapshot, {"api_branch": (uuid4(), cfg)})
    assert not planning.catalog(
        snapshot, {"api_branch": (grant, {**cfg, "service": {"name": "x"}})}
    )
    first, last, _ = steps()
    refs = {"ref1": (0, 6, "Sample")}
    assert planning.validate([first, last], entries, refs, {}).dependencies == (grant,)
    for invalid in (
        [first],
        [last, first],
        [first, last, last],
        [first, first, last],
        [first, last.model_copy(update={"fields": ["unapproved"]})],
        [first.model_copy(update={"fields": ["url"]}), last],
        [first, last.model_copy(update={"inputs": ["region=3.depot"]})],
        [first, last.model_copy(update={"inputs": ["region=literal"]})],
        [first, last.model_copy(update={"inputs": ["region=ref1"]})],
        [
            first,
            last.model_copy(update={"inputs": ["region=1.iso_3166_country_alpha2", "url=ref1"]}),
        ],
    ):
        with pytest.raises(Denied):
            planning.validate(invalid, entries, refs, {})
    for sensitive in (
        "a@sample.test",
        "123456",
        "http://secret",
        "one two three four five",
        "ref1/secret",
    ):
        with pytest.raises(Denied):
            planning.validate([first, last], entries, {"ref1": (0, 2, sensitive)}, {})


@pytest.mark.parametrize("scenario", ["success", "ambiguous", "revoked", "release", "offline"])
def test_one_source_search_and_three_step_plan(tmp_path, monkeypatch, scenario):
    calls = []
    packets = []
    monkeypatch.setenv("BOTMERGE_GEMINI_API_KEY", "unused-local-double")
    monkeypatch.setattr(intake, "read_link", lambda *_: (contract(), []))

    async def scripted(model, request, stream=False):
        packet = json.loads(request.contents[-1].parts[0].text)
        packets.append(packet)
        if "passages" in packet:
            output = {"journeys": [], "facts": [], "gaps": []}
        elif "operations" in packet:
            output = {
                "operations": [
                    {
                        "path": op["path"],
                        "status": "candidate",
                        "fields": op["response_fields"],
                        "reason": "Documented read",
                        "journey": op["documented_journey"],
                    }
                    for op in packet["operations"]
                ]
            }
        else:
            assert "Fictionland" not in str(packet) and "681" not in str(packet)
            assert packet["public_references"] == ["ref1"]
            part = types.Part.from_function_call(
                name="plan_reads", args={"steps": [s.model_dump() for s in steps()]}
            )
            yield LlmResponse(content=types.Content(role="model", parts=[part]))
            return
        yield LlmResponse(
            content=types.Content(
                role="model", parts=[types.Part.from_text(text=json.dumps(output))]
            )
        )

    monkeypatch.setattr(Gemini, "generate_content_async", scripted)

    def fetch(origin, path, *args, admit, **kwargs):
        admit(lambda: calls.append((origin.url, path)))
        query = parse_qs(urlsplit(path).query)
        if origin == public_search.INDEX:
            assert query["gsrsearch"] == ["Fictionland"]
            assert "stock" not in path
            if scenario == "offline":
                raise TimeoutError()
            if scenario == "revoked":
                revoke()
            return json.dumps(
                {
                    "query": {
                        "pages": [
                            {"ns": 0, "title": "Fictionland", "pageprops": {"wikibase_item": "Q32"}}
                        ]
                    }
                }
            ).encode()
        if origin == public_search.DATA:
            assert query["entity"] == ["Q32"] and query["property"] == ["P297"]
            claims = [statement("AB")]
            if scenario == "ambiguous":
                claims.append(statement("AC"))
            return json.dumps({"claims": {"P297": claims}}).encode()
        assert origin.url == "https://inventory.example"
        if path == "/branch?region=AB":
            return b'{"depot":681,"other":999}'
        assert path == "/stock?siteId=681"
        if scenario == "release":
            revoke()
        return b'{"available":73}'

    monkeypatch.setattr(public_search, "fetch", fetch)
    monkeypatch.setattr(mcp_runtime, "fetch", fetch)
    port = 18677
    base = f"http://127.0.0.1:{port}"
    with (
        platform(tmp_path, port, start_worker=False, open_dashboard=True) as (app, w),
        endpoint(app, port),
        httpx.Client(base_url=base, headers={"Origin": base}, trust_env=False) as c,
    ):

        def post(path, **body):
            response = c.post(path, json=body)
            response.raise_for_status()
            return response.json()

        bot = post(
            "/v1/bots",
            name="Inventory",
            authorized=True,
            docs_url="https://inventory.example/openapi.json",
        )
        for _ in range(3):
            assert w.work_one()
        path = "/v1/bots/" + bot["id"]
        bot = c.get(path).json()
        assert len(bot["proposals"]) == 2
        for proposal in bot["proposals"]:
            bot = post(
                path + "/decisions",
                revision=bot["revision"],
                id=proposal["id"],
                decision="approved",
                attest=True,
            )
        assert not bot["routes"]
        bot = post(path + "/publish", revision=bot["revision"], dynamic_reads=True)

        def revoke():
            post(path + "/revoke", revision=bot["revision"], id=bot["proposals"][0]["id"])

        widget = "/v1/widget/" + bot["id"]
        c.headers["Authorization"] = "Bearer " + post(widget + "/sessions")["token"]
        question = "Stock in Fictionland?"
        confirm = post(widget + "/messages", question=question)
        assert "Fictionland" in confirm["answer"] and not calls
        data = {"question": question, "confirmation": confirm["confirmation"]}
        response = c.post(widget + "/messages", json=data)
        assert len(packets) == 3
        if scenario == "success":
            assert response.json()["kind"] == "live" and "73" in response.text
            assert len(calls) == 4 and "681" not in response.text
            assert "https://www.wikidata.org/wiki/Q32" in response.json()["citations"]
            assert c.post(widget + "/messages", json=data).status_code == 403
            assert len(calls) == 4
            first = bot["published_revision"]
            post(path + "/knowledge", revision=bot["revision"])
            for _ in range(3):
                assert w.work_one()
            draft = c.get(path).json()
            for proposal in draft["proposals"]:
                draft = post(
                    path + "/decisions",
                    revision=draft["revision"],
                    id=proposal["id"],
                    decision="approved",
                    attest=True,
                )
            latest = post(path + "/publish", revision=draft["revision"])
            restored = post(path + "/rollback", revision=latest["revision"], target=first)
            with w.connect() as db:
                snapshot = db.execute(
                    "select snapshot from bm_publication where bot=%s and revision=%s",
                    (bot["id"], restored["published_revision"]),
                ).fetchone()["snapshot"]
            assert snapshot["grants"] and "dynamic_policy" not in snapshot
        elif scenario in ("revoked", "release"):
            assert response.status_code in (403, 409)
            assert "73" not in response.text
            assert len(calls) == (1 if scenario == "revoked" else 4)
        else:
            assert response.json()["kind"] == "clarify"
            assert len(calls) == (1 if scenario == "offline" else 2)


def test_two_entities_and_mixed_inputs_use_only_bound_sources():
    cfg = {
        "origin": "https://service.example",
        "method": "GET",
        "input_schema": {"required": ["start", "end"]},
        "parameters": {key: {"schema": {"type": "string"}} for key in ["start", "end"]},
        "fields": ["start", "end", "cost"],
        "path": "/cost",
        "response_fields": {"cost": {"type": "integer"}},
    }
    entries = {"estimate": (uuid4(), cfg)}
    refs = {"ref1": (0, 6, "Sample"), "ref2": (7, 11, "Demo")}

    def build(end):
        return planning.expand("estimate", ["start=ref1.iata_code", "end=" + end], ["cost"])

    dual = planning.validate(build("ref2.iata_code"), entries, refs, {})
    assert dual.sinks == (3,) and dual.steps[-1].inputs == ["start=1.iata_code", "end=2.iata_code"]
    mixed = planning.validate(build("arg1"), entries, refs, {"arg1": "XYZ"})
    assert mixed.sinks == (2,) and "XYZ" in mixed.disclosure
    nested = [Step(tool="web_search_then_read", inputs=[ref], fields=["iata_code"]) for ref in refs]
    assert (
        planning.prepare([*nested, dual.steps[-1]], entries, refs, {}, ["cost"], 1, ["cost"])
        == dual
    )
    with pytest.raises(Denied):
        planning.prepare(
            [*nested, dual.steps[-1].model_copy(update={"fields": ["end"]})],
            entries,
            refs,
            {},
            ["cost"],
            1,
            ["cost"],
        )
    with pytest.raises(Denied):
        planning.prepare(
            [
                Step(tool="web_search_then_read", inputs=["literal"], fields=["iata_code"]),
                nested[-1],
                dual.steps[-1],
            ],
            entries,
            refs,
            {},
            ["cost"],
            1,
            ["cost"],
        )
    with pytest.raises(Denied):
        planning.validate(build("ref2.iata_code"), entries, refs, {"arg1": "XYZ"})
    assert planning.answer_choices(cfg, ["cost"]) == ["cost"]
    assert planning.answer_choices(cfg, ["end"]) == ["end", "cost"]
    assert len(planning.expand("locate", ["x=ref1.longitude", "y=ref1.latitude"], ["cost"])) == 2
