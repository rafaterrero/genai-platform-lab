"""Validate the independent Ollama inference adapter."""

import json
from dataclasses import replace

import httpx
import pytest

from genai_platform.config import Settings
from genai_platform.domain.cache_identity import CacheContext, build_cache_key
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    InferenceRateLimitError,
    InferenceRequestError,
    InferenceResponseError,
    InferenceTimeoutError,
    InferenceUnavailableError,
)
from genai_platform.domain.inference import InferenceMessage, InferenceRequest
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.ollama import OllamaProvider

MODEL = "qwen2.5:1.5b"
REVISION = "a" * 64


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        inference_provider="ollama",
        inference_model=MODEL,
        inference_model_id="Qwen/Qwen2.5-1.5B-Instruct",
        inference_model_revision=REVISION,
        inference_deployment_version="cpu-test-v1",
    )


@pytest.fixture
def inference_request():
    return InferenceRequest(
        messages=(
            InferenceMessage(role="system", content="Describe products."),
            InferenceMessage(role="user", content="A silver bracelet."),
        ),
        max_tokens=150,
    )


def completion():
    return {
        "model": MODEL,
        "message": {"content": " A sterling silver bracelet. "},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 40,
        "eval_count": 12,
    }


def client_for(handler):
    return httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    )


async def test_generation(settings, inference_request):
    def handler(request):
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)

        assert payload["model"] == MODEL
        assert payload["stream"] is False
        assert payload["think"] is False
        assert payload["options"] == {
            "temperature": 0.0,
            "num_predict": 150,
            "num_ctx": 4096,
            "seed": 42,
        }

        return httpx.Response(200, json=completion())

    async with client_for(handler) as client:
        provider = create_inference_provider(client, settings)
        assert isinstance(provider, OllamaProvider)

        prepared = provider.prepare(inference_request)
        result = await provider.generate(inference_request)

    assert result.content == "A sterling silver bracelet."
    assert result.outcome is CompletionOutcome.COMPLETED
    assert result.input_tokens == 40
    assert result.output_tokens == 12
    assert result.generation_fingerprint == prepared.generation_fingerprint
    assert result.provenance.configured.provider == "ollama"
    assert result.provenance.verified_revision is None


async def test_optional_parameters(settings, inference_request):
    settings.inference_disable_thinking = False

    async with httpx.AsyncClient() as client:
        provider = OllamaProvider(client, settings)
        prepared = provider.prepare(replace(inference_request, seed=None))

    payload = prepared.effective_payload()
    assert "seed" not in payload["options"]
    assert "think" not in payload


async def test_capability_rejection(settings, inference_request):
    async with httpx.AsyncClient() as client:
        provider = OllamaProvider(client, settings)

        with pytest.raises(InferenceRequestError):
            provider.prepare(replace(inference_request, max_tokens=99999))


@pytest.mark.parametrize("change", ["owner", "identity", "version"])
async def test_prepared_identity(settings, inference_request, change):
    async with httpx.AsyncClient() as client:
        provider = OllamaProvider(client, settings)
        prepared = provider.prepare(inference_request)

        if change == "owner":
            prepared = replace(prepared, owner=object())
        elif change == "identity":
            prepared = replace(
                prepared,
                identity=replace(prepared.identity, model_id="other-model"),
            )
        else:
            prepared = replace(prepared, adapter_version="other-version")

        with pytest.raises(InferenceRequestError):
            await provider.execute(prepared)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (429, InferenceRateLimitError),
        (400, InferenceRequestError),
        (503, InferenceUnavailableError),
        (302, InferenceResponseError),
    ],
)
async def test_http_errors(settings, inference_request, status, error):
    async with client_for(lambda r: httpx.Response(status)) as client:
        with pytest.raises(error):
            await OllamaProvider(client, settings).generate(inference_request)


@pytest.mark.parametrize(
    ("transport", "error"),
    [
        (httpx.ReadTimeout, InferenceTimeoutError),
        (httpx.ConnectError, InferenceUnavailableError),
    ],
)
async def test_transport_errors(settings, inference_request, transport, error):
    def handler(request):
        raise transport("Synthetic error", request=request)

    async with client_for(handler) as client:
        with pytest.raises(error):
            await OllamaProvider(client, settings).generate(inference_request)


@pytest.mark.parametrize(
    "change",
    [
        {"model": "other-model"},
        {"done": False},
        {"message": {"content": " "}},
        {"eval_count": -1},
        {"message": {}},
    ],
)
async def test_invalid_response(settings, inference_request, change):
    body = {**completion(), **change}

    async with client_for(lambda r: httpx.Response(200, json=body)) as client:
        with pytest.raises(InferenceResponseError):
            await OllamaProvider(client, settings).generate(inference_request)


@pytest.mark.parametrize(
    ("reason", "outcome"),
    [
        ("length", CompletionOutcome.TOKEN_LIMIT),
        ("other", CompletionOutcome.UNKNOWN),
    ],
)
async def test_completion_outcomes(settings, inference_request, reason, outcome):
    body = {**completion(), "done_reason": reason}
    del body["prompt_eval_count"]
    del body["eval_count"]

    async with client_for(lambda r: httpx.Response(200, json=body)) as client:
        result = await OllamaProvider(client, settings).generate(inference_request)

    assert result.outcome is outcome
    assert result.input_tokens is None
    assert result.output_tokens is None


@pytest.mark.parametrize(
    ("status", "models", "expected"),
    [
        (200, [{"name": MODEL, "digest": REVISION}], True),
        (200, [{"name": MODEL, "digest": "b" * 64}], False),
        (200, [{"name": "other-model", "digest": REVISION}], False),
        (200, [], False),
        (200, [{}], False),
        (503, [], False),
    ],
)
async def test_health(settings, status, models, expected):
    def handler(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(status, json={"models": models})

    async with client_for(handler) as client:
        assert await OllamaProvider(client, settings).health() is expected


async def test_health_without_revision(settings):
    settings.inference_model_revision = None

    def handler(request):
        return httpx.Response(
            200,
            json={"models": [{"name": MODEL, "digest": REVISION}]},
        )

    async with client_for(handler) as client:
        assert await OllamaProvider(client, settings).health()


async def test_health_transport_failure(settings):
    def handler(request):
        raise httpx.ConnectError("Synthetic failure", request=request)

    async with client_for(handler) as client:
        assert not await OllamaProvider(client, settings).health()


async def test_provider_cache_isolation(settings, inference_request):
    other = settings.model_copy(update={"inference_provider": "vllm"})

    context = CacheContext(
        authorization_scope="laboratory",
        persistence_enabled=True,
        persistence_namespace="database-v1",
    )

    async with httpx.AsyncClient() as client:
        a = create_inference_provider(client, settings).prepare(inference_request)
        b = create_inference_provider(client, other).prepare(inference_request)

    assert a.generation_fingerprint != b.generation_fingerprint

    keys = [
        build_cache_key(
            item,
            context=context,
            deployment_reuse_authorized=True,
        )
        for item in (a, b)
    ]

    assert None not in keys
    assert keys[0] != keys[1]
