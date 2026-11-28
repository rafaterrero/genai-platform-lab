"""Tests for canonical cache identity and reuse eligibility."""

from dataclasses import FrozenInstanceError, replace

import pytest

from genai_platform.domain import cache_identity
from genai_platform.domain.cache_identity import (
    CacheContext,
    build_cache_key,
)
from genai_platform.domain.inference import (
    InferenceMessage,
    InferenceRequest,
)
from genai_platform.domain.model_identity import ModelIdentity
from genai_platform.domain.prepared_inference import PreparedInference


@pytest.fixture
def identity():
    return ModelIdentity(
        provider="vllm",
        profile_id="retail-fast",
        model_id="synthetic-model",
        serving_id="synthetic-serving",
        deployment_version="deployment-v1",
        configured_revision="revision-v1",
    )


@pytest.fixture
def inference_request():
    return InferenceRequest(
        messages=(
            InferenceMessage(
                role="user",
                content="Generate a product description.",
            ),
        ),
        temperature=0.0,
        max_tokens=150,
        seed=42,
        policy_version="1.0.0",
        prompt_version="1.0.0",
        prompt_fingerprint="synthetic-prompt",
        prompt_builder_version="1.0.0",
    )


@pytest.fixture
def context():
    return CacheContext(
        authorization_scope="laboratory-scope",
        persistence_enabled=True,
        persistence_namespace="laboratory-database-v1",
    )


def prepare(identity, request, payload=None):
    if payload is None:
        payload = {
            "model": identity.serving_id,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "seed": request.seed,
        }

    return PreparedInference.from_payload(
        identity=identity,
        request=request,
        adapter_version="synthetic-adapter-v1",
        effective_payload=payload,
        owner=object(),
    )


@pytest.fixture
def prepared(identity, inference_request):
    return prepare(identity, inference_request)


def key(prepared, context):
    return build_cache_key(
        prepared,
        context=context,
        deployment_reuse_authorized=True,
    )


def test_deterministic_cache_identity(
    identity,
    inference_request,
    context,
):
    first = prepare(identity, inference_request)
    second = prepare(identity, inference_request)

    assert first.owner is not second.owner

    first_key = key(first, context)
    second_key = key(second, context)

    assert first_key == second_key
    assert len(first_key) == 64
    assert int(first_key, 16) >= 0


def test_cache_key_is_distinct_from_generation_fingerprint(
    prepared,
    context,
):
    assert key(prepared, context) != prepared.generation_fingerprint


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("authorization_scope", "different-scope"),
        ("persistence_namespace", "different-database"),
        ("persistence_enabled", False),
    ],
)
def test_context_isolation(
    prepared,
    context,
    field,
    value,
):
    alternative = replace(context, **{field: value})

    assert key(prepared, alternative) != key(prepared, context)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("provider", "different-provider"),
        ("profile_id", "different-profile"),
        ("model_id", "different-model"),
        ("serving_id", "different-serving"),
        ("configured_revision", "revision-v2"),
        ("deployment_version", "deployment-v2"),
    ],
)
def test_model_isolation(
    identity,
    inference_request,
    context,
    field,
    value,
):
    original = prepare(identity, inference_request)

    alternative = prepare(
        replace(identity, **{field: value}),
        inference_request,
    )

    assert key(original, context) != key(alternative, context)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("seed", 7),
        ("max_tokens", 128),
        ("prompt_version", "2.0.0"),
        ("prompt_fingerprint", "different-prompt"),
        ("prompt_builder_version", "2.0.0"),
        ("policy_version", "2.0.0"),
        (
            "messages",
            (
                InferenceMessage(
                    role="user",
                    content="Different content",
                ),
            ),
        ),
    ],
)
def test_effective_request_isolation(
    identity,
    inference_request,
    context,
    field,
    value,
):
    original = prepare(identity, inference_request)

    alternative = prepare(
        identity,
        replace(inference_request, **{field: value}),
    )

    assert key(original, context) != key(alternative, context)


def test_effective_payload_isolation(
    identity,
    inference_request,
    context,
):
    first = prepare(
        identity,
        inference_request,
        {"enable_thinking": False},
    )

    second = prepare(
        identity,
        inference_request,
        {"enable_thinking": True},
    )

    assert key(first, context) != key(second, context)


def test_canonical_payload_order(
    identity,
    inference_request,
    context,
):
    first = prepare(
        identity,
        inference_request,
        {"temperature": 0.0, "max_tokens": 150},
    )

    second = prepare(
        identity,
        inference_request,
        {"max_tokens": 150, "temperature": 0.0},
    )

    assert key(first, context) == key(second, context)


def test_cache_schema_isolation(
    prepared,
    context,
    monkeypatch,
):
    original = key(prepared, context)

    monkeypatch.setattr(
        cache_identity,
        "CACHE_SCHEMA_VERSION",
        "2",
    )

    assert key(prepared, context) != original


def test_missing_context_disables_reuse(prepared):
    assert key(prepared, None) is None


def test_deployment_reuse_disabled_by_default(
    prepared,
    context,
):
    assert (
        build_cache_key(
            prepared,
            context=context,
        )
        is None
    )


@pytest.mark.parametrize(
    "field",
    ["configured_revision", "deployment_version"],
)
def test_unknown_deployment_identity_disables_reuse(
    identity,
    inference_request,
    context,
    field,
):
    alternative = prepare(
        replace(identity, **{field: None}),
        inference_request,
    )

    assert key(alternative, context) is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("temperature", 0.5),
        ("seed", None),
    ],
)
def test_non_eligible_generation_policy(
    identity,
    inference_request,
    context,
    field,
    value,
):
    alternative = prepare(
        identity,
        replace(inference_request, **{field: value}),
    )

    assert key(alternative, context) is None


def test_zero_seed_is_eligible(
    identity,
    inference_request,
    context,
):
    alternative = prepare(
        identity,
        replace(inference_request, seed=0),
    )

    assert key(alternative, context) is not None


@pytest.mark.parametrize(
    "field",
    ["authorization_scope", "persistence_namespace"],
)
@pytest.mark.parametrize(
    "value",
    [None, 42, "", " leading", "trailing ", "x" * 129],
)
def test_invalid_namespace_rejected(
    context,
    field,
    value,
):
    with pytest.raises(ValueError, match="Invalid cache namespace"):
        replace(context, **{field: value})


@pytest.mark.parametrize("value", [None, 0, 1, "true"])
def test_invalid_persistence_mode_rejected(context, value):
    with pytest.raises(ValueError, match="Invalid persistence mode"):
        replace(context, persistence_enabled=value)


def test_context_is_immutable(context):
    with pytest.raises(FrozenInstanceError):
        context.authorization_scope = "modified-scope"


def test_context_repr_hides_namespaces(context):
    representation = repr(context)

    assert context.authorization_scope not in representation
    assert context.persistence_namespace not in representation
