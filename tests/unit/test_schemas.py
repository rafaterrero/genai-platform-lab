"""Unit tests for public API contracts."""

import pytest
from pydantic import ValidationError

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.domain.enums import Language, Tone


@pytest.fixture
def valid_payload():
    return {
        "product_id": "SKU-000123",
        "name": "Sterling Silver Bracelet",
        "category": "jewellery",
        "attributes": {
            "material": "sterling silver",
            "colour": "silver",
            "length_cm": 19,
            "style": "minimalist",
        },
        "language": "en-GB",
        "tone": "elegant",
        "max_words": 80,
    }


def test_valid_request(valid_payload):
    request = ProductDescriptionRequest.model_validate(valid_payload)

    assert request.product_id == "SKU-000123"
    assert request.language == Language.EN_GB
    assert request.tone == Tone.ELEGANT
    assert request.attributes["length_cm"] == 19


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("product_id", ""),
        ("name", ""),
        ("category", ""),
        ("language", "unsupported"),
        ("tone", "unsupported"),
        ("max_words", 19),
        ("max_words", 201),
        ("max_words", "80"),
        ("max_words", True),
        ("attributes", {}),
    ],
)
def test_invalid_request(valid_payload, field, value):
    valid_payload[field] = value

    with pytest.raises(ValidationError):
        ProductDescriptionRequest.model_validate(valid_payload)


def test_unknown_fields_rejected(valid_payload):
    valid_payload["system_prompt"] = "Untrusted instructions"

    with pytest.raises(ValidationError):
        ProductDescriptionRequest.model_validate(valid_payload)


@pytest.mark.parametrize(
    "attributes",
    [
        {"material": ""},
        {"material": " "},
        {"material": "x" * 501},
        {"length": float("inf")},
        {"length": float("nan")},
        {"invalid key": "value"},
        {"nested": {"unexpected": "value"}},
        {"array": ["unexpected"]},
        {f"attribute_{i}": i for i in range(31)},
    ],
)
def test_invalid_attributes(valid_payload, attributes):
    valid_payload["attributes"] = attributes

    with pytest.raises(ValidationError):
        ProductDescriptionRequest.model_validate(valid_payload)


def test_default_values(valid_payload):
    del valid_payload["language"]
    del valid_payload["tone"]
    del valid_payload["max_words"]

    request = ProductDescriptionRequest.model_validate(valid_payload)

    assert request.language == Language.EN_GB
    assert request.tone == Tone.PROFESSIONAL
    assert request.max_words == 80
