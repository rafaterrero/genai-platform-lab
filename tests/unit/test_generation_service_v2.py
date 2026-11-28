"""Validate cache-aware generation and durable delivery."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from genai_platform.api.schemas_v2 import ProductDescriptionRequestV2
from genai_platform.application.generation_service_v2 import GenerationServiceV2
from genai_platform.application.prompt_builder import ProductDescriptionPromptBuilder
from genai_platform.application.single_flight import SingleFlightCoordinator
from genai_platform.domain.cache_identity import CacheContext
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.exceptions import (
    GenerationOutputError,
    GenerationTimeoutError,
    PersistenceCommitUnknownError,
    PersistenceError,
)
from genai_platform.domain.generation_cache import (
    CachedGeneration,
    CacheUnavailableError,
    GenerationCache,
)
from genai_platform.domain.generation_delivery import DeliveryCacheStatus as Status
from genai_platform.domain.inference import InferenceResult
from genai_platform.domain.model_identity import ModelIdentity, ModelProvenance
from genai_platform.domain.prepared_inference import PreparedInference
from genai_platform.infrastructure.caching.memory import InMemoryGenerationCache


class Provider:
    def __init__(self):
        self.identity = ModelIdentity(
            provider="synthetic",
            profile_id="retail-fast",
            model_id="synthetic-model",
            serving_id="synthetic-model",
            configured_revision="revision-v1",
            deployment_version="deployment-v1",
        )
        self.execute = AsyncMock(side_effect=self.result)
        self.generate = AsyncMock(side_effect=self.legacy)
        self.health = AsyncMock(return_value=True)

    def prepare(self, request):
        return PreparedInference.from_payload(
            identity=self.identity,
            request=request,
            adapter_version="synthetic-v1",
            effective_payload={"temperature": request.temperature},
            owner=self,
        )

    async def result(self, prepared):
        return InferenceResult(
            content="Generated product description.",
            provenance=ModelProvenance(configured=self.identity),
            outcome=CompletionOutcome.COMPLETED,
            finish_reason="stop",
            input_tokens=277,
            output_tokens=34,
            latency_ms=380.0,
            generation_fingerprint=prepared.generation_fingerprint,
        )

    async def legacy(self, request):
        return await self.execute(self.prepare(request))


@pytest.fixture
def payload():
    return ProductDescriptionRequestV2(
        product_id="SKU-A",
        name="Sterling Silver Bracelet",
        category="jewellery",
        attributes={"material": "silver"},
    )


@pytest.fixture
async def harness():
    coordinators = []

    def make(**overrides):
        provider = Provider()
        generations = AsyncMock()
        deliveries = AsyncMock()
        builder = ProductDescriptionPromptBuilder()

        options = {
            "provider": provider,
            "prompt_builder": builder,
            "coordinator": SingleFlightCoordinator(),
            "cache": InMemoryGenerationCache(),
            "cache_context": CacheContext(
                authorization_scope="laboratory",
                persistence_enabled=True,
                persistence_namespace="database-v1",
            ),
            "deployment_reuse_authorized": True,
            "generation_repository": generations,
            "delivery_repository": deliveries,
            "generation_timeout_seconds": 1.0,
            "persistence_timeout_seconds": 1.0,
        }

        options.update(overrides)
        coordinators.append(options["coordinator"])

        return SimpleNamespace(
            service=GenerationServiceV2(**options),
            provider=provider,
            cache=options["cache"],
            coordinator=options["coordinator"],
            generations=generations,
            deliveries=deliveries,
            builder=builder,
        )

    yield make

    for coordinator in coordinators:
        await coordinator.close()


async def test_miss_hit_and_delivery(harness, payload):
    h = harness()
    events = []

    async def save_generation(record):
        assert h.cache.statistics().entries == 0
        events.append("generation")

    async def save_delivery(record):
        assert h.cache.statistics().entries == 1
        events.append("delivery")

    h.generations.save.side_effect = save_generation
    h.deliveries.save.side_effect = save_delivery

    first = await h.service.generate(payload)
    second = await h.service.generate(
        payload.model_copy(update={"product_id": "SKU-B"})
    )

    assert first.metadata.cache_status is Status.MISS
    assert second.metadata.cache_status is Status.L1_HIT
    assert first.generation_id == second.generation_id
    assert first.delivery_id != second.delivery_id
    assert second.product_id == "SKU-B"
    assert first.description == second.description
    assert first.metadata.output_tokens == 34
    assert second.metadata.output_tokens == 0
    assert second.metadata.input_tokens == 0
    assert second.metadata.original_output_tokens == 34
    assert first.metadata.provenance == second.metadata.provenance

    assert events == ["generation", "delivery", "delivery"]

    h.provider.execute.assert_awaited_once()
    h.generations.save.assert_awaited_once()
    assert h.deliveries.save.await_count == 2

    records = [call.args[0] for call in h.deliveries.save.await_args_list]
    assert {record.product_id for record in records} == {"SKU-A", "SKU-B"}
    assert {record.generation_id for record in records} == {first.generation_id}


@pytest.mark.parametrize("mode", ["no_cache", "no_context", "unauthorized", "legacy"])
async def test_cache_bypass(harness, payload, mode):
    options = {}

    if mode == "no_cache":
        options["cache"] = None
    elif mode == "no_context":
        options["cache_context"] = None
    elif mode == "unauthorized":
        options["deployment_reuse_authorized"] = False
    else:
        provider = Provider()
        options["provider"] = SimpleNamespace(
            generate=provider.generate, health=provider.health
        )

    h = harness(**options)

    first = await h.service.generate(payload)
    second = await h.service.generate(payload)

    assert first.metadata.cache_status is Status.DISABLED
    assert second.metadata.cache_status is Status.DISABLED
    assert first.generation_id != second.generation_id
    assert h.generations.save.await_count == 2
    assert h.deliveries.save.await_count == 2


async def test_without_persistence(harness, payload):
    h = harness(
        generation_repository=None,
        delivery_repository=None,
        cache_context=CacheContext(
            authorization_scope="laboratory",
            persistence_enabled=False,
            persistence_namespace="ephemeral-v1",
        ),
    )
    first = await h.service.generate(payload)
    second = await h.service.generate(payload)

    assert first.metadata.cache_status is Status.MISS
    assert second.metadata.cache_status is Status.L1_HIT
    h.provider.execute.assert_awaited_once()


@pytest.mark.parametrize("missing", ["generation_repository", "delivery_repository"])
def test_incomplete_repositories(harness, missing):
    with pytest.raises(ValueError, match="Both persistence"):
        harness(**{missing: None})


def test_context_mismatch(harness):
    with pytest.raises(ValueError, match="context mismatch"):
        harness(
            cache_context=CacheContext(
                authorization_scope="laboratory",
                persistence_enabled=False,
                persistence_namespace="ephemeral-v1",
            )
        )


async def test_sixteen_concurrent_deliveries(harness, payload):
    h = harness()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def infer(prepared):
        entered.set()
        await release.wait()
        return await h.provider.result(prepared)

    h.provider.execute.side_effect = infer

    tasks = [
        asyncio.create_task(
            h.service.generate(
                payload.model_copy(update={"product_id": f"SKU-{index}"})
            )
        )
        for index in range(16)
    ]

    try:
        await asyncio.wait_for(entered.wait(), 1)
        await asyncio.sleep(0)
        assert h.coordinator.active_consumers == 16

        release.set()
        results = await asyncio.wait_for(asyncio.gather(*tasks), 2)
    finally:
        release.set()
        await asyncio.gather(*tasks, return_exceptions=True)

    assert len({item.generation_id for item in results}) == 1
    assert len({item.delivery_id for item in results}) == 16
    assert len({item.product_id for item in results}) == 16

    statuses = [item.metadata.cache_status for item in results]
    assert statuses.count(Status.MISS) == 1
    assert statuses.count(Status.COALESCED) == 15
    assert sum(item.metadata.output_tokens for item in results) == 34

    h.provider.execute.assert_awaited_once()
    h.generations.save.assert_awaited_once()
    assert h.deliveries.save.await_count == 16


async def test_failed_original_commit(harness, payload):
    h = harness()
    h.generations.save.side_effect = PersistenceCommitUnknownError

    with pytest.raises(PersistenceCommitUnknownError):
        await h.service.generate(payload)

    assert h.cache.statistics().entries == 0
    h.deliveries.save.assert_not_awaited()

    h.generations.save.side_effect = None
    response = await h.service.generate(payload)

    assert response.metadata.cache_status is Status.MISS
    assert h.provider.execute.await_count == 2


async def test_failed_delivery(harness, payload):
    h = harness()
    h.deliveries.save.side_effect = PersistenceError

    with pytest.raises(PersistenceError):
        await h.service.generate(payload)

    assert h.cache.statistics().entries == 1
    h.deliveries.save.side_effect = None

    response = await h.service.generate(payload)

    assert response.metadata.cache_status is Status.L1_HIT
    h.provider.execute.assert_awaited_once()
    h.generations.save.assert_awaited_once()


@pytest.mark.parametrize(
    "changes",
    [
        {"outcome": CompletionOutcome.TOKEN_LIMIT},
        {"content": ""},
        {"content": "x" * 4001},
        {"content": "word " * 81},
        {"generation_fingerprint": None},
        {"generation_fingerprint": "f" * 64},
        {"finish_reason": " invalid "},
        {"output_tokens": -1},
    ],
)
async def test_invalid_result(harness, payload, changes):
    h = harness()

    async def infer(prepared):
        return replace(await h.provider.result(prepared), **changes)

    h.provider.execute.side_effect = infer

    with pytest.raises(GenerationOutputError):
        await h.service.generate(payload)

    h.generations.save.assert_not_awaited()
    h.deliveries.save.assert_not_awaited()
    assert h.cache.statistics().entries == 0


async def test_wrong_provider_identity(harness, payload):
    h = harness()

    async def infer(prepared):
        result = await h.provider.result(prepared)
        return replace(
            result,
            provenance=ModelProvenance(
                configured=replace(
                    h.provider.identity, configured_revision="revision-v2"
                )
            ),
        )

    h.provider.execute.side_effect = infer

    with pytest.raises(GenerationOutputError):
        await h.service.generate(payload)

    h.generations.save.assert_not_awaited()
    h.deliveries.save.assert_not_awaited()


@pytest.mark.parametrize("phase", ["inference", "generation", "delivery"])
async def test_deadlines(harness, payload, phase):
    h = harness(
        generation_timeout_seconds=0.01,
        persistence_timeout_seconds=0.01,
    )

    async def blocked(*args):
        await asyncio.Event().wait()

    if phase == "inference":
        h.provider.execute.side_effect = blocked
        expected = GenerationTimeoutError
    elif phase == "generation":
        h.generations.save.side_effect = blocked
        expected = PersistenceCommitUnknownError
    else:
        h.deliveries.save.side_effect = blocked
        expected = PersistenceCommitUnknownError

    with pytest.raises(expected):
        await h.service.generate(payload)


async def test_shared_deadline(harness, payload):
    h = harness(coordinator=SingleFlightCoordinator(timeout_seconds=0.01))

    async def blocked(*args):
        await asyncio.Event().wait()

    h.provider.execute.side_effect = blocked

    with pytest.raises(GenerationTimeoutError, match="Shared"):
        await h.service.generate(payload)


async def test_cache_unavailable(harness, payload):
    cache = AsyncMock(spec=GenerationCache)
    cache.get.side_effect = CacheUnavailableError
    cache.put.side_effect = CacheUnavailableError

    h = harness(cache=cache)
    response = await h.service.generate(payload)

    assert response.metadata.cache_status is Status.MISS
    h.generations.save.assert_awaited_once()
    h.deliveries.save.assert_awaited_once()


async def test_rejected_admission(harness, payload):
    h = harness(cache=InMemoryGenerationCache(max_bytes=1))
    response = await h.service.generate(payload)

    assert response.metadata.cache_status is Status.MISS
    assert h.cache.statistics().entries == 0
    assert h.cache.statistics().rejected == 1
    h.deliveries.save.assert_awaited_once()


@pytest.mark.parametrize("mismatch", ["fingerprint", "model", "word_count", "none"])
async def test_cache_entry_validation(harness, payload, mismatch):
    cache = AsyncMock(spec=GenerationCache)
    h = harness(cache=cache)

    prepared = h.provider.prepare(h.builder.build(payload))
    result = await h.provider.result(prepared)

    if mismatch == "fingerprint":
        result = replace(result, generation_fingerprint="f" * 64)
    elif mismatch == "model":
        result = replace(
            result,
            provenance=ModelProvenance(
                configured=replace(h.provider.identity, model_id="different-model")
            ),
        )
    elif mismatch == "word_count":
        result = replace(result, content=" ".join(["word"] * 81))

    entry = CachedGeneration(uuid4(), result)
    cache.get.return_value = None if mismatch == "none" else entry

    response = await h.service.generate(payload)

    assert response.metadata.cache_status is Status.MISS
    h.provider.execute.assert_awaited_once()


async def test_producer_rechecks_cache(harness, payload):
    cache = AsyncMock(spec=GenerationCache)
    h = harness(cache=cache)

    prepared = h.provider.prepare(h.builder.build(payload))
    result = await h.provider.result(prepared)
    entry = CachedGeneration(uuid4(), result)

    cache.get.side_effect = [None, entry]

    response = await h.service.generate(payload)

    assert response.generation_id == entry.generation_id
    assert response.metadata.cache_status is Status.L1_HIT
    h.provider.execute.assert_not_awaited()
    h.generations.save.assert_not_awaited()
    h.deliveries.save.assert_awaited_once()


async def test_l2_shared_hit_promotes_to_l1(harness, payload):
    import time

    shared = AsyncMock()
    h = harness(l2_cache=shared)

    prepared = h.provider.prepare(h.builder.build(payload))
    entry = CachedGeneration(
        uuid4(),
        await h.provider.result(prepared),
    )

    shared.get.return_value = (entry, time.monotonic() + 30)

    first = await h.service.generate(payload)
    second = await h.service.generate(payload)

    assert first.metadata.cache_status is Status.L2_HIT
    assert second.metadata.cache_status is Status.L1_HIT
    assert first.generation_id == second.generation_id
    assert first.delivery_id != second.delivery_id
    assert first.metadata.output_tokens == 0

    shared.get.assert_awaited_once()
    shared.put.assert_not_awaited()
    h.provider.execute.assert_not_awaited()
    h.generations.save.assert_not_awaited()
    assert h.deliveries.save.await_count == 2


@pytest.mark.parametrize("mode", ["miss", "corrupt", "unavailable"])
async def test_l2_fallback_and_publication(harness, payload, mode):
    import time

    shared = AsyncMock()
    shared.get.return_value = None

    h = harness(l2_cache=shared)

    if mode == "corrupt":
        prepared = h.provider.prepare(h.builder.build(payload))
        result = replace(
            await h.provider.result(prepared),
            generation_fingerprint="f" * 64,
        )
        shared.get.return_value = (
            CachedGeneration(uuid4(), result),
            time.monotonic() + 30,
        )
    elif mode == "unavailable":
        shared.get.side_effect = CacheUnavailableError
        shared.put.side_effect = CacheUnavailableError

    events = []

    async def persist(record):
        events.append("generation")

    async def publish(key, entry):
        assert events == ["generation"]
        events.append("publish")
        return True

    h.generations.save.side_effect = persist

    if mode != "unavailable":
        shared.put.side_effect = publish

    first = await h.service.generate(payload)
    second = await h.service.generate(payload)

    assert first.metadata.cache_status is Status.MISS
    assert second.metadata.cache_status is Status.L1_HIT

    shared.put.assert_awaited_once()
    h.generations.save.assert_awaited_once()
    h.provider.execute.assert_awaited_once()
    assert h.deliveries.save.await_count == 2


async def test_failed_original_never_published_to_l2(harness, payload):
    shared = AsyncMock()
    shared.get.return_value = None

    h = harness(l2_cache=shared)

    h.generations.save.side_effect = PersistenceCommitUnknownError

    with pytest.raises(PersistenceCommitUnknownError):
        await h.service.generate(payload)

    shared.put.assert_not_awaited()
    h.deliveries.save.assert_not_awaited()
