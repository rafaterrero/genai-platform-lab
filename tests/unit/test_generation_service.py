"""Unit tests for the product generation application service."""

import asyncio
from dataclasses import replace
from uuid import UUID

import pytest

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.application.generation_service import (
    GenerationService,
)
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.domain.enums import CacheStatus, CompletionOutcome
from genai_platform.domain.exceptions import (
    GenerationOutputError,
    GenerationTimeoutError,
    InferenceUnavailableError,
)
from genai_platform.domain.inference import (
    InferenceRequest,
    InferenceResult,
)
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)


class FakeProvider:
    """In-memory inference provider for application tests."""

    def __init__(self, result):
        self.result = result
        self.requests = []

    async def generate(
        self,
        request: InferenceRequest,
    ) -> InferenceResult:
        self.requests.append(request)
        return self.result

    async def health(self) -> bool:
        return True


class SlowProvider(FakeProvider):
    async def generate(self, request):
        await asyncio.sleep(1)
        return self.result


class FailingProvider(FakeProvider):
    async def generate(self, request):
        raise InferenceUnavailableError("Synthetic provider failure")


@pytest.fixture
def product():
    return ProductDescriptionRequest(
        product_id="SKU-000123",
        name="Sterling Silver Bracelet",
        category="jewellery",
        attributes={
            "material": "sterling silver",
            "length_cm": 19,
        },
        max_words=80,
    )


@pytest.fixture
def inference_result():
    return InferenceResult(
        content="An elegant sterling silver bracelet.",
        provenance=ModelProvenance(
            configured=ModelIdentity(
                provider="test-provider",
                profile_id="test-profile",
                model_id="synthetic-test-model",
                serving_id="synthetic-test-model",
            ),
            reported_model="synthetic-test-model",
        ),
        finish_reason="stop",
        outcome=CompletionOutcome.COMPLETED,
        input_tokens=100,
        output_tokens=12,
        latency_ms=500.0,
    )


@pytest.fixture
def builder():
    return ProductDescriptionPromptBuilder()


async def test_successful_generation(
    product,
    inference_result,
    builder,
):
    provider = FakeProvider(inference_result)
    service = GenerationService(provider, builder)

    result = await service.generate(product)

    assert isinstance(result.generation_id, UUID)
    assert result.product_id == product.product_id
    assert result.description == inference_result.content

    assert result.metadata.model == inference_result.model
    assert result.metadata.prompt_version == builder.version
    assert result.metadata.cache_status == CacheStatus.DISABLED
    assert result.metadata.input_tokens == 100
    assert result.metadata.output_tokens == 12
    assert result.metadata.latency_ms >= 0

    assert len(provider.requests) == 1


async def test_unique_generation_identifiers(
    product,
    inference_result,
    builder,
):
    service = GenerationService(
        FakeProvider(inference_result),
        builder,
    )

    first = await service.generate(product)
    second = await service.generate(product)

    assert first.generation_id != second.generation_id


@pytest.mark.parametrize(
    "finish_reason",
    ["length", "error", "content_filter"],
)
async def test_incomplete_generation(
    product,
    inference_result,
    builder,
    finish_reason,
):
    result = replace(
        inference_result,
        finish_reason=finish_reason,
        outcome=CompletionOutcome.UNKNOWN,
    )

    service = GenerationService(
        FakeProvider(result),
        builder,
    )

    with pytest.raises(GenerationOutputError):
        await service.generate(product)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "   ",
        "x" * 4001,
        "word " * 81,
    ],
)
async def test_invalid_generated_content(
    product,
    inference_result,
    builder,
    content,
):
    result = replace(
        inference_result,
        content=content,
    )

    service = GenerationService(
        FakeProvider(result),
        builder,
    )

    with pytest.raises(GenerationOutputError):
        await service.generate(product)


async def test_whitespace_normalization(
    product,
    inference_result,
    builder,
):
    result = replace(
        inference_result,
        content="  An elegant bracelet.  ",
    )

    service = GenerationService(
        FakeProvider(result),
        builder,
    )

    response = await service.generate(product)

    assert response.description == "An elegant bracelet."


async def test_provider_failure_propagation(
    product,
    inference_result,
    builder,
):
    service = GenerationService(
        FailingProvider(inference_result),
        builder,
    )

    with pytest.raises(InferenceUnavailableError):
        await service.generate(product)


async def test_generation_deadline(
    product,
    inference_result,
    builder,
):
    service = GenerationService(
        SlowProvider(inference_result),
        builder,
        timeout_seconds=0.01,
    )

    with pytest.raises(GenerationTimeoutError):
        await service.generate(product)


def test_invalid_timeout(
    inference_result,
    builder,
):
    with pytest.raises(ValueError):
        GenerationService(
            FakeProvider(inference_result),
            builder,
            timeout_seconds=0,
        )
