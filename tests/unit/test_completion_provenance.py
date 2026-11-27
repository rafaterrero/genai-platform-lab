"""Validate normalized outcomes and model provenance."""

from dataclasses import replace

import httpx
import pytest

from genai_platform.api.schemas import ProductDescriptionRequest
from genai_platform.application.generation_service import GenerationService
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.config import Settings
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    GenerationOutputError,
    InferenceResponseError,
)
from genai_platform.domain.inference import InferenceRequest
from genai_platform.domain.model_identity import ModelProvenance
from genai_platform.infrastructure.inference.vllm import VLLMProvider


async def generate_result(
    finish_reason="stop",
    reported_model="retail-description-model",
):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "model": reported_model,
                "choices": [
                    {
                        "message": {"content": "Generated description"},
                        "finish_reason": finish_reason,
                    }
                ],
                "usage": {
                    "prompt_tokens": 20,
                    "completion_tokens": 3,
                },
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="http://localhost:18000",
    ) as client:
        provider = VLLMProvider(client, Settings())

        return await provider.generate(InferenceRequest(messages=()))


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("stop", CompletionOutcome.COMPLETED),
        ("length", CompletionOutcome.TOKEN_LIMIT),
        ("content_filter", CompletionOutcome.FILTERED),
        ("tool_calls", CompletionOutcome.TOOL_CALL),
        ("function_call", CompletionOutcome.TOOL_CALL),
        ("abort", CompletionOutcome.CANCELLED),
        ("cancelled", CompletionOutcome.CANCELLED),
        ("unexpected", CompletionOutcome.UNKNOWN),
    ],
)
async def test_normalized_completion(reason, expected):
    result = await generate_result(finish_reason=reason)

    assert result.outcome is expected
    assert result.finish_reason == reason


async def test_reported_model_mismatch():
    with pytest.raises(
        InferenceResponseError,
        match="Reported model does not match",
    ):
        await generate_result(reported_model="unexpected-model")


async def test_effective_provenance():
    result = await generate_result()

    assert isinstance(result.provenance, ModelProvenance)

    assert result.provenance.configured == (Settings().model_profile().identity)

    assert result.provenance.reported_model == ("retail-description-model")

    assert result.provenance.verified_revision is None
    assert result.provenance.revision_evidence is None

    assert result.model == (result.provenance.configured.model_id)


class SyntheticProvider:
    """Independent provider used to validate domain semantics."""

    def __init__(self, result):
        self.result = result

    async def generate(self, request):
        return self.result

    async def health(self):
        return True


def product_request():
    return ProductDescriptionRequest(
        product_id="SKU-000123",
        name="Sterling Silver Bracelet",
        category="jewellery",
        attributes={"material": "sterling silver"},
        language="en-GB",
        tone="elegant",
        max_words=80,
    )


async def test_business_logic_accepts_normalized_completion():
    result = await generate_result()

    result = replace(
        result,
        finish_reason="provider-specific-success",
        outcome=CompletionOutcome.COMPLETED,
    )

    service = GenerationService(
        provider=SyntheticProvider(result),
        prompt_builder=ProductDescriptionPromptBuilder(),
    )

    response = await service.generate(product_request())

    assert response.description == "Generated description"


@pytest.mark.parametrize(
    "outcome",
    [
        CompletionOutcome.TOKEN_LIMIT,
        CompletionOutcome.FILTERED,
        CompletionOutcome.TOOL_CALL,
        CompletionOutcome.CANCELLED,
        CompletionOutcome.UNKNOWN,
    ],
)
async def test_business_logic_rejects_incomplete_outcomes(outcome):
    result = await generate_result()

    result = replace(
        result,
        finish_reason="stop",
        outcome=outcome,
    )

    service = GenerationService(
        provider=SyntheticProvider(result),
        prompt_builder=ProductDescriptionPromptBuilder(),
    )

    with pytest.raises(GenerationOutputError):
        await service.generate(product_request())
