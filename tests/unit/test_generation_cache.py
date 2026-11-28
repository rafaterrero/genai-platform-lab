"""Validate reusable generation content and bounded local caching."""

from dataclasses import FrozenInstanceError, replace
from uuid import uuid4

import pytest

from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.generation_cache import CachedGeneration
from genai_platform.domain.inference import InferenceResult
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)
from genai_platform.infrastructure.caching.memory import (
    InMemoryGenerationCache,
    estimate_entry_bytes,
)

KEY_A = "a" * 64
KEY_B = "b" * 64
KEY_C = "c" * 64


class Clock:
    """Deterministic monotonic clock for expiration tests."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def cached():
    identity = ModelIdentity(
        provider="vllm",
        profile_id="retail-fast",
        model_id="synthetic-model",
        serving_id="synthetic-serving",
        configured_revision="revision-v1",
        deployment_version="deployment-v1",
    )

    return CachedGeneration(
        generation_id=uuid4(),
        result=InferenceResult(
            content="Generated product description.",
            provenance=ModelProvenance(
                configured=identity,
                reported_model="synthetic-serving",
            ),
            outcome=CompletionOutcome.COMPLETED,
            finish_reason="stop",
            input_tokens=277,
            output_tokens=34,
            latency_ms=380.0,
            generation_fingerprint="d" * 64,
        ),
    )


def test_cached_generation_identity(cached):
    assert cached.result.content
    assert cached.result.input_tokens == 277
    assert cached.result.output_tokens == 34
    assert cached.result.latency_ms == 380.0
    assert cached.result.provenance.verified_revision is None

    assert not hasattr(cached, "product_id")
    assert not hasattr(cached, "delivery_id")


def test_cached_generation_is_immutable(cached):
    with pytest.raises(FrozenInstanceError):
        cached.generation_id = uuid4()


def test_cached_content_is_not_in_repr(cached):
    assert cached.result.content not in repr(cached)


@pytest.mark.parametrize("value", [None, "", 42])
def test_invalid_generation_id(cached, value):
    with pytest.raises(ValueError, match="identifier"):
        replace(cached, generation_id=value)


def test_invalid_result(cached):
    with pytest.raises(ValueError, match="inference result"):
        replace(cached, result=None)


@pytest.mark.parametrize(
    "outcome",
    [value for value in CompletionOutcome if value is not CompletionOutcome.COMPLETED],
)
def test_incomplete_generations_are_rejected(cached, outcome):
    result = replace(cached.result, outcome=outcome)

    with pytest.raises(ValueError, match="completed"):
        replace(cached, result=result)


@pytest.mark.parametrize(
    "content",
    [None, "", " leading", "trailing ", "x" * 4001],
)
def test_invalid_cached_content(cached, content):
    result = replace(cached.result, content=content)

    with pytest.raises(ValueError, match="cached content"):
        replace(cached, result=result)


def test_invalid_provenance(cached):
    result = replace(cached.result, provenance=None)

    with pytest.raises(ValueError, match="provenance"):
        replace(cached, result=result)


@pytest.mark.parametrize(
    "fingerprint",
    [None, "", "a" * 63, "G" * 64],
)
def test_invalid_generation_fingerprint(cached, fingerprint):
    result = replace(
        cached.result,
        generation_fingerprint=fingerprint,
    )

    with pytest.raises(ValueError, match="fingerprint"):
        replace(cached, result=result)


@pytest.mark.parametrize("reason", [None, ""])
def test_invalid_finish_reason(cached, reason):
    result = replace(cached.result, finish_reason=reason)

    with pytest.raises(ValueError, match="finish reason"):
        replace(cached, result=result)


@pytest.mark.parametrize(
    "latency",
    [None, True, -1, float("nan"), float("inf")],
)
def test_invalid_inference_latency(cached, latency):
    result = replace(cached.result, latency_ms=latency)

    with pytest.raises(ValueError, match="inference latency"):
        replace(cached, result=result)


@pytest.mark.parametrize(
    "field",
    ["input_tokens", "output_tokens"],
)
@pytest.mark.parametrize("value", [-1, True, "12", 1.5])
def test_invalid_token_usage(cached, field, value):
    result = replace(cached.result, **{field: value})

    with pytest.raises(ValueError, match="token usage"):
        replace(cached, result=result)


def test_unknown_token_usage_is_preserved(cached):
    result = replace(
        cached.result,
        input_tokens=None,
        output_tokens=None,
    )

    entry = replace(cached, result=result)

    assert entry.result.input_tokens is None
    assert entry.result.output_tokens is None


@pytest.mark.parametrize(
    "field",
    ["max_entries", "max_bytes"],
)
@pytest.mark.parametrize("value", [0, -1, True, 1.5, None])
def test_invalid_capacity(field, value):
    with pytest.raises(ValueError):
        InMemoryGenerationCache(**{field: value})


@pytest.mark.parametrize(
    "ttl",
    [
        None,
        True,
        "300",
        0,
        -1,
        float("nan"),
        float("inf"),
        10**400,
    ],
)
def test_invalid_ttl(ttl):
    with pytest.raises(ValueError, match="TTL"):
        InMemoryGenerationCache(ttl_seconds=ttl)


@pytest.mark.parametrize(
    "key",
    [None, "", "a" * 63, "G" * 64],
)
async def test_invalid_key(cached, key):
    cache = InMemoryGenerationCache()

    with pytest.raises(ValueError, match="cache key"):
        await cache.get(key)

    with pytest.raises(ValueError, match="cache key"):
        await cache.put(key, cached)


async def test_invalid_entry():
    cache = InMemoryGenerationCache()

    with pytest.raises(ValueError, match="cache entry"):
        await cache.put(KEY_A, None)


async def test_initial_cache_miss():
    cache = InMemoryGenerationCache()

    assert await cache.get(KEY_A) is None

    stats = cache.statistics()

    assert stats.entries == 0
    assert stats.estimated_bytes == 0
    assert stats.hits == 0
    assert stats.misses == 1


async def test_cache_hit_preserves_original_generation(cached):
    cache = InMemoryGenerationCache()

    assert await cache.put(KEY_A, cached)
    assert await cache.get(KEY_A) is cached

    stats = cache.statistics()

    assert stats.entries == 1
    assert stats.hits == 1
    assert stats.misses == 0

    assert stats.estimated_bytes == estimate_entry_bytes(KEY_A, cached)


async def test_lru_eviction(cached):
    cache = InMemoryGenerationCache(max_entries=2)

    assert await cache.put(KEY_A, cached)
    assert await cache.put(KEY_B, cached)

    assert await cache.get(KEY_A) is cached

    assert await cache.put(KEY_C, cached)

    assert await cache.get(KEY_B) is None
    assert await cache.get(KEY_A) is cached
    assert await cache.get(KEY_C) is cached

    assert cache.statistics().entries == 2
    assert cache.statistics().evictions == 1


async def test_ttl_is_not_extended_by_reads(cached, clock):
    cache = InMemoryGenerationCache(
        ttl_seconds=10,
        clock=clock,
    )

    assert await cache.put(KEY_A, cached)

    clock.advance(9)

    assert await cache.get(KEY_A) is cached

    clock.advance(1)

    assert await cache.get(KEY_A) is None

    stats = cache.statistics()

    assert stats.entries == 0
    assert stats.estimated_bytes == 0
    assert stats.expirations == 1


async def test_expiration_order_is_independent_of_lru(cached, clock):
    cache = InMemoryGenerationCache(
        max_entries=2,
        ttl_seconds=10,
        clock=clock,
    )

    assert await cache.put(KEY_A, cached)

    clock.advance(5)

    assert await cache.put(KEY_B, cached)
    assert await cache.get(KEY_A) is cached

    clock.advance(5)

    assert await cache.put(KEY_C, cached)

    assert await cache.get(KEY_A) is None
    assert await cache.get(KEY_B) is cached
    assert await cache.get(KEY_C) is cached

    stats = cache.statistics()

    assert stats.expirations == 1
    assert stats.evictions == 0
    assert stats.entries == 2


async def test_replacement_renews_ttl(cached, clock):
    cache = InMemoryGenerationCache(
        ttl_seconds=10,
        clock=clock,
    )

    assert await cache.put(KEY_A, cached)

    clock.advance(5)

    replacement = replace(cached, generation_id=uuid4())

    assert await cache.put(KEY_A, replacement)

    clock.advance(5)

    assert await cache.get(KEY_A) is replacement
    assert cache.statistics().entries == 1
    assert cache.statistics().evictions == 0

    clock.advance(5)

    assert await cache.get(KEY_A) is None
    assert cache.statistics().expirations == 1


async def test_memory_budget_eviction(cached):
    size = estimate_entry_bytes(KEY_A, cached)

    cache = InMemoryGenerationCache(
        max_entries=10,
        max_bytes=size,
    )

    assert await cache.put(KEY_A, cached)
    assert await cache.put(KEY_B, cached)

    assert await cache.get(KEY_A) is None
    assert await cache.get(KEY_B) is cached

    stats = cache.statistics()

    assert stats.entries == 1
    assert stats.evictions == 1
    assert stats.estimated_bytes == size


async def test_oversized_entry_rejected_without_eviction(cached):
    size = estimate_entry_bytes(KEY_A, cached)

    cache = InMemoryGenerationCache(max_bytes=size)

    assert await cache.put(KEY_A, cached)

    oversized = replace(
        cached,
        result=replace(
            cached.result,
            content="x" * 4000,
        ),
    )

    assert not await cache.put(KEY_B, oversized)
    assert await cache.get(KEY_A) is cached
    assert await cache.get(KEY_B) is None

    stats = cache.statistics()

    assert stats.rejected == 1
    assert stats.evictions == 0
    assert stats.entries == 1
    assert stats.estimated_bytes == size


async def test_oversized_replacement_preserves_existing_entry(cached):
    cache = InMemoryGenerationCache(
        max_bytes=estimate_entry_bytes(KEY_A, cached),
    )

    assert await cache.put(KEY_A, cached)

    oversized = replace(
        cached,
        result=replace(cached.result, content="x" * 4000),
    )

    assert not await cache.put(KEY_A, oversized)
    assert await cache.get(KEY_A) is cached
    assert cache.statistics().rejected == 1


async def test_statistics_removes_expired_entries(cached, clock):
    cache = InMemoryGenerationCache(
        ttl_seconds=10,
        clock=clock,
    )

    assert await cache.put(KEY_A, cached)

    clock.advance(10)

    stats = cache.statistics()

    assert stats.entries == 0
    assert stats.estimated_bytes == 0
    assert stats.expirations == 1


async def test_clear_preserves_cumulative_counters(cached):
    cache = InMemoryGenerationCache()

    assert await cache.put(KEY_A, cached)
    assert await cache.get(KEY_A) is cached

    cache.clear()

    stats = cache.statistics()

    assert stats.entries == 0
    assert stats.estimated_bytes == 0
    assert stats.hits == 1

    assert await cache.get(KEY_A) is None


def test_memory_estimate_accounts_for_utf8(cached):
    ascii_entry = replace(
        cached,
        result=replace(cached.result, content="abc"),
    )

    unicode_entry = replace(
        cached,
        result=replace(cached.result, content="áéí"),
    )

    assert (
        estimate_entry_bytes(KEY_A, unicode_entry)
        == estimate_entry_bytes(KEY_A, ascii_entry) + 3
    )
