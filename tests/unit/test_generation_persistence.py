"""Validate persistence orchestration in the generation service."""

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.application.generation_service import GenerationService
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    GenerationOutputError,
    PersistenceCommitUnknownError,
    PersistenceError,
    PersistenceTimeoutError,
    PersistenceUnavailableError,
)
from genai_platform.domain.inference import InferenceResult
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)


@pytest.fixture
def request_payload():
    return ProductDescriptionRequest(
        product_id="synthetic-product",
        name="Synthetic bracelet",
        category="Accessories",
        attributes={"material": "silver"},
        language="en-GB",
        tone="professional",
        max_words=80,
    )


@pytest.fixture
def result():
    return InferenceResult(
        content="A synthetic product description.",
        provenance=ModelProvenance(
            configured=ModelIdentity(
                provider="synthetic-provider",
                profile_id="retail-fast",
                model_id="synthetic-model",
                serving_id="synthetic-serving-id",
                deployment_version="test-v1",
            ),
            reported_model="synthetic-serving-id",
        ),
        outcome=CompletionOutcome.COMPLETED,
        finish_reason="stop",
        input_tokens=275,
        output_tokens=34,
        latency_ms=380.0,
        generation_fingerprint="a" * 64,
    )


@pytest.fixture
def provider(result):
    provider = AsyncMock()
    provider.generate.return_value = result

    return provider


@pytest.fixture
def repository():
    return AsyncMock()


def create_service(provider, repository=None, timeout=15.0):
    return GenerationService(
        provider,
        ProductDescriptionPromptBuilder(),
        repository=repository,
        persistence_timeout_seconds=timeout,
    )


async def test_persistence_disabled(provider, request_payload):
    service = create_service(provider)

    response = await service.generate(request_payload)

    assert response.product_id == request_payload.product_id
    provider.generate.assert_awaited_once()


async def test_persistence_enabled(
    provider,
    repository,
    request_payload,
    result,
):
    service = create_service(provider, repository)

    response = await service.generate(request_payload)

    repository.save.assert_awaited_once()

    record = repository.save.call_args.args[0]

    assert record.generation_id == response.generation_id
    assert record.product_id == response.product_id
    assert record.description == response.description
    assert record.provenance == result.provenance
    assert record.generation_fingerprint == "a" * 64
    assert record.inference_latency_ms == result.latency_ms
    assert record.input_tokens == 275
    assert record.output_tokens == 34


async def test_inference_precedes_persistence(
    provider,
    repository,
    request_payload,
    result,
):
    events = []

    async def infer(*args):
        repository.save.assert_not_awaited()
        events.append("inference")
        return result

    async def persist(record):
        events.append("commit")

    provider.generate.side_effect = infer
    repository.save.side_effect = persist

    service = create_service(provider, repository)

    await service.generate(request_payload)

    assert events == ["inference", "commit"]


async def test_response_waits_for_persistence(
    provider,
    repository,
    request_payload,
):
    entered = asyncio.Event()
    release = asyncio.Event()

    async def persist(record):
        entered.set()
        await release.wait()

    repository.save.side_effect = persist

    service = create_service(provider, repository)

    task = asyncio.create_task(service.generate(request_payload))

    try:
        await asyncio.wait_for(entered.wait(), timeout=1)

        assert not task.done()

        release.set()

        response = await asyncio.wait_for(task, timeout=1)

        assert response.product_id == request_payload.product_id

    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize(
    "changes",
    [
        {"outcome": CompletionOutcome.TOKEN_LIMIT},
        {"content": ""},
        {"content": "x" * 4001},
        {"content": "word " * 81},
        {"generation_fingerprint": None},
        {"generation_fingerprint": "invalid"},
    ],
)
async def test_invalid_generation_is_not_persisted(
    provider,
    repository,
    request_payload,
    result,
    changes,
):
    provider.generate.return_value = replace(result, **changes)

    service = create_service(provider, repository)

    with pytest.raises(GenerationOutputError):
        await service.generate(request_payload)

    repository.save.assert_not_awaited()


@pytest.mark.parametrize(
    "error_type",
    [
        PersistenceError,
        PersistenceUnavailableError,
        PersistenceTimeoutError,
        PersistenceCommitUnknownError,
    ],
)
async def test_persistence_failure_prevents_success(
    provider,
    repository,
    request_payload,
    error_type,
):
    repository.save.side_effect = error_type("Synthetic persistence failure")

    service = create_service(provider, repository)

    with pytest.raises(error_type):
        await service.generate(request_payload)

    provider.generate.assert_awaited_once()
    repository.save.assert_awaited_once()


async def test_persistence_deadline(
    provider,
    repository,
    request_payload,
):
    async def persist(record):
        await asyncio.Event().wait()

    repository.save.side_effect = persist

    service = create_service(
        provider,
        repository,
        timeout=0.01,
    )

    with pytest.raises(PersistenceCommitUnknownError):
        await service.generate(request_payload)

    repository.save.assert_awaited_once()


@pytest.mark.parametrize(
    "timeout",
    [0, -1, float("inf"), float("nan")],
)
def test_invalid_persistence_timeout(provider, timeout):
    with pytest.raises(ValueError):
        create_service(provider, timeout=timeout)
