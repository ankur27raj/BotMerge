"""Native ADK workflows with fixed provider settings and bounded, redacted tool results."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from time import perf_counter

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.models import Gemini as AdkModel
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.telemetry.context import ContentCapturingMode, TelemetryConfig
from google.adk.workflow import START, Workflow
from google.genai import types
from google.genai.errors import ServerError
from pydantic import PrivateAttr

from .inference import PROMPTS, Gemini, generation_schema
from .policy import Denied
from .transport import LiveReadError


def configure_agent_logging():
    # Native graph exceptions can include provider bodies. BotMerge records safe receipts.
    for library in ("google_adk", "google.adk", "google_genai", "google.genai"):
        logger = logging.getLogger(library)
        logger.setLevel(logging.CRITICAL + 1)
        logger.addHandler(logging.NullHandler())
        logger.propagate = False


class _WorkspaceModel(AdkModel):
    """Retry only the provider boundary, never an ADK turn or tool execution."""

    _retry: Callable[[ServerError], Awaitable[bool]] | None = PrivateAttr(default=None)

    async def generate_content_async(self, llm_request, stream=False):
        delivered = False
        started = perf_counter()
        try:
            async for response in super().generate_content_async(llm_request, stream=stream):
                delivered = True
                yield response
        except ServerError as error:
            headers = getattr(error.response, "headers", {})
            if (
                delivered
                or stream
                or self._retry is None
                or error.code not in {502, 503, 504}
                or any(k.lower() == "retry-after" for k in headers)
                or perf_counter() - started >= 5
                or not await self._retry(error)
            ):
                raise
            # The non-streaming transport returns one response. End the
            # timeout before passing control back to ADK for tool execution.
            async with aclosing(super().generate_content_async(llm_request, stream=False)) as retry:
                async with asyncio.timeout(max(0, 20 - (perf_counter() - started))):
                    response = await anext(retry)
                yield response


class AdkGeneration(Gemini):
    # Direct probes and CLI checks have their own attempt ceilings.
    reserve_retry: Callable[[], bool] | None = None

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
        after_model=None,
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
            config.response_json_schema = generation_schema(name, schema, payload)

        async def retry(error):
            nonlocal receipt, start
            if self.attempts != 1 or self.reserve_retry is None:
                return False
            receipt.update(
                error_type=type(error).__name__,
                http_status=error.code,
                latency_ms=round((perf_counter() - start) * 1000),
            )
            await asyncio.sleep(1.5)
            if not await asyncio.to_thread(self.reserve_retry):
                receipt["retry_blocked"] = True
                return False
            self.attempts += 1
            receipt = {
                "model": model,
                "stage": name,
                "attempt": 2,
                "usage": None,
                "outcome": "provider_error",
                "backoff_ms": 1500,
            }
            self.usage.append(receipt)
            start = perf_counter()
            return True

        provider = _WorkspaceModel(model=model, client=self.client, use_interactions_api=False)
        provider._retry = retry
        agent = LlmAgent(
            name=name,
            model=provider,
            instruction=instruction,
            include_contents="none",
            tools=list(tools),
            generate_content_config=config,
            before_tool_callback=before_tool,
            before_model_callback=before_model,
            after_model_callback=after_model,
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
        except Exception as exc:
            receipt["error_type"] = type(exc).__name__
            if isinstance(exc, LiveReadError):
                receipt.update(outcome="read_failed", category="upstream_read")
                raise
            if isinstance(exc, Denied):
                receipt["category"] = {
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


def read_sources(jobs, checkpoint):
    """Run independent, non-generative ADK nodes and join only completion receipts."""
    from concurrent.futures import ThreadPoolExecutor

    from google.adk.workflow import FunctionNode, JoinNode

    if not jobs:
        return
    errors = {}

    def reader(name, operation):
        async def run():
            try:
                data = await asyncio.to_thread(operation)
                await asyncio.to_thread(checkpoint, name, data)
            except Exception as error:  # noqa: BLE001 -- finish independent siblings before retry
                errors[name] = error
                return "failed"
            return "complete"

        return FunctionNode(name=name, func=run)

    async def run_graph():
        joined = JoinNode(name="sources_ready")
        root = Workflow(
            name="source_intake",
            edges=[(START, reader(name, job), joined) for name, job in jobs.items()],
            max_concurrency=3,
        )
        store = InMemorySessionService()
        session = await store.create_session(app_name="botmerge", user_id="worker")
        runner = Runner(app_name="botmerge", agent=root, session_service=store)  # type: ignore[arg-type]
        try:
            async for _ in runner.run_async(
                user_id="worker",
                session_id=session.id,
                new_message=types.Content(
                    role="user", parts=[types.Part.from_text(text="collect")]
                ),
            ):
                pass
        finally:
            await runner.close()
        for name in jobs:
            if name in errors:
                raise errors[name]

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(run_graph())
    else:
        # Synchronous worker invoked by an async host.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(asyncio.run, run_graph()).result()
