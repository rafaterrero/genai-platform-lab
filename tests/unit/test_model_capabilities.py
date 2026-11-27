"""Tests for provider-independent capability validation."""

from dataclasses import FrozenInstanceError, replace

import pytest

from genai_platform.domain.generation_policy import GenerationPolicy
from genai_platform.domain.inference import InferenceMessage
from genai_platform.domain.model_capabilities import ModelCapabilities


@pytest.fixture
def capabilities():
    return ModelCapabilities(
        max_context_tokens=4096,
        max_output_tokens=512,
        supports_seed=True,
        supports_system_messages=True,
    )


@pytest.fixture
def request_data():
    return GenerationPolicy().build_request(
        (
            InferenceMessage(role="system", content="Instructions"),
            InferenceMessage(role="user", content="Generate text"),
        )
    )


def test_capabilities_are_immutable(capabilities):
    with pytest.raises(FrozenInstanceError):
        capabilities.max_context_tokens = 8192


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_context_tokens", 0),
        ("max_context_tokens", -1),
        ("max_context_tokens", True),
        ("max_context_tokens", 4096.5),
        ("max_output_tokens", 0),
        ("max_output_tokens", True),
        ("max_output_tokens", 4097),
        ("supports_seed", 1),
        ("supports_system_messages", None),
        ("temperature_min", -0.1),
        ("temperature_max", 2.1),
        ("temperature_min", float("nan")),
        ("temperature_max", float("inf")),
        ("temperature_min", False),
        ("temperature_min", "0"),
        ("temperature_min", None),
    ],
)
def test_invalid_capabilities(capabilities, field, value):
    with pytest.raises(ValueError):
        replace(capabilities, **{field: value})


def test_invalid_temperature_range(capabilities):
    with pytest.raises(ValueError):
        replace(
            capabilities,
            temperature_min=1.5,
            temperature_max=1.0,
        )


def test_compatible_request(capabilities, request_data):
    capabilities.validate_request(request_data)


def test_compatible_context_budget(capabilities, request_data):
    capabilities.validate_request(request_data, input_tokens=277)


def test_exact_context_boundary(capabilities, request_data):
    capabilities.validate_request(request_data, input_tokens=3584)


def test_context_overflow(capabilities, request_data):
    with pytest.raises(ValueError, match="context limit"):
        capabilities.validate_request(request_data, input_tokens=3585)


@pytest.mark.parametrize("value", [-1, True, 277.5, "277"])
def test_invalid_token_count(capabilities, request_data, value):
    with pytest.raises(ValueError, match="token count"):
        capabilities.validate_request(request_data, input_tokens=value)


def test_unsupported_output_limit(capabilities, request_data):
    with pytest.raises(ValueError, match="output exceeds"):
        capabilities.validate_request(replace(request_data, max_tokens=513))


@pytest.mark.parametrize("value", [0, -1, True])
def test_invalid_requested_output(capabilities, request_data, value):
    with pytest.raises(ValueError, match="Invalid requested output"):
        capabilities.validate_request(replace(request_data, max_tokens=value))


def test_unsupported_temperature(capabilities, request_data):
    restricted = replace(capabilities, temperature_max=0.5)

    with pytest.raises(ValueError, match="temperature"):
        restricted.validate_request(replace(request_data, temperature=0.8))


def test_fixed_temperature(capabilities, request_data):
    restricted = replace(
        capabilities,
        temperature_min=1.0,
        temperature_max=1.0,
    )

    restricted.validate_request(replace(request_data, temperature=1.0))


def test_unsupported_seed(capabilities, request_data):
    restricted = replace(capabilities, supports_seed=False)

    with pytest.raises(ValueError, match="seed"):
        restricted.validate_request(request_data)


def test_optional_seed(capabilities, request_data):
    restricted = replace(capabilities, supports_seed=False)

    restricted.validate_request(replace(request_data, seed=None))


def test_unsupported_system_messages(capabilities, request_data):
    restricted = replace(
        capabilities,
        supports_system_messages=False,
    )

    with pytest.raises(ValueError, match="system messages"):
        restricted.validate_request(request_data)


def test_user_only_messages(capabilities, request_data):
    restricted = replace(
        capabilities,
        supports_system_messages=False,
    )

    restricted.validate_request(
        replace(
            request_data,
            messages=(InferenceMessage(role="user", content="Generate text"),),
        )
    )


def test_policy_without_seed():
    policy = GenerationPolicy(seed=None)

    request = policy.build_request(
        (InferenceMessage(role="user", content="Generate text"),)
    )

    assert request.seed is None
    assert policy.fingerprint != GenerationPolicy().fingerprint
