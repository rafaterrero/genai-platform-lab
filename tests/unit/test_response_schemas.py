"""Unit tests for generation response contracts."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from genai_platform.api.schemas import (
    GenerationMetadata,
    ProductDescriptionResponse,
)
from genai_platform.domain.enums import CacheStatus


@pytest.fixture
def valid_metadata():
    return {
        "model": "Qwen3.5-4B",
        "prompt_version": "1.0.0",
        "cache_status": "DISABLED",
        "latency_ms": 784.18,
        "input_tokens": 84,
        "output_tokens": 73,
    }


@pytest.fixture
def valid_response(valid_metadata):
    return {
        "generation_id": str(uuid4()),
        "product_id": "SKU-000123",
        "description": "An elegant sterling silver bracelet.",
        "metadata": valid_metadata,
    }


def test_valid_response(valid_response):
    response = ProductDescriptionResponse.model_validate(valid_response)

    assert response.product_id == "SKU-000123"
    assert response.metadata.cache_status == CacheStatus.DISABLED
    assert response.metadata.output_tokens == 73


def test_response_json_serialization(valid_response):
    response = ProductDescriptionResponse.model_validate(valid_response)

    serialized = response.model_dump(mode="json")

    assert serialized["metadata"]["cache_status"] == "DISABLED"
    assert serialized["generation_id"] == valid_response["generation_id"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("generation_id", "invalid-uuid"),
        ("product_id", ""),
        ("description", ""),
        ("description", "x" * 4001),
    ],
)
def test_invalid_response(valid_response, field, value):
    valid_response[field] = value

    with pytest.raises(ValidationError):
        ProductDescriptionResponse.model_validate(valid_response)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("model", ""),
        ("prompt_version", ""),
        ("latency_ms", -1),
        ("latency_ms", float("inf")),
        ("latency_ms", float("nan")),
        ("input_tokens", -1),
        ("output_tokens", -1),
        ("cache_status", "INVALID"),
    ],
)
def test_invalid_metadata(valid_metadata, field, value):
    valid_metadata[field] = value

    with pytest.raises(ValidationError):
        GenerationMetadata.model_validate(valid_metadata)


def test_optional_token_metrics(valid_metadata):
    del valid_metadata["input_tokens"]
    del valid_metadata["output_tokens"]

    metadata = GenerationMetadata.model_validate(valid_metadata)

    assert metadata.input_tokens is None
    assert metadata.output_tokens is None


def test_unknown_response_fields_rejected(valid_response):
    valid_response["unexpected"] = "value"

    with pytest.raises(ValidationError):
        ProductDescriptionResponse.model_validate(valid_response)


@pytest.mark.parametrize("status", list(CacheStatus))
def test_supported_cache_statuses(valid_metadata, status):
    valid_metadata["cache_status"] = status

    metadata = GenerationMetadata.model_validate(valid_metadata)

    assert metadata.cache_status == status
