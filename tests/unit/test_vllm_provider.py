"""Unit tests for the asynchronous vLLM provider."""

import json

import httpx
import pytest

from genai_platform.config import Settings
from genai_platform.domain.exceptions import (
    InferenceRateLimitError,
    InferenceRequestError,
    InferenceResponseError,
    InferenceTimeoutError,
    InferenceUnavailableError,
)
from genai_platform.domain.inference import (
    InferenceMessage,
    InferenceRequest,
)
from genai_platform.infrastructure.inference.vllm import VLLMProvider


@pytest.fixture
def settings():
    return Settings(_env_file=None)


@pytest.fixture
def inference_request():
    return InferenceRequest(
        messages=(
            InferenceMessage(
                role="system",
                content="Generate accurate product descriptions.",
            ),
            InferenceMessage(
                role="user",
                content="Describe a sterling silver bracelet.",
            ),
        ),
        max_tokens=150,
    )


def valid_completion():
    return {
        "model": "retail-description-model",
        "choices": [
            {
                "message": {"content": "An elegant sterling silver bracelet."},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 40,
            "completion_tokens": 12,
        },
    }


async def test_successful_generation(
    settings,
    inference_request,
):
    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/v1/chat/completions"

        payload = json.loads(request.content)

        assert payload["model"] == settings.inference_model
        assert payload["max_tokens"] == 150
        assert payload["stream"] is False
        assert payload["chat_template_kwargs"] == {
            "enable_thinking": False,
        }

        return httpx.Response(
            200,
            json=valid_completion(),
        )

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        result = await provider.generate(inference_request)

    assert result.content == ("An elegant sterling silver bracelet.")
    assert result.model == settings.inference_model_id
    assert result.finish_reason == "stop"
    assert result.input_tokens == 40
    assert result.output_tokens == 12
    assert result.latency_ms >= 0


async def test_thinking_configuration_disabled(
    settings,
    inference_request,
):
    settings.inference_disable_thinking = False

    def handler(request):
        payload = json.loads(request.content)

        assert "chat_template_kwargs" not in payload

        return httpx.Response(
            200,
            json=valid_completion(),
        )

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        await provider.generate(inference_request)


@pytest.mark.parametrize(
    ("status_code", "expected_error"),
    [
        (400, InferenceRequestError),
        (401, InferenceRequestError),
        (403, InferenceRequestError),
        (404, InferenceRequestError),
        (429, InferenceRateLimitError),
        (500, InferenceUnavailableError),
        (503, InferenceUnavailableError),
        (302, InferenceResponseError),
    ],
)
async def test_http_error_mapping(
    settings,
    inference_request,
    status_code,
    expected_error,
):
    def handler(request):
        return httpx.Response(
            status_code,
            json={"error": "Synthetic upstream error"},
        )

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        with pytest.raises(expected_error):
            await provider.generate(inference_request)


@pytest.mark.parametrize(
    ("transport_error", "expected_error"),
    [
        (httpx.ReadTimeout, InferenceTimeoutError),
        (httpx.ConnectTimeout, InferenceTimeoutError),
        (httpx.PoolTimeout, InferenceTimeoutError),
        (httpx.ConnectError, InferenceUnavailableError),
    ],
)
async def test_transport_error_mapping(
    settings,
    inference_request,
    transport_error,
    expected_error,
):
    def handler(request):
        raise transport_error(
            "Synthetic transport failure",
            request=request,
        )

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        with pytest.raises(expected_error):
            await provider.generate(inference_request)


@pytest.mark.parametrize(
    "body",
    [
        b"invalid json",
        b"{}",
        b'{"model":"test","choices":[]}',
        b'{"model":"test","choices":[{}]}',
    ],
)
async def test_invalid_upstream_response(
    settings,
    inference_request,
    body,
):
    def handler(request):
        return httpx.Response(200, content=body)

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        with pytest.raises(InferenceResponseError):
            await provider.generate(inference_request)


async def test_empty_generated_content(
    settings,
    inference_request,
):
    completion = valid_completion()
    completion["choices"][0]["message"]["content"] = "   "

    def handler(request):
        return httpx.Response(200, json=completion)

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        with pytest.raises(InferenceResponseError):
            await provider.generate(inference_request)


async def test_missing_usage(
    settings,
    inference_request,
):
    completion = valid_completion()
    del completion["usage"]

    def handler(request):
        return httpx.Response(200, json=completion)

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        result = await provider.generate(inference_request)

    assert result.input_tokens is None
    assert result.output_tokens is None


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [(200, True), (503, False), (404, False)],
)
async def test_provider_health(
    settings,
    status_code,
    expected,
):
    def handler(request):
        assert request.url.path == "/health"

        return httpx.Response(status_code)

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        assert await provider.health() is expected


async def test_provider_health_connection_failure(settings):
    def handler(request):
        raise httpx.ConnectError(
            "Synthetic connection failure",
            request=request,
        )

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        assert await provider.health() is False
