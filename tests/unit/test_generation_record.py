"""Tests for provider-independent durable generation records."""

from dataclasses import FrozenInstanceError, asdict, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

import pytest

from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.generation_record import GenerationRecord
from genai_platform.domain.generation_repository import GenerationRepository
from genai_platform.domain.inference import (
    InferenceMessage,
    InferenceRequest,
    InferenceResult,
)
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)

GENERATION_ID = UUID("00000000-0000-4000-8000-000000000001")

CREATED_AT = datetime(2026, 11, 28, 8, 0, tzinfo=UTC)


@pytest.fixture
def inference_request():
    return InferenceRequest(
        messages=(
            InferenceMessage("system", "Synthetic system prompt"),
            InferenceMessage("user", "Synthetic product payload"),
        ),
        temperature=0.0,
        max_tokens=512,
        seed=42,
        policy_version="1.0.0",
        prompt_version="1.0.0",
        prompt_fingerprint="a" * 64,
        prompt_builder_version="1.0.0",
    )


@pytest.fixture
def inference_result():
    return InferenceResult(
        content="  A synthetic product description.  ",
        provenance=ModelProvenance(
            configured=ModelIdentity(
                provider="synthetic-provider",
                profile_id="retail-fast",
                model_id="synthetic-model",
                serving_id="retail-description-model",
                deployment_version="test-v1",
            ),
            reported_model="retail-description-model",
        ),
        outcome=CompletionOutcome.COMPLETED,
        finish_reason="stop",
        input_tokens=275,
        output_tokens=34,
        latency_ms=380.0,
        generation_fingerprint="b" * 64,
    )


def build_record(request, result):
    return GenerationRecord.from_inference(
        generation_id=GENERATION_ID,
        product_id="synthetic-product",
        request=request,
        result=result,
        generation_latency_ms=390.0,
        created_at=CREATED_AT,
    )


@pytest.fixture
def record(inference_request, inference_result):
    return build_record(inference_request, inference_result)


def test_build_record(record, inference_request, inference_result):
    assert record.generation_id == GENERATION_ID
    assert record.product_id == "synthetic-product"
    assert record.description == "A synthetic product description."
    assert record.provenance == inference_result.provenance
    assert record.generation_fingerprint == "b" * 64
    assert record.prompt_fingerprint == "a" * 64
    assert record.prompt_version == inference_request.prompt_version
    assert record.prompt_builder_version == "1.0.0"
    assert record.policy_version == "1.0.0"
    assert record.temperature == 0.0
    assert record.max_tokens == 512
    assert record.seed == 42
    assert record.finish_reason == "stop"
    assert record.input_tokens == 275
    assert record.output_tokens == 34
    assert record.inference_latency_ms == 380.0
    assert record.generation_latency_ms == 390.0
    assert record.created_at == CREATED_AT


def test_record_is_immutable(record):
    with pytest.raises(FrozenInstanceError):
        record.product_id = "another-product"


def test_record_does_not_store_raw_inputs(record):
    payload = asdict(record)

    assert "messages" not in payload
    assert "request" not in payload
    assert "prompt" not in payload
    assert "Synthetic system prompt" not in str(payload)
    assert "Synthetic product payload" not in str(payload)


def test_unknown_optional_metadata(record):
    updated = replace(
        record,
        seed=None,
        input_tokens=None,
        output_tokens=None,
    )

    assert updated.seed is None
    assert updated.input_tokens is None
    assert updated.output_tokens is None
    assert updated.provenance.verified_revision is None
    assert updated.provenance.revision_evidence is None


def test_normalizes_timestamp_to_utc(record):
    offset = timezone(timedelta(hours=2))

    updated = replace(
        record,
        created_at=CREATED_AT.astimezone(offset),
    )

    assert updated.created_at == CREATED_AT
    assert updated.created_at.tzinfo is UTC


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("generation_id", "invalid"),
        ("provenance", None),
        ("product_id", ""),
        ("product_id", " padded "),
        ("product_id", "p" * 65),
        ("description", ""),
        ("description", " padded "),
        ("description", "x" * 4001),
        ("prompt_version", None),
        ("prompt_version", ""),
        ("prompt_builder_version", " "),
        ("policy_version", " padded "),
        ("finish_reason", ""),
        ("generation_fingerprint", None),
        ("generation_fingerprint", "invalid"),
        ("generation_fingerprint", "A" * 64),
        ("prompt_fingerprint", "a" * 63),
        ("temperature", -0.1),
        ("temperature", 2.1),
        ("temperature", float("nan")),
        ("temperature", float("inf")),
        ("max_tokens", 0),
        ("max_tokens", 1.5),
        ("max_tokens", True),
        ("seed", 1.5),
        ("seed", True),
        ("input_tokens", -1),
        ("input_tokens", True),
        ("output_tokens", -1),
        ("output_tokens", 1.5),
        ("inference_latency_ms", -1.0),
        ("inference_latency_ms", float("inf")),
        ("generation_latency_ms", -1.0),
        ("generation_latency_ms", float("nan")),
        ("created_at", datetime(2026, 11, 28)),
    ],
)
def test_invalid_record_values(record, field, value):
    with pytest.raises(ValueError):
        replace(record, **{field: value})


@pytest.mark.parametrize(
    "outcome",
    [
        outcome
        for outcome in CompletionOutcome
        if outcome is not CompletionOutcome.COMPLETED
    ],
)
def test_rejects_incomplete_generation(
    inference_request,
    inference_result,
    outcome,
):
    result = replace(inference_result, outcome=outcome)

    with pytest.raises(ValueError):
        build_record(inference_request, result)


@pytest.mark.parametrize(
    "field",
    [
        "prompt_version",
        "prompt_fingerprint",
        "prompt_builder_version",
        "policy_version",
    ],
)
def test_rejects_missing_prompt_metadata(
    inference_request,
    inference_result,
    field,
):
    request = replace(inference_request, **{field: None})

    with pytest.raises(ValueError):
        build_record(request, inference_result)


def test_rejects_missing_generation_fingerprint(
    inference_request,
    inference_result,
):
    result = replace(
        inference_result,
        generation_fingerprint=None,
    )

    with pytest.raises(ValueError):
        build_record(inference_request, result)


class FakeGenerationRepository:
    """In-memory test double for the persistence protocol."""

    def __init__(self):
        self.records: list[GenerationRecord] = []

    async def save(self, record: GenerationRecord) -> None:
        self.records.append(record)

    async def health(self) -> bool:
        return True


async def test_repository_contract(record):
    repository: GenerationRepository = FakeGenerationRepository()

    assert await repository.health()

    await repository.save(record)

    assert repository.records == [record]
