"""Isolated ADK compatibility gate. Use --live only with the dedicated demo project."""

import argparse
import asyncio
import json
import logging
import secrets
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pgserver
from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.models import Gemini as AdkGemini
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
from google.adk.workflow import START, Workflow
from google.genai import types

from botmerge.discovery import approve, discover, read_verified_fixture
from botmerge.inference import PROMPTS, Gemini, Profile
from botmerge.mcp_runtime import app_for
from botmerge.policy import Denied, Registry, Scope
from botmerge.transport import Origin, fetch
from demo.run import endpoint
from fixtures.commerce.business import PUBLIC_READS, seed, serve

MODEL = "gemini-3.5-flash-lite"


async def check(directory, stack, report, live, stage, typed):
    pg = pgserver.get_server(directory / "pg")
    stack.callback(pg.cleanup)
    registry = Registry(pg.get_uri())
    registry.initialize()
    scope = Scope(uuid4(), uuid4())
    registry.create(scope)
    token = "Bearer " + secrets.token_urlsafe()
    marker = 71826493  # synthetic result, used to detect persistence before release
    db = directory / "fixture.db"
    seed(db, marker)
    proof = secrets.token_urlsafe().encode()
    requests: list[str] = []
    origin = Origin(stack.enter_context(serve(db, "catalog", proof, requests)), True)
    page = read_verified_fixture(origin, proof)
    spec = json.loads(fetch(origin, "/openapi.json", "application/json"))
    available = discover(page, "catalog", spec)
    candidate = next(p for p in available if p.path in PUBLIC_READS["catalog"])
    assert candidate.manifest is not None
    tool_name = candidate.manifest["name"]
    grant = approve(
        registry,
        scope,
        candidate,
        sorted(PUBLIC_READS["catalog"][candidate.path]),
        read_only_public_attestation=True,
    )
    url = stack.enter_context(
        endpoint(app_for(registry, {token: scope}, {(scope, "catalog"): origin}))
    )
    store = DatabaseSessionService(
        db_url=pg.get_uri().replace("postgresql:", "postgresql+psycopg:")
    )
    provider = Gemini() if live else None
    if provider:
        stack.callback(provider.close)
    model = AdkGemini(
        model=MODEL, client=provider.client if provider else None, use_interactions_api=False
    )
    receipts = report["requests"]
    phases = {}
    findings = []
    report["live"] = live

    def guard(value):
        if token in value or str(marker) in value:
            raise ValueError("Private sentinel reached the model or session")

    def before(callback_context, llm_request):
        phase = callback_context.agent_name
        guard(str(llm_request.contents))
        if phase in phases:
            raise ValueError("Duplicate model request")
        phases[phase] = perf_counter()
        if live:
            receipts.append({"stage": phase, "outcome": "attempted"})
            return None
        if phase == "chat":
            part = types.Part.from_function_call(name=tool_name, args={})
        else:
            part = types.Part.from_text(
                text=json.dumps(
                    {
                        "journeys": [
                            {"task": "Find products", "passage": 0, "quote": "catalog products"}
                        ],
                        "gaps": [],
                    }
                )
            )
        return LlmResponse(content=types.Content(role="model", parts=[part]))

    def after(callback_context, llm_response):
        if live:
            usage = llm_response.usage_metadata
            receipts[-1].update(
                outcome="response",
                latency_ms=round((perf_counter() - phases[callback_context.agent_name]) * 1000),
                tokens=usage.total_token_count if usage else None,
            )

    def redact(tool, args, tool_context, tool_response):
        value = tool_response["structuredContent"]
        if value != {"grant": str(grant), "data": {"products": marker}}:
            raise ValueError("Unexpected MCP projection")
        # Only the platform's final writer can disclose the actual values.
        findings.append(value)
        tool_context.actions.skip_summarization = True
        return {"completed": True}

    toolset = McpToolset(
        connection_params=StreamableHTTPConnectionParams(url=url),
        header_provider=lambda context: {"Authorization": token},
    )
    config = types.GenerateContentConfig(
        max_output_tokens=640,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    profile_agent = LlmAgent(
        name="onboard",
        model=model,
        instruction=(PROMPTS / "profile.txt").read_text(),
        output_schema=Profile if typed else None,
        output_key="profile",
        generate_content_config=config
        if typed
        else config.model_copy(
            update={
                "response_mime_type": "application/json",
                "response_json_schema": Profile.model_json_schema(),
            }
        ),
        before_model_callback=before,
        after_model_callback=after,
    )
    workflow = Workflow(name="onboarding", edges=[(START, profile_agent)])
    runtime = LlmAgent(
        name="chat",
        model=model,
        instruction="For a live count, use the available read tool once.",
        tools=[toolset],
        generate_content_config=config,
        before_model_callback=before,
        after_model_callback=after,
        after_tool_callback=redact,
    )

    async def invoke(agent, user, question):
        runner = Runner(app_name="compat", agent=agent, session_service=store)
        session = await store.create_session(app_name="compat", user_id=user)
        try:
            async for event in runner.run_async(
                user_id=user,
                session_id=session.id,
                new_message=types.Content(role="user", parts=[types.Part.from_text(text=question)]),
                run_config=RunConfig(max_llm_calls=1),
            ):
                guard(event.model_dump_json())
            saved = await store.get_session(app_name="compat", user_id=user, session_id=session.id)
            assert saved is not None
            guard(saved.model_dump_json())
            assert (
                await store.get_session(app_name="compat", user_id="another", session_id=session.id)
                is None
            )
            return saved
        finally:
            await runner.close()

    for phase in ("onboarding", "runtime"):
        if stage not in ("both", phase):
            continue
        try:
            if phase == "onboarding":
                saved = await invoke(workflow, "owner", json.dumps({"passages": page.passages}))
                raw = saved.state["profile"]
                result = (
                    Profile.model_validate_json(raw)
                    if isinstance(raw, str)
                    else Profile.model_validate(raw)
                )
                assert all(j.quote in page.passages[j.passage] for j in result.journeys)
            else:
                await invoke(runtime, "viewer", "How many catalog products are there now?")
                assert len(findings) == 1 and requests.count("GET " + candidate.path) == 1
                registry.revoke(scope, grant)
                try:
                    registry.admit(scope, grant, lambda: None)
                except Denied:
                    report["stale_release"] = "denied"
                else:
                    raise AssertionError("Stale release accepted")
            report[phase] = "passed"
        except Exception as exc:  # noqa: BLE001 -- diagnostic must redact SDK errors
            # Only names/line numbers for diagnostics; never raw request or exception data.
            import traceback

            hints = [
                k
                for k in (
                    "additionalProperties",
                    "additional_properties",
                    "Unknown name",
                    "response_schema",
                    "INVALID_ARGUMENT",
                    "schema",
                    "API key",
                    "function calling",
                    "min_length",
                    "minLength",
                    "system instruction",
                )
                if k.casefold() in str(exc).casefold()
            ]

            report[phase] = {
                "error": type(exc).__name__,
                "indicators": hints,
                "at": [
                    f"{Path(x.filename).name}:{x.lineno}"
                    for x in traceback.extract_tb(exc.__traceback__)[-4:]
                ],
            }
            if live and receipts and receipts[-1]["outcome"] == "attempted":
                receipts[-1].update(
                    latency_ms=round((perf_counter() - phases[receipts[-1]["stage"]]) * 1000),
                    status=getattr(exc, "code", None),
                )
    await store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--stage", choices=("both", "onboarding", "runtime"), default="both")
    parser.add_argument("--typed-schema", action="store_true")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    report: dict = {"requests": []}
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-adk-") as tmp, ExitStack() as stack:
        asyncio.run(check(Path(tmp), stack, report, args.live, args.stage, args.typed_schema))
    print(json.dumps(report, indent=2))
    return int(any(report[k] != "passed" for k in ("onboarding", "runtime") if k in report))


if __name__ == "__main__":
    raise SystemExit(main())
