"""Application service for retail product description generation."""

import asyncio
import time
from uuid import uuid4

from genai_platform.api.schemas import (
    GenerationMetadata,
    ProductDescriptionRequest,
    ProductDescriptionResponse,
)
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.domain.enums import CacheStatus, CompletionOutcome
from genai_platform.domain.exceptions import (
    GenerationOutputError,
    GenerationTimeoutError,
)
from genai_platform.domain.inference import InferenceProvider


class GenerationService:
    """Orchestrate product description generation."""

    def __init__(
        self,
        provider: InferenceProvider,
        prompt_builder: ProductDescriptionPromptBuilder,
        timeout_seconds: float = 75.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Generation timeout must be positive")

        self._provider = provider
        self._prompt_builder = prompt_builder
        self._timeout_seconds = timeout_seconds

    async def generate(
        self,
        request: ProductDescriptionRequest,
    ) -> ProductDescriptionResponse:
        """Generate and validate a product description."""

        started = time.perf_counter()

        try:
            async with asyncio.timeout(self._timeout_seconds):
                inference_request = self._prompt_builder.build(request)

                result = await self._provider.generate(inference_request)

        except TimeoutError:
            raise GenerationTimeoutError(
                "Generation exceeded its execution deadline"
            ) from None

        if result.outcome is not CompletionOutcome.COMPLETED:
            raise GenerationOutputError("Model generation did not complete normally")

        description = result.content.strip()

        if not description:
            raise GenerationOutputError("Generated description is empty")

        if len(description) > 4000:
            raise GenerationOutputError("Generated description exceeds character limit")

        word_count = len(description.split())

        if word_count > request.max_words:
            raise GenerationOutputError("Generated description exceeds word limit")

        latency_ms = (time.perf_counter() - started) * 1000

        return ProductDescriptionResponse(
            generation_id=uuid4(),
            product_id=request.product_id,
            description=description,
            metadata=GenerationMetadata(
                model=result.model,
                prompt_version=self._prompt_builder.version,
                cache_status=CacheStatus.DISABLED,
                latency_ms=latency_ms,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            ),
        )
