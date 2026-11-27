"""Tests for configured model profiles and provider construction."""

from dataclasses import FrozenInstanceError, replace

import httpx
import pytest

from genai_platform.config import Settings
from genai_platform.domain.exceptions import InferenceRequestError
from genai_platform.domain.generation_policy import GenerationPolicy
from genai_platform.domain.inference import InferenceMessage
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.vllm import VLLMProvider


def test_default_profile():
    profile = Settings().model_profile()

    assert profile.identity.provider == "vllm"
    assert profile.identity.profile_id == "retail-fast"
    assert profile.identity.configured_revision is None

    assert profile.capabilities.max_context_tokens == 4096
    assert profile.capabilities.max_output_tokens == 512

    assert profile.policy == GenerationPolicy()


def test_profile_is_immutable():
    profile = Settings().model_profile()

    with pytest.raises(FrozenInstanceError):
        profile.policy = GenerationPolicy(max_tokens=128)


def test_incompatible_policy():
    profile = Settings().model_profile()

    with pytest.raises(ValueError, match="output exceeds"):
        replace(
            profile,
            policy=GenerationPolicy(max_tokens=513),
        )


def test_external_configuration(monkeypatch):
    monkeypatch.setenv(
        "GENAI_INFERENCE_MODEL_ID",
        "alternative-model",
    )
    monkeypatch.setenv(
        "GENAI_GENERATION_MAX_TOKENS",
        "128",
    )
    monkeypatch.setenv(
        "GENAI_GENERATION_USE_SEED",
        "false",
    )
    monkeypatch.setenv(
        "GENAI_INFERENCE_DEPLOYMENT_VERSION",
        "deployment-v2",
    )

    profile = Settings().model_profile()

    assert profile.identity.model_id == "alternative-model"
    assert profile.identity.deployment_version == "deployment-v2"
    assert profile.policy.max_tokens == 128
    assert profile.policy.seed is None


def test_profile_without_seed_support():
    profile = Settings(
        inference_supports_seed=False,
        generation_use_seed=False,
    ).model_profile()

    assert not profile.capabilities.supports_seed
    assert profile.policy.seed is None


def test_incompatible_seed_configuration():
    with pytest.raises(ValueError, match="seed"):
        Settings(
            inference_supports_seed=False,
        ).model_profile()


async def test_vllm_provider_factory():
    async with httpx.AsyncClient() as client:
        provider = create_inference_provider(
            client,
            Settings(),
        )

        assert isinstance(provider, VLLMProvider)


async def test_unknown_provider_rejected():
    async with httpx.AsyncClient() as client:
        with pytest.raises(
            ValueError,
            match="Unsupported inference provider",
        ):
            create_inference_provider(
                client,
                Settings(inference_provider="unknown-provider"),
            )


async def test_incompatible_request_never_reaches_transport():
    calls = []

    def handler(request):
        calls.append(request)
        raise AssertionError("Transport must not be called")

    settings = Settings(
        inference_max_output_tokens=128,
        generation_max_tokens=128,
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="http://localhost:18000",
    ) as client:
        provider = create_inference_provider(client, settings)

        request = GenerationPolicy(max_tokens=512).build_request(
            (InferenceMessage(role="user", content="Generate text"),)
        )

        with pytest.raises(
            InferenceRequestError,
            match="incompatible",
        ):
            await provider.generate(request)

    assert not calls
