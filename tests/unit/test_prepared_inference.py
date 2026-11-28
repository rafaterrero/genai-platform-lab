"""Tests for immutable inference preparation and execution."""

import json
from dataclasses import FrozenInstanceError, replace

import httpx
import pytest

from genai_platform.config import Settings
from genai_platform.domain.exceptions import InferenceRequestError
from genai_platform.domain.generation_identity import (
    build_generation_fingerprint,
)
from genai_platform.domain.inference import (
    InferenceMessage,
    InferenceRequest,
)
from genai_platform.domain.prepared_inference import PreparedInference
from genai_platform.infrastructure.inference.vllm import VLLMProvider


@pytest.fixture
def settings():
    return Settings(_env_file=None)


@pytest.fixture
def inference_request():
    return InferenceRequest(
        messages=(
            InferenceMessage(
                role="user",
                content="Generate a product description.",
            ),
        ),
        max_tokens=150,
    )


def completion():
    return {
        "model": "retail-description-model",
        "choices": [
            {
                "message": {"content": "Generated description"},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 40,
            "completion_tokens": 12,
        },
    }


def make_plan(settings, inference_request, payload):
    return PreparedInference.from_payload(
        identity=settings.model_profile().identity,
        request=inference_request,
        adapter_version="test-adapter-v1",
        effective_payload=payload,
        owner=object(),
    )


def test_immutable_payload_snapshot(
    settings,
    inference_request,
):
    payload = {"messages": [{"role": "user", "content": "Original content"}]}

    prepared = make_plan(
        settings,
        inference_request,
        payload,
    )

    fingerprint = prepared.generation_fingerprint

    payload["messages"][0]["content"] = "Modified content"

    assert prepared.effective_payload()["messages"][0]["content"] == "Original content"

    copied = prepared.effective_payload()
    copied["messages"][0]["content"] = "Another modification"

    assert prepared.effective_payload()["messages"][0]["content"] == "Original content"

    assert prepared.generation_fingerprint == fingerprint


def test_prepared_plan_is_frozen(
    settings,
    inference_request,
):
    prepared = make_plan(
        settings,
        inference_request,
        {"temperature": 0.0},
    )

    with pytest.raises(FrozenInstanceError):
        prepared.payload_json = "{}"


def test_invalid_payload_shape(
    settings,
    inference_request,
):
    prepared = make_plan(
        settings,
        inference_request,
        {},
    )

    with pytest.raises(ValueError, match="JSON object"):
        replace(prepared, payload_json="[]")


def test_non_finite_payload_rejected(
    settings,
    inference_request,
):
    with pytest.raises(ValueError):
        make_plan(
            settings,
            inference_request,
            {"temperature": float("nan")},
        )


def test_sensitive_payload_not_in_representation(
    settings,
    inference_request,
):
    prepared = make_plan(
        settings,
        inference_request,
        {"content": "synthetic-sensitive-content"},
    )

    assert "synthetic-sensitive-content" not in repr(prepared)
    assert "Generate a product description" not in repr(prepared)


async def test_prepare_does_not_access_network(
    settings,
    inference_request,
):
    def handler(request):
        pytest.fail("Preparation must not access the network")

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        first = provider.prepare(inference_request)
        second = provider.prepare(inference_request)

    assert first == second
    assert len(first.generation_fingerprint) == 64


async def test_prepare_rejects_incompatible_request(
    settings,
    inference_request,
):
    def handler(request):
        pytest.fail("Invalid preparation must not access the network")

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        invalid = replace(
            inference_request,
            max_tokens=0,
        )

        with pytest.raises(InferenceRequestError):
            provider.prepare(invalid)


@pytest.mark.parametrize("seed", [None, 0, 42])
@pytest.mark.parametrize("disable_thinking", [True, False])
async def test_execute_preserves_effective_identity(
    settings,
    inference_request,
    seed,
    disable_thinking,
):
    settings.inference_disable_thinking = disable_thinking

    request = replace(inference_request, seed=seed)
    captured = []

    def handler(http_request):
        captured.append(json.loads(http_request.content))
        return httpx.Response(200, json=completion())

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        prepared = provider.prepare(request)

        assert not captured

        result = await provider.execute(prepared)
        legacy_result = await provider.generate(request)

    assert len(captured) == 2

    assert captured[0] == captured[1] == prepared.effective_payload()

    assert ("seed" in captured[0]) is (seed is not None)

    assert ("chat_template_kwargs" in captured[0]) is disable_thinking

    if seed is not None:
        assert captured[0]["seed"] == seed

    expected = build_generation_fingerprint(
        settings.model_profile().identity,
        request,
        adapter_version="vllm-chat-completions-v1",
        effective_payload=captured[0],
    )

    assert prepared.generation_fingerprint == expected
    assert result.generation_fingerprint == expected
    assert legacy_result.generation_fingerprint == expected

    assert result.provenance == legacy_result.provenance
    assert result.content == legacy_result.content


async def test_execute_does_not_rebuild_payload(
    settings,
    inference_request,
):
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))
        return httpx.Response(200, json=completion())

    settings.inference_disable_thinking = True

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)

        prepared = provider.prepare(inference_request)

        settings.inference_disable_thinking = False

        result = await provider.execute(prepared)

    assert captured == prepared.effective_payload()

    assert captured["chat_template_kwargs"] == {"enable_thinking": False}

    assert result.generation_fingerprint == prepared.generation_fingerprint


@pytest.mark.parametrize(
    "mismatch",
    ["owner", "identity", "adapter_version"],
)
async def test_execute_rejects_incompatible_plan(
    settings,
    inference_request,
    mismatch,
):
    def handler(request):
        pytest.fail("Incompatible plan must not reach transport")

    async with httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.MockTransport(handler),
    ) as client:
        provider = VLLMProvider(client, settings)
        other = VLLMProvider(client, settings)

        prepared = provider.prepare(inference_request)

        if mismatch == "owner":
            prepared = other.prepare(inference_request)

        elif mismatch == "identity":
            prepared = replace(
                prepared,
                identity=replace(
                    prepared.identity,
                    model_id="different-model",
                ),
            )

        else:
            prepared = replace(
                prepared,
                adapter_version="different-adapter",
            )

        with pytest.raises(
            InferenceRequestError,
            match="does not belong",
        ):
            await provider.execute(prepared)
