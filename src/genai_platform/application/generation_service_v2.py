"""Cache-aware generation and independent durable delivery orchestration."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from genai_platform.api.schemas_v2 import (
    GenerationMetadataV2,
    ProductDescriptionRequestV2,
    ProductDescriptionResponseV2,
)
from genai_platform.application.distributed_single_flight import (
    DistributedSingleFlight,
)
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.application.single_flight import SingleFlightCoordinator
from genai_platform.domain.cache_identity import CacheContext, build_cache_key
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    GenerationOutputError,
    GenerationTimeoutError,
    PersistenceCommitUnknownError,
)
from genai_platform.domain.generation_cache import (
    CachedGeneration,
    CacheUnavailableError,
    GenerationCache,
    SharedGenerationCache,
)
from genai_platform.domain.generation_delivery import (
    DeliveryCacheStatus,
    GenerationDelivery,
)
from genai_platform.domain.generation_delivery_repository import (
    GenerationDeliveryRepository,
)
from genai_platform.domain.generation_record import GenerationRecord
from genai_platform.domain.generation_repository import GenerationRepository
from genai_platform.domain.inference import (
    InferenceProvider,
    InferenceRequest,
    InferenceResult,
)
from genai_platform.domain.prepared_inference import (
    PreparedInference,
    PreparedInferenceProvider,
)
from genai_platform.tracing import traced

type Resolution = tuple[CachedGeneration, DeliveryCacheStatus]


class GenerationServiceV2:
    """Generate or reuse content without weakening persistence guarantees."""

    def __init__(
        self,
        provider: InferenceProvider,
        prompt_builder: ProductDescriptionPromptBuilder,
        coordinator: SingleFlightCoordinator[Resolution],
        *,
        cache: GenerationCache | None = None,
        l2_cache: SharedGenerationCache | None = None,
        distributed: DistributedSingleFlight[Resolution] | None = None,
        cache_context: CacheContext | None = None,
        deployment_reuse_authorized: bool = False,
        generation_repository: GenerationRepository | None = None,
        delivery_repository: GenerationDeliveryRepository | None = None,
        generation_timeout_seconds: float = 75.0,
        persistence_timeout_seconds: float = 15.0,
    ) -> None:
        if (generation_repository is None) != (delivery_repository is None):
            raise ValueError("Both persistence repositories are required")

        if cache_context is not None and (
            cache_context.persistence_enabled != (generation_repository is not None)
        ):
            raise ValueError("Cache persistence context mismatch")

        self._provider = provider
        self._builder = prompt_builder
        self._coordinator = coordinator
        self._cache = cache
        self._l2 = l2_cache
        self._distributed = distributed
        self._context = cache_context
        self._reuse_authorized = deployment_reuse_authorized
        self._generations = generation_repository
        self._deliveries = delivery_repository
        self._generation_timeout = generation_timeout_seconds
        self._persistence_timeout = persistence_timeout_seconds

    async def _persist(self, operation: Awaitable[None]) -> None:
        try:
            async with asyncio.timeout(self._persistence_timeout):
                await operation
        except TimeoutError:
            raise PersistenceCommitUnknownError(
                "Persistence deadline exceeded; commit outcome unknown"
            ) from None

    async def _generate_original(
        self,
        request: InferenceRequest,
        product_id: str,
        max_words: int,
        infer: Callable[[], Awaitable[InferenceResult]],
        prepared: PreparedInference | None = None,
    ) -> CachedGeneration:
        started = time.perf_counter()

        try:
            async with asyncio.timeout(self._generation_timeout):
                result = await infer()
        except TimeoutError:
            raise GenerationTimeoutError("Generation deadline exceeded") from None

        if result.outcome is not CompletionOutcome.COMPLETED:
            raise GenerationOutputError("Incomplete generation")

        description = result.content.strip()

        if (
            not description
            or len(description) > 4000
            or len(description.split()) > max_words
        ):
            raise GenerationOutputError("Invalid generated description")

        result = replace(result, content=description)

        try:
            entry = CachedGeneration(
                generation_id=uuid4(),
                result=result,
            )

            if prepared is not None and (
                result.generation_fingerprint != prepared.generation_fingerprint
                or result.provenance.configured != prepared.identity
            ):
                raise ValueError("Effective inference identity mismatch")

            if self._generations is not None:
                record = GenerationRecord.from_inference(
                    generation_id=entry.generation_id,
                    product_id=product_id,
                    request=request,
                    result=result,
                    generation_latency_ms=(time.perf_counter() - started) * 1000,
                    created_at=datetime.now(UTC),
                )
        except ValueError:
            raise GenerationOutputError(
                "Invalid generation identity or metadata"
            ) from None

        if self._generations is not None:
            await self._persist(self._generations.save(record))

        return entry

    @traced("cache.l1.lookup")
    async def _lookup(
        self,
        cache: GenerationCache,
        key: str,
        prepared: PreparedInference,
        max_words: int,
    ) -> CachedGeneration | None:
        try:
            entry = await cache.get(key)
        except CacheUnavailableError:
            return None

        return self._validate_entry(entry, prepared, max_words)

    @staticmethod
    def _validate_entry(
        entry: CachedGeneration | None,
        prepared: PreparedInference,
        max_words: int,
    ) -> CachedGeneration | None:
        if not isinstance(entry, CachedGeneration):
            return None

        result = entry.result

        if (
            result.generation_fingerprint != prepared.generation_fingerprint
            or result.provenance.configured != prepared.identity
            or len(result.content.split()) > max_words
        ):
            return None

        return entry

    @traced("generation.resolve")
    async def _resolve(
        self,
        request: InferenceRequest,
        product_id: str,
        max_words: int,
    ) -> Resolution:
        cache = self._cache
        provider = self._provider

        if cache is None or not isinstance(provider, PreparedInferenceProvider):
            entry = await self._generate_original(
                request,
                product_id,
                max_words,
                lambda: provider.generate(request),
            )

            return entry, DeliveryCacheStatus.DISABLED

        prepared = provider.prepare(request)

        key = build_cache_key(
            prepared,
            context=self._context,
            deployment_reuse_authorized=self._reuse_authorized,
        )

        async def generate():
            return await self._generate_original(
                request,
                product_id,
                max_words,
                lambda: provider.execute(prepared),
                prepared,
            )

        if key is None:
            return await generate(), DeliveryCacheStatus.DISABLED

        existing = await self._lookup(cache, key, prepared, max_words)

        if existing is not None:
            return existing, DeliveryCacheStatus.L1_HIT

        async def lookup_shared() -> Resolution | None:
            shared = await self._l2.get(key)

            if shared is None:
                return None

            candidate, deadline = shared

            entry = self._validate_entry(candidate, prepared, max_words)

            if entry is None:
                return None

            await cache.put_until(key, entry, deadline)

            return entry, DeliveryCacheStatus.L2_HIT

        async def produce() -> Resolution:
            entry = await generate()

            if self._l2 is not None:
                try:
                    await self._l2.put(key, entry)
                except CacheUnavailableError:
                    pass

            try:
                await cache.put(key, entry)
            except CacheUnavailableError:
                pass

            return entry, DeliveryCacheStatus.MISS

        @traced("coordination.producer")
        async def producer() -> Resolution:
            existing = await self._lookup(cache, key, prepared, max_words)

            if existing is not None:
                return existing, DeliveryCacheStatus.L1_HIT

            if self._l2 is None:
                return await produce()

            if self._distributed is not None:
                return await self._distributed.run(key, lookup_shared, produce)

            try:
                shared = await lookup_shared()
            except CacheUnavailableError:
                shared = None

            if shared is not None:
                return shared

            return await produce()

        try:
            (entry, status), joined = await self._coordinator.run(key, producer)
        except TimeoutError:
            raise GenerationTimeoutError(
                "Shared generation deadline exceeded"
            ) from None

        if joined and status is DeliveryCacheStatus.MISS:
            status = DeliveryCacheStatus.COALESCED

        return entry, status

    async def generate(
        self,
        request: ProductDescriptionRequestV2,
    ) -> ProductDescriptionResponseV2:
        started = time.perf_counter()

        product_id = request.product_id
        inference_request = self._builder.build(request)

        entry, status = await self._resolve(
            inference_request,
            product_id,
            request.max_words,
        )

        result = entry.result

        delivery = GenerationDelivery(
            delivery_id=uuid4(),
            generation_id=entry.generation_id,
            product_id=product_id,
            cache_status=status,
            pre_persistence_latency_ms=(time.perf_counter() - started) * 1000,
            created_at=datetime.now(UTC),
        )

        reused = status in {
            DeliveryCacheStatus.L1_HIT,
            DeliveryCacheStatus.L2_HIT,
            DeliveryCacheStatus.COALESCED,
        }

        response = ProductDescriptionResponseV2(
            generation_id=entry.generation_id,
            delivery_id=delivery.delivery_id,
            product_id=product_id,
            description=result.content,
            metadata=GenerationMetadataV2(
                model=result.model,
                prompt_version=self._builder.version,
                cache_status=status,
                pre_persistence_latency_ms=(delivery.pre_persistence_latency_ms),
                input_tokens=0 if reused else result.input_tokens,
                output_tokens=0 if reused else result.output_tokens,
                original_input_tokens=result.input_tokens,
                original_output_tokens=result.output_tokens,
                original_inference_latency_ms=result.latency_ms,
                generation_fingerprint=result.generation_fingerprint,
                provenance=result.provenance,
            ),
        )

        if self._deliveries is not None:
            await self._persist(self._deliveries.save(delivery))

        return response
