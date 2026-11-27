"""Tests for versioned generation policies."""

from dataclasses import FrozenInstanceError, replace

import pytest

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.domain.generation_policy import (
    GenerationPolicy,
)
from genai_platform.domain.inference import InferenceMessage


def test_default_policy():
    policy = GenerationPolicy()

    assert policy.version == "1.0.0"
    assert policy.temperature == 0.0
    assert policy.max_tokens == 512
    assert policy.seed == 42


def test_policy_is_immutable():
    policy = GenerationPolicy()

    with pytest.raises(FrozenInstanceError):
        policy.temperature = 0.5


def test_deterministic_fingerprint():
    policy = GenerationPolicy()

    assert policy.fingerprint == replace(policy).fingerprint
    assert len(policy.fingerprint) == 64
    assert int(policy.fingerprint, 16) >= 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("version", "2.0.0"),
        ("temperature", 0.5),
        ("max_tokens", 256),
        ("seed", 123),
    ],
)
def test_policy_changes_fingerprint(field, value):
    policy = GenerationPolicy()
    changed = replace(policy, **{field: value})

    assert changed.fingerprint != policy.fingerprint


@pytest.mark.parametrize("value", [0, 0.0, -0.0])
def test_temperature_normalization(value):
    policy = GenerationPolicy(temperature=value)

    assert policy.fingerprint == GenerationPolicy().fingerprint


@pytest.mark.parametrize(
    "value",
    [-0.1, 2.1, float("nan"), float("inf"), True, "0.5", None],
)
def test_invalid_temperature(value):
    with pytest.raises(ValueError):
        GenerationPolicy(temperature=value)


@pytest.mark.parametrize(
    "value",
    [0, -1, 1.5, True, "512", None],
)
def test_invalid_max_tokens(value):
    with pytest.raises(ValueError):
        GenerationPolicy(max_tokens=value)


@pytest.mark.parametrize(
    "value",
    [True, 1.5, "42"],
)
def test_invalid_seed(value):
    with pytest.raises(ValueError):
        GenerationPolicy(seed=value)


@pytest.mark.parametrize(
    "value",
    ["", " ", " padded ", None, 1],
)
def test_invalid_version(value):
    with pytest.raises(ValueError):
        GenerationPolicy(version=value)


def test_build_request():
    policy = GenerationPolicy(
        temperature=0.3,
        max_tokens=128,
        seed=7,
    )

    messages = (InferenceMessage(role="user", content="Test"),)

    request = policy.build_request(messages)

    assert request.messages == messages
    assert request.temperature == 0.3
    assert request.max_tokens == 128
    assert request.seed == 7


def test_prompt_builder_policy_injection():
    request = ProductDescriptionRequest(
        product_id="SKU-000123",
        name="Sterling Silver Bracelet",
        category="jewellery",
        attributes={"material": "sterling silver"},
        language="en-GB",
        tone="elegant",
        max_words=80,
    )

    default_builder = ProductDescriptionPromptBuilder()

    custom_builder = ProductDescriptionPromptBuilder(
        policy=GenerationPolicy(
            temperature=0.4,
            max_tokens=256,
            seed=123,
        )
    )

    default = default_builder.build(request)
    custom = custom_builder.build(request)

    assert default.messages == custom.messages

    assert default.temperature == 0.0
    assert default.max_tokens == 512
    assert default.seed == 42

    assert custom.temperature == 0.4
    assert custom.max_tokens == 256
    assert custom.seed == 123

    assert default_builder.version == custom_builder.version
    assert default_builder.fingerprint == custom_builder.fingerprint
