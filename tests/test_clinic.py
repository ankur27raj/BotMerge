"""Development-domain check through owner and embedded-widget APIs, with scripted ADK output."""

import json
import secrets
import sqlite3
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from google.adk.models import Gemini
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from botmerge.contracts import build_target
from botmerge.runtime import permitted_terms
from demo.run import endpoint
from demo.workspace import platform


def test_calendar_date_arguments():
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


@pytest.mark.parametrize(
    ("standalone", "outage", "mixed"),
    [(False, False, False), (True, False, False), (True, True, False), (False, False, True)],
)
def test_admin_clinic_onboards_original_spec_and_serves_distinct_dates(
    tmp_path, monkeypatch, standalone, outage, mixed
):
    from botmerge import mcp_runtime

    fetch = mcp_runtime.fetch
    reads = []

    def observed_fetch(*args, **kwargs):
        reads.append(args[1])
        if outage and len(reads) in {1, 3, 4}:
            raise TimeoutError("private diagnostics")
        return fetch(*args, **kwargs)

    monkeypatch.setattr(mcp_runtime, "fetch", observed_fetch)
    packets = []
    fake_quote = False
    failed_stages = set()

    async def scripted(model, request, stream=False):
        packet = json.loads(request.contents[-1].parts[0].text)
        if not standalone and not mixed:
            from google.genai.errors import ServerError

            stage = (
                "profile"
                if "passages" in packet
                else "mapping"
                if "operations" in packet
                else "chat"
            )
            if stage not in failed_stages:
                failed_stages.add(stage)
                raise ServerError(503, {"message": "sensitive failure body"})
        packets.append(packet)
        if "passages" in packet:
            payload = {
                "facts": [],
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
            history = packet["request_history"]
            if (
                outage
                and not packet["matched_business_terms"]
                and packet["unmatched_content_terms"]
                and not day
            ):
                # Simulate the model replaying a valid old request on a topic switch.
                day = "2026-12-14"
            if "repeat" in terms:
                assert history[-1]["read"]["name"] == "calendar_availability"
                day = history[-1]["read"]["arguments"]["day"]
            if mixed:
                read = types.Part.from_function_call(
                    name="calendar_availability",
                    args={"day": "2026-12-14", "answer_fields": ["slots[].start"]},
                )
                hours = next(
                    item for item in packet["evidence"] if "reception desk" in item["text"]
                )
                citation = types.Part.from_function_call(
                    name="cite",
                    args={"passage": hours["id"], "quote": hours["text"]},
                )
                other = types.Part.from_function_call(
                    name="calendar_availability",
                    args={"day": "2026-12-15", "answer_fields": ["slots[].start"]},
                )
                parts = [
                    [read, other],
                    [read, types.Part.from_function_call(name="decline", args={})],
                    [read, types.Part.from_function_call(name="clarify_reference", args={})],
                    [read, read, citation],
                    [citation, read],
                    [
                        types.Part.from_function_call(
                            name="calendar_availability",
                            args={**read.function_call.args, "also_cite": str(hours["id"])},
                        )
                    ],
                    [
                        types.Part.from_function_call(
                            name="calendar_availability",
                            args={**read.function_call.args, "also_cite": "10000"},
                        )
                    ],
                ][len(packets) - 3]
            elif "why" in terms:
                parts = [types.Part.from_function_call(name="decline", args={})]
            elif "how" in terms and history[-1].get("missing_parameter"):
                parts = [types.Part.from_function_call(name="clarify_reference", args={})]
            elif "those" in terms:
                assert len({h["read"]["arguments"]["day"] for h in history if "read" in h}) == 2
                # Deliberately guess a real prior value. The application must clarify before dispatch.
                parts = [
                    types.Part.from_function_call(
                        name="calendar_availability",
                        args={"day": "2026-12-14", "answer_fields": ["slots[].start"]},
                    )
                ]
            elif day:
                requested = ["slots[].start", "slots[].status"]
                if "only" in terms:
                    requested = ["slots[].start"]
                if "all" in terms:
                    requested = ["slots[].internal_note"]
                parts = [
                    types.Part.from_function_call(
                        name="calendar_availability",
                        args={"day": day, "answer_fields": requested},
                    )
                ]
            elif "who" in terms or ("slots" in terms and "tentative" not in terms):
                parts = [types.Part.from_function_call(name="clarify", args={"parameter": "day"})]
            else:
                parts = [
                    types.Part.from_function_call(
                        name="cite",
                        args={
                            "passage": packet["evidence"][0]["id"],
                            "quote": "Invented quotation"
                            if fake_quote
                            else packet["evidence"][0]["text"],
                        },
                    )
                ]
        yield LlmResponse(content=types.Content(role="model", parts=parts))

    port = 18540 if standalone else 18530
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
        if not standalone:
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
                **(
                    {"endpoint": clinic + "/appointments", "source_name": "calendar"}
                    if standalone
                    else {"website": clinic, "sources": ["calendar"]}
                ),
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
        widget = "/v1/widget/" + bot["id"]
        if standalone:
            assert bot["host_url"] is None and not reads
            token = post(widget + "/sessions", {})["token"]
        else:
            host = urlsplit(bot["host_url"])
            assert bot["id"] in owner.get(bot["host_url"]).text
            token = viewer.post(
                widget + "/sessions", json={"invite": parse_qs(host.fragment)["bm-invite"][0]}
            ).json()["token"]
        viewer.headers["Authorization"] = "Bearer " + token

        def ask(question):
            response = viewer.post(widget + "/messages", json={"question": question})
            response.raise_for_status()
            return response.json()

        if mixed:
            question = (
                "Which appointment slots on 2026-12-14 and when does the reception desk open?"
            )
            assert ask(question)["kind"] == "clarify"
            assert ask(question)["kind"] == "abstain"
            assert ask(question)["kind"] == "clarify"
            assert not reads
            for count in (1, 2, 3):
                reply = ask(question)
                assert reply["kind"] == "combined"
                assert "09:15" in reply["answer"] and "eight" in reply["answer"]
                assert set(reply["citations"]) == {
                    "calendar_availability",
                    "Administrative appointment desk",
                    clinic,
                    clinic + "/hours",
                }
                assert len(reads) == count
                assert "also_cite" not in reads[-1]
            rejected = viewer.post(widget + "/messages", json={"question": question})
            assert rejected.is_error and len(reads) == 3
            assert "also_cite" not in str(packets[-1]["request_history"])
            return

        first = ask("Which appointment slots are available on 2026-12-14?")
        assert first["kind"] == "live" and all(
            v in first["answer"] for v in ("09:15", "14:30", "tentative", "confirmed")
        )
        assert first["parts"] == [
            {
                "kind": "live",
                "text": first["answer"],
                "citations": ["calendar_availability", "Administrative appointment desk", clinic],
            }
        ]
        if not standalone:
            assert len(reads) == 1
            with workspace.connect() as db:
                receipts = [
                    r["receipt"]
                    for r in db.execute("SELECT receipt FROM bm_inference ORDER BY created_at")
                ]
                assert (
                    db.execute("SELECT sum(attempts) AS n FROM bm_model_budget").fetchone()["n"]
                    == 6
                )
            assert [r["attempt"] for r in receipts] == [1, 2] * 3
            assert [r.get("http_status") for r in receipts] == [503, None] * 3
            assert all(r["outcome"] == "response" for r in receipts[1::2])
            assert "sensitive failure" not in str(receipts)
        if outage:
            assert len(reads) == 2 and reads[0] == reads[1]
            failed = viewer.post(widget + "/messages", json={"question": "And 2026-12-15?"})
            assert failed.status_code == 503 and "live data source" in failed.json()["detail"]
            assert "private diagnostics" not in failed.text and "09:15" not in failed.text
            assert len(reads) == 4 and reads[2] == reads[3]
            with workspace.connect() as db:
                receipts = [
                    row["receipt"]
                    for row in db.execute(
                        "SELECT receipt FROM bm_inference WHERE receipt->>'stage'='chat' ORDER BY created_at"
                    )
                ]
            assert len(receipts) == 2
            assert receipts[0]["read_attempts"] == ["timeout", "received"]
            assert receipts[1]["outcome"] == "read_failed"
            assert receipts[1]["read_attempts"] == ["timeout", "timeout"]
            assert "private diagnostics" not in str(receipts)
            unrelated = ask("Compose a sonnet about dragons")
            assert unrelated["kind"] == "abstain" and not unrelated["citations"]
            assert len(reads) == 4
            return
        if standalone:
            assert not packets[-1]["evidence"]
            focused = ask("Only the start times for 2026-12-14")
            assert focused["kind"] == "live" and "09:15" in focused["answer"]
            assert "tentative" not in str(focused) and "confirmed" not in str(focused)
            assert "answer_fields" not in reads[-1]
            assert packets[-1]["request_history"][-1]["read"]["fields"] == [
                "slots[].start",
                "slots[].status",
            ]
            assert "09:15" not in str(packets[-1]["request_history"])
            before_decline = len(reads)
            invalid = ask("Show all slots for 2026-12-14")
            assert invalid["kind"] == "clarify" and not invalid["citations"]
            assert len(reads) == before_decline
            # Exercise the separate clarification sequence as a fresh viewer.
            token = post(widget + "/sessions", {})["token"]
            viewer.headers["Authorization"] = "Bearer " + token
            declined = ask("Why is the sky blue?")
            assert declined["kind"] == "abstain" and "read-only" in declined["answer"]
            assert not declined["citations"] and len(reads) == before_decline
            assert packets[-1]["bot_profile"] == {"tasks": ["List appointment slots"]}
            assert "passages" not in packets[-1]
            assert ask("Show appointment slots")["kind"] == "clarify"
            # The model repeats the pending question after the topic was lost.
            assert ask("Who invented calculus?")["kind"] == "abstain"
            assert packets[-1]["matched_business_terms"] == []
            assert ask("Show appointment slots")["kind"] == "clarify"
            assert ask("How tall are giraffes?")["kind"] == "abstain"
            assert len(reads) == before_decline
            return
        with sqlite3.connect(tmp_path / "appointments.db") as db:
            db.execute("UPDATE availability SET start='11:25' WHERE day='2026-12-15'")
        second = ask("And 2026-12-15?")
        assert packets[-1]["request_history"][-1]["read"]["arguments"] == {"day": "2026-12-14"}
        assert (
            second["kind"] == "live"
            and "11:25" in second["answer"]
            and "09:15" not in second["answer"]
        )
        assert (
            "calendar_availability" in first["citations"]
            and "calendar_availability" in second["citations"]
        )
        assert "11:25" in ask("Repeat it")["answer"]
        before_ambiguous = len(reads)
        assert before_ambiguous > 0
        assert ask("Use one of those")["kind"] == "clarify"
        assert len(reads) == before_ambiguous

        hours = ask("When does the reception desk open on weekdays?")
        assert "eight" in hours["answer"] and hours["citations"] == [clinic + "/hours"]
        assert hours["parts"] == [
            {"kind": "knowledge", "text": hours["answer"], "citations": [clinic + "/hours"]}
        ]
        assert "read" in packets[-1]["request_history"][0]
        assert "await confirmation" in ask("What are tentative slots?")["answer"]
        # The same publication is visible to a fresh viewer, with an independent ADK history.
        fresh = urlsplit(owner.get(path).json()["host_url"])
        new_token = viewer.post(
            widget + "/sessions", json={"invite": parse_qs(fresh.fragment)["bm-invite"][0]}
        ).json()["token"]
        viewer.headers["Authorization"] = "Bearer " + new_token
        assert ask("Show appointment slots")["kind"] == "clarify"
        assert packets[-1]["request_history"] == []
        fake_quote = True
        rejected = viewer.post(widget + "/messages", json={"question": "When does the desk open?"})
        assert rejected.is_error and not {"answer", "parts", "citations"}.intersection(
            rejected.json()
        )
        viewer.headers["Authorization"] = "Bearer " + token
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
        assert len(packets) == calls == 10
        serialized = repr([first, second, packets, events])
        assert "fixture-private" not in serialized and "internal_note" not in serialized
        assert "11:25" not in repr([packets, events])


def test_redaction_retains_restricted_action_without_disclosing_unrecognized_terms():
    from botmerge.runtime import _SYNTAX

    terms, _ = permitted_terms("Cancel my confidentialwidget request", _SYNTAX, {})
    assert terms == ["cancel", "my", "request"]
