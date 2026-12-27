"""Scripted provider errors before and after a model response."""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from google.adk.models import Gemini
from google.genai.errors import ClientError, ServerError

from botmerge.orchestration import _WorkspaceModel


@pytest.mark.parametrize(
    ("code", "delivered", "header", "budget", "attempts"),
    [
        (503, False, False, True, 2),
        (502, False, False, False, 1),
        (504, False, True, True, 1),
        (503, True, False, True, 1),
        (400, False, False, True, 1),
        (401, False, False, True, 1),
        (403, False, False, True, 1),
        (429, False, False, True, 1),
    ],
)
def test_provider_retry_boundary(monkeypatch, code, delivered, header, budget, attempts):
    calls = []
    error = ServerError if code >= 500 else ClientError

    async def fail(self, request, stream=False):
        calls.append(request)
        if delivered:
            yield "partial"
        raise error(
            code,
            {"message": "private"},
            response=httpx.Response(code, headers={"Retry-After": "10"} if header else {}),
        )

    monkeypatch.setattr(Gemini, "generate_content_async", fail)
    model = _WorkspaceModel(model="test")
    model._retry = AsyncMock(return_value=budget)

    async def run():
        with pytest.raises(error):
            async for _ in model.generate_content_async("request"):
                pass

    asyncio.run(run())
    assert calls == ["request"] * attempts
    assert model._retry.await_count == int(attempts == 2 or not budget)
