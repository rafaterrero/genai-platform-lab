"""Tests for effective inference fingerprints."""

import json
from dataclasses import replace

import httpx
import pytest

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.config import Settings
from genai_platform.domain.generation_identity import (
    build_generation_fingerprint,
)
from genai_platform.domain.generation_policy import GenerationPolicy
from genai_platform.domain.inference import InferenceMessage
from genai_platform.infrastructure.inference.vllm import VLLMProvider


@pytest.fixture
def identity():
    return Settings().model_profile().identity


@pytest.fixture
def inference_request():
    return GenerationPolicy().build_request(
        (InferenceMessage(role="user", content="Generate text"),)
    )


def fingerprint(identity, request, payload=None):
    if payload is None:
        payload = {
            "temperature": 0.0,
            "max_tokens": 512,
        }

    return build_generation_fingerprint(
        identity,
        request,
        adapter_version="test-adapter-v1",
        effective_payload=payload,
    )


def test_deterministic_fingerprint(identity, inference_request):
    first = fingerprint(identity, inference_request)
    second = fingerprint(
        replace(identity),
        replace(inference_request),
    )

    assert first == second
    assert len(first) == 64
    assert int(first, 16) >= 0


def test_canonical_payload_order(identity, inference_request):
    first = fingerprint(
        identity,
        inference_request,
        {"temperature": 0.0, "max_tokens": 512},
    )

    second = fingerprint(
        identity,
        inference_request,
        {"max_tokens": 512, "temperature": 0.0},
    )

    assert first == second


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("provider", "alternative-provider"),
        ("model_id", "alternative-model"),
        ("configured_revision", "revision-v2"),
        ("deployment_version", "deployment-v2"),
        ("serving_id", "alternative-serving-id"),
    ],
)
def test_model_isolation(identity, inference_request, field, value):
    changed = replace(identity, **{field: value})

    assert fingerprint(changed, inference_request) != fingerprint(
        identity, inference_request
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("temperature", 0.5),
        ("max_tokens", 128),
        ("seed", 7),
        ("seed", None),
        ("policy_version", "2.0.0"),
        ("prompt_version", "2.0.0"),
        ("prompt_fingerprint", "alternative-template"),
        ("prompt_builder_version", "2.0.0"),
        (
            "messages",
            (InferenceMessage(role="user", content="Different text"),),
        ),
    ],
)
def test_request_isolation(identity, inference_request, field, value):
    changed = replace(inference_request, **{field: value})

    assert fingerprint(identity, changed) != fingerprint(identity, inference_request)


def test_adapter_configuration_isolation(identity, inference_request):
    first = fingerprint(
        identity,
        inference_request,
        {"enable_thinking": False},
    )

    second = fingerprint(
        identity,
        inference_request,
        {"enable_thinking": True},
    )

    assert first != second


def test_adapter_version_isolation(identity, inference_request):
    first = build_generation_fingerprint(
        identity,
        inference_request,
        adapter_version="v1",
        effective_payload={},
    )

    second = build_generation_fingerprint(
        identity,
        inference_request,
        adapter_version="v2",
        effective_payload={},
    )

    assert first != second


def test_non_finite_payload_rejected(identity, inference_request):
    with pytest.raises(ValueError):
        fingerprint(
            identity,
            inference_request,
            {"temperature": float("nan")},
        )


def test_prompt_identity_metadata():
    builder = ProductDescriptionPromptBuilder()

    request = builder.build(
        ProductDescriptionRequest(
            product_id="SKU-000123",
            name="Sterling Silver Bracelet",
            category="jewellery",
            attributes={"material": "sterling silver"},
            language="en-GB",
            tone="elegant",
            max_words=80,
        )
    )

    assert request.prompt_version == builder.version
    assert request.prompt_fingerprint == builder.fingerprint
    assert request.prompt_builder_version == "1.0.0"
    assert request.policy_version == "1.0.0"


@pytest.mark.parametrize("disable_thinking", [True, False])
async def test_actual_outbound_payload_fingerprint(inference_request, disable_thinking):
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))

        return httpx.Response(
            200,
            json={
                "model": "retail-description-model",
                "choices": [
                    {
                        "message": {"content": "Generated description"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    settings = Settings(inference_disable_thinking=disable_thinking)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="http://localhost:18000",
    ) as client:
        provider = VLLMProvider(client, settings)
        result = await provider.generate(inference_request)

    expected = build_generation_fingerprint(
        settings.model_profile().identity,
        inference_request,
        adapter_version="vllm-chat-completions-v1",
        effective_payload=captured,
    )

    assert result.generation_fingerprint == expected
    assert ("chat_template_kwargs" in captured) is disable_thinking
