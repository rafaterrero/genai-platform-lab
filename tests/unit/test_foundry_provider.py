"""Offline tests for the Azure OpenAI inference adapter."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest

from genai_platform.config import Settings
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    InferenceRequestError,
    InferenceUnavailableError,
)
from genai_platform.domain.inference import (
    InferenceMessage,
    InferenceRequest,
)
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.foundry import FoundryProvider


def settings(**overrides):
    values = {
        "inference_provider": "foundry",
        "inference_base_url": "https://synthetic.openai.azure.com",
        "inference_model": "retail-cloud",
        "inference_model_id": "gpt-5.4-mini",
        "inference_model_revision": "2026-03-17",
        "inference_deployment_version": "synthetic-v1",
        "inference_supports_seed": False,
        "generation_use_seed": False,
        "cache_deployment_reuse_authorized": False,
        "inference_disable_thinking": True,
    }

    return Settings(**(values | overrides), _env_file=None)


def request():
    return InferenceRequest(
        messages=(InferenceMessage(role="user", content="Synthetic product"),),
        temperature=0,
        max_tokens=128,
        seed=None,
    )


def completion():
    return {
        "model": "gpt-5.4-mini-2026-03-17",
        "choices": [
            {
                "message": {"content": " Synthetic description. "},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 40,
            "completion_tokens": 12,
        },
    }


async def test_foundry_generation():
    token = AsyncMock(return_value="synthetic-token")

    async def handler(req):
        assert req.url.path == "/openai/v1/chat/completions"
        assert req.headers["authorization"] == "Bearer synthetic-token"

        payload = json.loads(req.content)

        assert payload["model"] == "retail-cloud"
        assert payload["max_completion_tokens"] == 128
        assert payload["reasoning_effort"] == "none"
        assert payload["temperature"] == 0
        assert payload["store"] is False
        assert "seed" not in payload
        assert "max_tokens" not in payload
        assert "chat_template_kwargs" not in payload
        assert "synthetic-token" not in req.content.decode()

        return httpx.Response(200, json=completion())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = create_inference_provider(
            client,
            settings(),
            token_provider=token,
        )

        assert isinstance(provider, FoundryProvider)

        prepared = provider.prepare(request())
        token.assert_not_awaited()

        result = await provider.execute(prepared)

        assert result.content == "Synthetic description."
        assert result.outcome == CompletionOutcome.COMPLETED
        assert result.input_tokens == 40
        assert result.output_tokens == 12

        assert result.generation_fingerprint == prepared.generation_fingerprint


async def test_foundry_health_without_inference():
    async def handler(req):
        assert req.method == "GET"
        assert req.url.path == "/openai/v1/models"

        return httpx.Response(
            200,
            json={"data": [{"id": "gpt-5.4-mini"}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = FoundryProvider(
            client,
            settings(),
            AsyncMock(return_value="synthetic-token"),
        )

        assert await provider.health()


@pytest.mark.parametrize("status", [401, 403])
async def test_foundry_authentication_rejection(status):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(status))
    ) as client:
        provider = FoundryProvider(
            client,
            settings(),
            AsyncMock(return_value="synthetic-token"),
        )

        with pytest.raises(InferenceUnavailableError):
            await provider.generate(request())


async def test_foundry_requires_token_provider():
    async with httpx.AsyncClient() as client:
        with pytest.raises(ValueError):
            create_inference_provider(client, settings())


async def test_foundry_rejects_foreign_preparation():
    async with httpx.AsyncClient() as client:
        a = FoundryProvider(client, settings(), AsyncMock())
        b = FoundryProvider(client, settings(), AsyncMock())

        with pytest.raises(InferenceRequestError):
            await b.execute(a.prepare(request()))


@pytest.mark.parametrize(
    "url",
    [
        "http://synthetic.openai.azure.com",
        "https://example.com",
        "https://synthetic.openai.azure.com:444",
        f"https://user{chr(64)}synthetic.openai.azure.com",
        "https://synthetic.openai.azure.com/unexpected",
        "https://synthetic.openai.azure.com/?test=1",
        "https://synthetic.openai.azure.com/#fragment",
    ],
)
async def test_foundry_endpoint_validation(url):
    async with httpx.AsyncClient() as client:
        with pytest.raises(ValueError):
            FoundryProvider(
                client,
                settings(inference_base_url=url),
                AsyncMock(),
            )


@pytest.mark.parametrize(
    "overrides",
    [
        {"inference_supports_seed": True},
        {"generation_use_seed": True},
        {"cache_deployment_reuse_authorized": True},
        {"inference_disable_thinking": False},
        {"inference_model_revision": None},
        {"inference_deployment_version": None},
    ],
)
async def test_foundry_profile_validation(overrides):
    async with httpx.AsyncClient() as client:
        with pytest.raises(ValueError):
            FoundryProvider(client, settings(**overrides), AsyncMock())


async def test_foundry_incompatible_request():
    from dataclasses import replace

    async with httpx.AsyncClient() as client:
        provider = FoundryProvider(client, settings(), AsyncMock())

        with pytest.raises(InferenceRequestError):
            provider.prepare(replace(request(), seed=42))


@pytest.mark.parametrize(
    ("reason", "refusal", "expected"),
    [
        ("length", None, CompletionOutcome.TOKEN_LIMIT),
        ("content_filter", None, CompletionOutcome.FILTERED),
        ("tool_calls", None, CompletionOutcome.TOOL_CALL),
        ("unknown", None, CompletionOutcome.UNKNOWN),
        ("stop", "Synthetic refusal", CompletionOutcome.FILTERED),
    ],
)
async def test_foundry_completion_outcomes(reason, refusal, expected):
    body = completion()
    body["choices"][0]["finish_reason"] = reason
    body["choices"][0]["message"] = {
        "content": None,
        "refusal": refusal,
    }

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=body))
    ) as client:
        provider = FoundryProvider(
            client, settings(), AsyncMock(return_value="synthetic-token")
        )

        result = await provider.generate(request())

        assert result.outcome == expected
        assert result.content == ""


@pytest.mark.parametrize(
    "mode",
    ["invalid_json", "wrong_model", "empty_content", "invalid_usage"],
)
async def test_foundry_invalid_response(mode):
    from genai_platform.domain.exceptions import InferenceResponseError

    body = completion()

    if mode == "wrong_model":
        body["model"] = "unexpected-model"
    elif mode == "empty_content":
        body["choices"][0]["message"]["content"] = " "
    elif mode == "invalid_usage":
        body["usage"]["prompt_tokens"] = -1

    response = (
        httpx.Response(200, content=b"invalid JSON")
        if mode == "invalid_json"
        else httpx.Response(200, json=body)
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: response)
    ) as client:
        provider = FoundryProvider(
            client, settings(), AsyncMock(return_value="synthetic-token")
        )

        with pytest.raises(InferenceResponseError):
            await provider.generate(request())


@pytest.mark.parametrize("timeout", [True, False])
async def test_foundry_transport_failure(timeout):
    from genai_platform.domain.exceptions import InferenceTimeoutError

    async def handler(req):
        if timeout:
            raise httpx.ReadTimeout("Synthetic timeout")
        raise httpx.ConnectError("Synthetic connection error")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = FoundryProvider(
            client, settings(), AsyncMock(return_value="synthetic-token")
        )

        expected = InferenceTimeoutError if timeout else InferenceUnavailableError

        with pytest.raises(expected):
            await provider.generate(request())

        assert not await provider.health()


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (403, {}, False),
        (200, {"unexpected": True}, False),
        (200, {"data": []}, False),
        (200, {"data": [{"id": "unexpected"}]}, False),
        (200, {"data": [{"id": "retail-cloud"}]}, True),
    ],
)
async def test_foundry_catalog_validation(status, body, expected):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(status, json=body))
    ) as client:
        provider = FoundryProvider(
            client, settings(), AsyncMock(return_value="synthetic-token")
        )

        assert await provider.health() is expected


async def test_foundry_missing_token():
    async with httpx.AsyncClient() as client:
        provider = FoundryProvider(client, settings(), AsyncMock(return_value=""))

        with pytest.raises(InferenceUnavailableError):
            await provider.generate(request())

        assert not await provider.health()


def test_foundry_application_lifecycle(monkeypatch):
    from fastapi.testclient import TestClient

    from genai_platform.main import create_app

    token_provider = AsyncMock()

    monkeypatch.setattr(
        "genai_platform.main.create_foundry_token_provider",
        lambda config: token_provider,
    )

    app = create_app(settings=settings())

    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert isinstance(app.state.inference_provider, FoundryProvider)

    token_provider.close.assert_awaited_once()
