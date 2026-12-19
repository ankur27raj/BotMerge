"""Cross-service regression with scripted inference, real ADK, PostgreSQL and MCP."""

import json
import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from google.adk.models import Gemini
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from botmerge import intake, mcp_runtime, pathways
from botmerge.contracts import build_target, compile_read, project
from botmerge.policy import Denied, Scope, ViewerAccess
from botmerge.transport import Origin
from demo.run import endpoint
from demo.workspace import platform


def contract(lookup=False):
    output = {"type": "object", "properties": {"stock": {"type": "integer"}}}
    params = [
        {
            "in": "query",
            "name": "branch_id",
            "required": True,
            "schema": {"type": "integer", "minimum": 1},
        },
        {"in": "query", "name": "detail", "schema": {"type": "boolean"}},
    ]
    if lookup:
        output = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "branchId": {"type": "integer"},
                    "region": {"type": "string"},
                },
            },
        }
        params = [{"in": "query", "name": "label", "required": True, "schema": {"type": "string"}}]
    return {
        "openapi": "3.1.0",
        "info": {"title": "Directory", "version": "1"},
        "servers": [
            {"url": "https://directory.example" if lookup else "https://inventory.example/v3"}
        ],
        "paths": {
            ("/find" if lookup else f"/stock{i}"): {
                "get": {
                    "summary": "Find a branch by label" if lookup else "Read branch stock",
                    "operationId": "find" if lookup else f"stock{i}",
                    "parameters": params,
                    "responses": {
                        "200": {
                            "description": "Published data",
                            "content": {"application/json": {"schema": output}},
                        }
                    },
                }
            }
            for i in range(1 if lookup else 6)
        },
    }


def test_authorized_prefix_and_root_array():
    spec = contract(True)
    op = spec["paths"]["/find"]["get"]
    origin = Origin("https://directory.example")

    def compile_op():
        return compile_read(spec, origin, "/find", {}, op, "directory")

    cfg = compile_op()
    cfg["fields"] = ["[].label", "[].region"]
    assert build_target(cfg, {"label": "Silver Oak"}, allow_phrase=True) == "/find?label=Silver+Oak"
    with pytest.raises(ValueError):
        project(cfg, [{"label": "Oak"}])
    assert project(cfg, [{"label": "Oak"}], optional=["[].region"]) == {
        "[].label": ["Oak"],
        "[].region": [None],
    }
    for prefix in ("/../other", "//else", "/a?url=b", "/a#bad", "/a/{path}"):
        spec["servers"] = [{"url": origin.url + prefix}]
        with pytest.raises(ValueError):
            compile_op()
    spec["servers"] = [{"url": origin.url + "/first"}, {"url": origin.url + "/second"}]
    with pytest.raises(ValueError):
        compile_op()


def test_private_references_and_stale_consent():
    assert not pathways.references("user@private.test https://secret.example/hidden 2351", set())
    assert (
        pathways.references("stock in Silver Oak, West?", {"stock", "in"})["ref1"][2]
        == "Silver Oak, West"
    )
    access = ViewerAccess(Scope(uuid4(), uuid4()), b"viewer", 1)
    pending = pathways.Pending(
        "permit", access, b"question", "route", "ref1", ["stock"], time.monotonic() + 30
    )
    assert pending.verify(access, b"question", "permit") == ("route", "ref1", ["stock"])
    for other in (
        replace(access, viewer_digest=b"visitor"),
        replace(access, revision=2),
        replace(access, scope=Scope(uuid4(), uuid4())),
    ):
        with pytest.raises(Denied):
            pending.verify(other, b"question", "permit")
    with pytest.raises(Denied):
        pending.verify(access, b"changed", "permit")
    with pytest.raises(Denied):
        replace(pending, expires=0).verify(access, b"question", "permit")


def test_unavailable_or_conflicting_lookup():
    route = {"match": "label", "transfer": {"id": "item"}, "qualifiers": ["region"]}
    data = {"label": ["Oak", "Oak"], "item": [10, 20], "region": ["South", "North"]}
    assert pathways.resolve(route, "Oak", data) is None
    assert pathways.resolve(route, "Oak", data, "East") is None
    assert pathways.resolve(route, "Oak", data, "South") == {"id": 10}
    assert pathways.resolve(route, "oak", data, "north") == {"id": 20}
    assert pathways.resolve(route, "Oak", {**data, "region": ["North", "North"]}, "North") is None
    assert not pathways.active_routes({}, {})
    cfg = {"method": "GET", "origin": "https://example.org", "response_fields": {"value": {}}}
    snap = {"routes": {"r": {"lookup": "a", "target": "b"}}, "grants": {"a": "one", "b": "two"}}
    for bad in ({"service": {"policy": 1}}, {"delegated": {"policy": 2}}, {"method": "POST"}):
        assert not pathways.active_routes(snap, {"a": ("one", cfg), "b": ("two", {**cfg, **bad})})
    assert not pathways.active_routes(snap, {"a": ("changed", cfg), "b": ("two", cfg)})


@pytest.mark.parametrize("revoke_at", [0, 1, 2])
def test_inventory_chain_through_dashboard(tmp_path, monkeypatch, revoke_at):
    reads = []
    packets = []
    monkeypatch.setenv("BOTMERGE_GEMINI_API_KEY", "unused-local-double")
    monkeypatch.setattr(
        intake, "read_link", lambda origin, path: (contract("directory" in origin.url), [])
    )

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
            assert "Oak" not in str(packet) and "North" not in str(packet)
            assert packet["public_references"] == ["ref1"]
            part = types.Part.from_function_call(
                name="lookup_then_read",
                args={
                    "route_id": next(iter(packet["lookup_routes"])),
                    "reference": "ref1",
                    "answer_fields": ["stock"],
                },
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
        admit(lambda: reads.append((origin.url, path)))
        if len(reads) == revoke_at:
            change("revoke", id=lookup["id"])
        if origin.url == "https://directory.example":
            assert parse_qs(urlsplit(path).query) == {"label": ["Oak"]}
            return b'[{"label":"Oak","branchId":12},{"label":"Oak","branchId":39,"region":"North"}]'
        assert path == late["path"] + "?branch_id=39"
        return b'{"stock":75,"private":"withheld"}'

    monkeypatch.setattr(mcp_runtime, "fetch", fetch)
    port = 18588
    base = f"http://127.0.0.1:{port}"
    with (
        platform(tmp_path, port, start_worker=False, open_dashboard=True) as (app, w),
        endpoint(app, port),
        httpx.Client(base_url=base, headers={"Origin": base}, trust_env=False) as c,
    ):

        def post(path, **body):
            resp = c.post(path, json=body)
            resp.raise_for_status()
            return resp.json()

        bot = post(
            "/v1/bots",
            name="Inventory",
            authorized=True,
            docs_url="https://inventory.example/openapi.json",
            lookup_docs_url="https://directory.example/openapi.json",
        )
        path = "/v1/bots/" + bot["id"]

        def change(action, **kwargs):
            return post(path + "/" + action, revision=c.get(path).json()["revision"], **kwargs)

        for _ in range(4):
            assert w.work_one()
        bot = c.get(path).json()
        late = next(p for p in bot["proposals"] if p["status"] == "pending")
        lookup = next(p for p in bot["proposals"] if p["source"] == "lookup")
        change("decisions", id=lookup["id"], decision="approved", attest=True)
        change("continue")
        assert w.work_one()
        bot = c.get(path).json()
        assert len(bot["proposals"]) == 7
        late = next(p for p in bot["proposals"] if p["id"] == late["id"])
        assert late["status"] == "candidate" and late["path"].startswith("/v3/")
        assert {v["name"] for v in late["inputs"]} == {"branch_id", "detail"}
        for p in bot["proposals"]:
            if p["source"] == "lookup":
                assert p["decision"] == "approved"
                continue
            accept = p["id"] == late["id"]
            bot = change(
                "decisions",
                id=p["id"],
                decision="approved" if accept else "rejected",
                attest=accept,
            )
        assert len(bot["routes"]) == 1
        change("publish", routes=list(bot["routes"]))
        widget = "/v1/widget/" + bot["id"]
        c.headers["Authorization"] = "Bearer " + post(widget + "/sessions")["token"]
        message = widget + "/messages"
        question = "Stock in Oak, North?"
        consent = post(message, question=question)
        assert consent["kind"] == "clarify" and "Oak" in consent["answer"] and not reads
        confirm = {"question": question, "confirmation": consent["confirmation"]}
        response = c.post(message, json=confirm)
        assert len(packets) == 5  # profile, three review batches and one plan
        if revoke_at:
            assert response.status_code in (403, 409)
            assert "75" not in response.text and len(reads) == revoke_at
        else:
            assert response.json()["kind"] == "live" and "75" in response.text
            assert "private" not in response.text and len(reads) == 2
            assert c.post(message, json=confirm).status_code == 403
            assert len(reads) == 2


def test_root_array_evidence_is_confined_to_the_selected_row():
    from botmerge.replies import select_fields

    cfg = {"fields": ["[].value", "[].meta.detail"]}
    assert select_fields(cfg, ["value", "meta.detail"]) == cfg["fields"]
    assert not select_fields(cfg, ["detail"])
    assert not select_fields(cfg, ["value", "[].value"])
    assert not select_fields({"fields": ["nested[].value"]}, ["value"])


def test_api_summaries_do_not_establish_policies():
    from botmerge.discovery import Page
    from botmerge.inference import ExtractedProfile, Fact, generation_schema, understand

    class Output:
        def generate(self, stage, payload, schema):
            assert payload["discovery_only"] == [0]
            assert generation_schema(stage, schema, payload)["properties"]["facts"]["maxItems"] == 0
            return ExtractedProfile(
                journeys=[], gaps=[], facts=[Fact(passage=0, topic="Limits", quote="Limit results")]
            )

    with pytest.raises(ValueError, match="business fact"):
        understand(
            Output(), Page("", ("Limit results",), "", "", ("API documentation · directory",))
        )


def test_explicit_endpoint_uses_the_reviewed_server_prefix():
    result = intake.analyze(
        {
            "endpoint": "https://inventory.example/v3/stock0",
            "docs_url": "",
            "spec": contract(),
            "source": "items",
        },
        Origin,
    )
    assert result["contract"]["path"] == "/stock0"
    with pytest.raises(intake.InputGap):
        intake.analyze(
            {
                "endpoint": "https://inventory.example/stock0",
                "docs_url": "",
                "spec": contract(),
                "source": "items",
            },
            Origin,
        )
