"""Application service for retail product description generation."""

import asyncio
import math
import time
from datetime import UTC, datetime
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
    PersistenceCommitUnknownError,
)
from genai_platform.domain.generation_record import GenerationRecord
from genai_platform.domain.generation_repository import GenerationRepository
from genai_platform.domain.inference import InferenceProvider


class GenerationService:
    """Orchestrate product description generation."""

    def __init__(
        self,
        provider: InferenceProvider,
        prompt_builder: ProductDescriptionPromptBuilder,
        timeout_seconds: float = 75.0,
        *,
        repository: GenerationRepository | None = None,
        persistence_timeout_seconds: float = 15.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Generation timeout must be positive")

        if (
            not math.isfinite(persistence_timeout_seconds)
            or persistence_timeout_seconds <= 0
        ):
            raise ValueError("Persistence timeout must be positive and finite")

        self._repository = repository
        self._persistence_timeout_seconds = persistence_timeout_seconds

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

        generation_id = uuid4()

        if self._repository is not None:
            try:
                record = GenerationRecord.from_inference(
                    generation_id=generation_id,
                    product_id=request.product_id,
                    request=inference_request,
                    result=result,
                    generation_latency_ms=latency_ms,
                    created_at=datetime.now(UTC),
                )
            except ValueError:
                raise GenerationOutputError(
                    "Generation metadata does not satisfy persistence requirements"
                ) from None

            try:
                async with asyncio.timeout(self._persistence_timeout_seconds):
                    await self._repository.save(record)
            except TimeoutError:
                raise PersistenceCommitUnknownError(
                    "Persistence deadline exceeded; commit outcome unknown"
                ) from None

        return ProductDescriptionResponse(
            generation_id=generation_id,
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
