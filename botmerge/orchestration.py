"""Native ADK workflows with fixed provider settings and bounded, redacted tool results."""

import asyncio
import json
import logging
from time import perf_counter

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.models import Gemini as AdkModel
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.telemetry.context import ContentCapturingMode, TelemetryConfig
from google.adk.workflow import START, Workflow
from google.genai import types

from .inference import PROMPTS, Gemini
from .policy import Denied


def configure_agent_logging():
    # Native graph exceptions can include provider bodies. BotMerge records safe receipts.
    for library in ("google_adk", "google.adk", "google_genai", "google.genai"):
        logger = logging.getLogger(library)
        logger.setLevel(logging.CRITICAL + 1)
        logger.addHandler(logging.NullHandler())
        logger.propagate = False


class AdkGeneration(Gemini):
    async def run(
        self,
        name,
        payload,
        instruction,
        *,
        schema=None,
        tools=(),
        after_tool=None,
        before_tool=None,
        before_model=None,
        after_agent=None,
        conversation=None,
    ):
        # Durable bot state and publications live in PostgreSQL. Turn state is disposable.
        if self.attempts or len(json.dumps(payload)) > 24000:
            raise ValueError("Inference budget exceeded")
        self.attempts += 1
        model = self.mapping_model if name == "mapping" else self.model
        receipt = {
            "model": model,
            "stage": name,
            "attempt": 1,
            "usage": None,
            "outcome": "provider_error",
        }
        self.usage.append(receipt)
        start = perf_counter()
        config = types.GenerateContentConfig(
            max_output_tokens=1536,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        if schema:
            config.response_mime_type = "application/json"
            wire_schema = schema.model_json_schema()
            if name == "mapping":
                # One result per input operation. Giving Gemini the exact upper bound
                # avoids expanding the decoder to the global 32-operation ceiling.
                wire_schema["properties"]["operations"]["maxItems"] = len(payload["operations"])
            config.response_json_schema = wire_schema
        agent = LlmAgent(
            name=name,
            model=AdkModel(model=model, client=self.client, use_interactions_api=False),
            instruction=instruction,
            include_contents="none",
            tools=list(tools),
            generate_content_config=config,
            before_tool_callback=before_tool,
            before_model_callback=before_model,
            after_agent_callback=after_agent,
            after_tool_callback=after_tool,
        )
        root = Workflow(name="onboarding", edges=[(START, agent)]) if schema else agent
        if conversation:
            store, user_id, session_id = conversation
            session = await store.get_session(
                app_name="botmerge", user_id=user_id, session_id=session_id
            )
            if session is None:
                session = await store.create_session(
                    app_name="botmerge", user_id=user_id, session_id=session_id
                )
        else:
            store = InMemorySessionService()
            user_id = "invocation"
            session = await store.create_session(app_name="botmerge", user_id=user_id)
        runner = Runner(app_name="botmerge", agent=root, session_service=store)  # type: ignore[arg-type]  # ADK accepts graph roots at runtime
        output = ""
        try:
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session.id,
                new_message=types.Content(
                    role="user", parts=[types.Part.from_text(text=json.dumps(payload))]
                ),
                run_config=RunConfig(
                    max_llm_calls=1,
                    telemetry=TelemetryConfig(
                        capture_message_content=ContentCapturingMode.NO_CONTENT,
                        adk_experimental_telemetry_opt_in=False,
                        experimental_features_opt_in=frozenset(),
                    ),
                ),
            ):
                if event.usage_metadata:
                    receipt["usage"] = event.usage_metadata.model_dump(exclude_none=True)
                if event.author == name and event.content:
                    for part in event.content.parts or []:
                        if part.text and not part.thought:
                            output = part.text
            if schema:
                receipt["outcome"] = "invalid_structured_output"
                value = schema.model_validate_json(output)
            else:
                value = None
            receipt["outcome"] = "response"
            return value
        except Exception as exc:  # noqa: BLE001 -- provider and tool details stay private
            receipt["error_type"] = type(exc).__name__
            if isinstance(exc, Denied):
                receipt["category"] = {
                    "Read unavailable": "upstream_read",
                    "API authorization denied": "upstream_denial",
                    "Argument was not supplied by the visitor": "argument_evidence",
                    "Unknown parameter": "unknown_parameter",
                    "Turn limit reached": "turn_limit",
                    "Unknown evidence": "citation",
                    "Grant changed": "grant_change",
                }.get(str(exc), "permission_denied")
            if "too many states" in str(exc).lower():
                receipt["category"] = "schema_complexity"
            code = getattr(exc, "code", None)
            if isinstance(code, int):
                receipt["http_status"] = code
            if isinstance(exc, Denied) and str(exc) == "API authorization denied":
                receipt["outcome"] = "access_denied"
                raise Denied("Access denied") from None
            raise ValueError("Agent invocation unavailable") from None
        finally:
            receipt["latency_ms"] = round((perf_counter() - start) * 1000)
            # A runner owns native toolsets on close; shared runtime sessions are managed by the app.
            if not tools:
                await runner.close()
            await self.client.aio.aclose()

    def generate(self, stage, payload, schema):
        return asyncio.run(
            self.run(stage, payload, (PROMPTS / f"{stage}.txt").read_text(), schema=schema)
        )
