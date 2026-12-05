"""Development-domain check through owner and embedded-widget APIs, with scripted ADK output."""

import json
import secrets
import sqlite3
from urllib.parse import parse_qs, urlsplit

import httpx
from google.adk.models import Gemini
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from botmerge.contracts import build_target
from botmerge.runtime import permitted_terms
from demo.run import endpoint
from demo.workspace import platform


def test_calendar_date_arguments():
    import pytest

    schema = {"type": "string", "format": "date"}
    cfg = {
        "input_schema": {"type": "object", "properties": {"day": schema}},
        "parameters": {"day": {"in": "query", "schema": schema}},
        "path": "/availability",
    }
    entries = {"tool": (None, cfg)}
    question = "day 2028-02-29 or 2026-02-29"
    assert permitted_terms(question, {"day"}, entries) == (["day", "2028-02-29"], {"2028-02-29"})
    assert permitted_terms(question, {"day"}, {}) == (["day"], set())
    assert build_target(cfg, {"day": "2028-02-29"}) == "/availability?day=2028-02-29"
    with pytest.raises(ValueError):
        build_target(cfg, {"day": "2026-02-29"})


def test_admin_clinic_onboards_original_spec_and_serves_distinct_dates(tmp_path, monkeypatch):
    packets = []

    async def scripted(model, request, stream=False):
        packet = json.loads(request.contents[-1].parts[0].text)
        packets.append(packet)
        if "passages" in packet:
            payload = {
                "journeys": [
                    {"task": "List appointment slots", "quote": packet["passages"][0], "passage": 0}
                ],
                "gaps": [],
            }
            parts = [types.Part.from_text(text=json.dumps(payload))]
        elif "operations" in packet:
            (op,) = packet["operations"]
            payload = {
                "operations": [
                    {
                        "path": op["path"],
                        "status": "candidate",
                        "reason": "Displays administrative availability",
                        "journey": 0,
                        "fields": op["response_fields"],
                    }
                ]
            }
            parts = [types.Part.from_text(text=json.dumps(payload))]
        else:
            terms = packet["terms_in_order"]
            day = next((word for word in terms if word.startswith("2026-")), None)
            if day:
                parts = [
                    types.Part.from_function_call(name="calendar_availability", args={"day": day})
                ]
            elif "slots" in terms and "tentative" not in terms:
                parts = [types.Part.from_function_call(name="clarify", args={"parameter": "day"})]
            else:
                parts = [
                    types.Part.from_function_call(
                        name="cite", args={"passage": packet["evidence"][0]["id"]}
                    )
                ]
        yield LlmResponse(content=types.Content(role="model", parts=parts))

    port = 18530
    url = f"http://127.0.0.1:{port}"
    clinic = f"http://localhost:{port + 3}"
    password = secrets.token_urlsafe()
    monkeypatch.setenv("BOTMERGE_OWNER_PASSWORD", password)
    monkeypatch.setenv("BOTMERGE_GEMINI_API_KEY", "unused-local-double")
    monkeypatch.setattr(Gemini, "generate_content_async", scripted)
    with (
        platform(tmp_path, port, clinic=True, start_worker=False) as (app, workspace),
        endpoint(app, port),
        httpx.Client(base_url=url, headers={"origin": url}, trust_env=False) as owner,
        httpx.Client(base_url=url, headers={"origin": url}, trust_env=False) as viewer,
    ):

        def post(path, body):
            r = owner.post(path, json=body)
            r.raise_for_status()
            return r.json()

        post("/v1/login", {"password": password})
        spec = owner.get(clinic + "/openapi.json").text
        post(
            "/v1/sources",
            {
                "website": clinic,
                "source": "calendar",
                "origin": clinic,
                "spec": spec,
                "authorized": True,
            },
        )
        bot = post(
            "/v1/bots",
            {
                "name": "Appointment desk",
                "website": clinic,
                "sources": ["calendar"],
                "authorized": True,
            },
        )
        path = "/v1/bots/" + bot["id"]
        for _ in range(3):
            assert workspace.work_one()
        bot = owner.get(path).json()
        read, write = sorted(bot["proposals"], key=lambda p: p["method"])
        assert read["status"] == "candidate" and write["status"] == "excluded"
        assert set(read["fields"]) == {"slots[].start", "slots[].status"}
        bot = post(
            path + "/decisions",
            {"revision": bot["revision"], "id": read["id"], "decision": "approved", "attest": True},
        )
        bot = post(path + "/publish", {"revision": bot["revision"]})
        host = urlsplit(bot["host_url"])
        assert bot["id"] in owner.get(bot["host_url"]).text
        widget = "/v1/widget/" + bot["id"]
        token = viewer.post(
            widget + "/sessions", json={"invite": parse_qs(host.fragment)["bm-invite"][0]}
        ).json()["token"]
        viewer.headers["Authorization"] = "Bearer " + token

        def ask(question):
            response = viewer.post(widget + "/messages", json={"question": question})
            response.raise_for_status()
            return response.json()

        first = ask("Which appointment slots are available on 2026-12-14?")
        assert first["kind"] == "live" and all(
            v in first["answer"] for v in ("09:15", "14:30", "tentative", "confirmed")
        )
        with sqlite3.connect(tmp_path / "appointments.db") as db:
            db.execute("UPDATE availability SET start='11:25' WHERE day='2026-12-15'")
        second = ask("Which appointment slots are available on 2026-12-15?")
        assert (
            second["kind"] == "live"
            and "11:25" in second["answer"]
            and "09:15" not in second["answer"]
        )
        assert (
            "calendar_availability" in first["citations"]
            and "calendar_availability" in second["citations"]
        )
        assert ask("Show appointment slots")["kind"] == "clarify"
        hours = ask("When does the reception desk open on weekdays?")
        assert "eight" in hours["answer"] and hours["citations"] == [clinic + "/hours"]
        assert "await confirmation" in ask("What are tentative slots?")["answer"]
        with workspace.connect() as db:
            events = db.execute("SELECT event_data FROM events").fetchall()
            db.execute(
                "UPDATE bm_viewer SET expires_at=now() WHERE digest=%s", (workspace.digest(token),)
            )
        calls = len(packets)
        assert (
            viewer.post(
                widget + "/messages", json={"question": "Which slots on 2026-12-14?"}
            ).status_code
            == 403
        )
        assert len(packets) == calls == 7
        serialized = repr([first, second, packets, events])
        assert "fixture-private" not in serialized and "internal_note" not in serialized
        assert "11:25" not in repr([packets, events])
