"""Validate shared cache serialization, expiration and failure handling."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError

from genai_platform.config import Settings
from genai_platform.domain.enums import CompletionOutcome
from genai_platform.domain.generation_cache import (
    CachedGeneration,
    CacheUnavailableError,
)
from genai_platform.domain.inference import InferenceResult
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)
from genai_platform.infrastructure.caching.memory import InMemoryGenerationCache
from genai_platform.infrastructure.caching.redis_cache import (
    MAX_VALUE_BYTES,
    RedisGenerationCache,
    create_redis_cache,
    decode_entry,
    encode_entry,
    redis_key,
)

KEY = "a" * 64
OTHER = "b" * 64


@pytest.fixture
def entry():
    return CachedGeneration(
        uuid4(),
        InferenceResult(
            content="Generated product description.",
            provenance=ModelProvenance(
                configured=ModelIdentity(
                    provider="synthetic",
                    profile_id="retail-fast",
                    model_id="synthetic-model",
                    serving_id="synthetic-model",
                    deployment_version="v1",
                    configured_revision="revision-v1",
                )
            ),
            outcome=CompletionOutcome.COMPLETED,
            finish_reason="stop",
            input_tokens=277,
            output_tokens=34,
            latency_ms=380.0,
            generation_fingerprint=KEY,
        ),
    )


@pytest.fixture
def client():
    client = MagicMock()
    pipe = MagicMock()

    pipe.execute = AsyncMock()
    pipe.__aenter__ = AsyncMock(return_value=pipe)
    pipe.__aexit__ = AsyncMock(return_value=False)

    client.pipeline.return_value = pipe
    client.set = AsyncMock(return_value=True)
    client.aclose = AsyncMock()

    return client, pipe


@pytest.mark.parametrize("key", [None, "invalid", "A" * 64])
def test_invalid_key(key):
    with pytest.raises(ValueError):
        redis_key(key)


def test_codec_roundtrip(entry):
    raw = encode_entry(KEY, entry)

    assert decode_entry(KEY, raw) == entry


@pytest.mark.parametrize(
    "mode",
    [
        "wrong_key",
        "invalid_json",
        "oversized",
        "wrong_type",
        "unexpected_field",
    ],
)
def test_invalid_payload(entry, mode):
    raw = encode_entry(KEY, entry)
    prefix = f"{redis_key(KEY)}:".encode()

    if mode == "wrong_key":
        raw = encode_entry(OTHER, entry)
    elif mode == "invalid_json":
        raw = prefix + b"{"
    elif mode == "oversized":
        raw = prefix + b"x" * MAX_VALUE_BYTES
    elif mode == "wrong_type":
        raw = raw.decode()
    else:
        body = json.loads(raw[len(prefix) :])
        body["unexpected"] = True
        raw = prefix + json.dumps(body).encode()

    with pytest.raises(ValueError):
        decode_entry(KEY, raw)


async def test_read_remaining_ttl(client, entry):
    redis, pipe = client
    pipe.execute.return_value = [encode_entry(KEY, entry), 1500]

    cache = RedisGenerationCache(redis, clock=lambda: 100.0)

    assert await cache.get(KEY) == (entry, 101.5)

    redis.pipeline.assert_called_once_with(transaction=True)
    pipe.get.assert_called_once_with(redis_key(KEY))
    pipe.pttl.assert_called_once_with(redis_key(KEY))


@pytest.mark.parametrize("ttl", [-2, -1, 0, None, 900001])
async def test_invalid_ttl(client, entry, ttl):
    redis, pipe = client
    pipe.execute.return_value = [encode_entry(KEY, entry), ttl]

    assert await RedisGenerationCache(redis).get(KEY) is None


async def test_missing_value(client):
    redis, pipe = client
    pipe.execute.return_value = [None, -2]

    assert await RedisGenerationCache(redis).get(KEY) is None


async def test_corrupted_value(client):
    redis, pipe = client
    pipe.execute.return_value = [b"invalid", 5000]

    assert await RedisGenerationCache(redis).get(KEY) is None


async def test_expiration_during_read(client, entry):
    redis, pipe = client
    pipe.execute.return_value = [encode_entry(KEY, entry), 100]

    times = iter([100.0, 100.2])

    cache = RedisGenerationCache(redis, clock=lambda: next(times))

    assert await cache.get(KEY) is None


@pytest.mark.parametrize("error", [ConnectionError, TimeoutError])
async def test_dependency_failure(client, entry, error):
    redis, pipe = client

    pipe.execute.side_effect = error
    redis.set.side_effect = error

    cache = RedisGenerationCache(redis)

    with pytest.raises(CacheUnavailableError):
        await cache.get(KEY)

    with pytest.raises(CacheUnavailableError):
        await cache.put(KEY, entry)


async def test_write_and_close(client, entry):
    redis, _ = client
    cache = RedisGenerationCache(redis)

    assert await cache.put(KEY, entry) is True

    redis.set.assert_awaited_once_with(
        redis_key(KEY),
        encode_entry(KEY, entry),
        px=900000,
    )

    await cache.close()
    redis.aclose.assert_awaited_once()


async def test_write_not_admitted(client, entry):
    redis, _ = client
    redis.set.return_value = None

    assert await RedisGenerationCache(redis).put(KEY, entry) is False


async def test_oversized_write(client, entry, monkeypatch):
    redis, _ = client

    monkeypatch.setattr(
        "genai_platform.infrastructure.caching.redis_cache.MAX_VALUE_BYTES",
        1,
    )

    assert await RedisGenerationCache(redis).put(KEY, entry) is False

    redis.set.assert_not_awaited()


async def test_operation_deadline(client, entry):
    redis, pipe = client

    async def blocked(*args, **kwargs):
        await asyncio.Event().wait()

    pipe.execute.side_effect = blocked
    redis.set.side_effect = blocked

    cache = RedisGenerationCache(redis, timeout_seconds=0.01)

    with pytest.raises(CacheUnavailableError):
        await cache.get(KEY)

    with pytest.raises(CacheUnavailableError):
        await cache.put(KEY, entry)


@pytest.mark.parametrize("mode", ["missing", "unreadable", "empty"])
def test_invalid_credentials(tmp_path, mode):
    path = None if mode == "missing" else tmp_path / "secret"

    if mode == "empty":
        path.write_text("")

    with pytest.raises(RuntimeError, match="credential"):
        create_redis_cache(Settings(_env_file=None, redis_password_file=path))


async def test_create_client(tmp_path):
    path = tmp_path / "secret"
    path.write_text("synthetic-test-credential")

    cache = create_redis_cache(Settings(_env_file=None, redis_password_file=path))

    assert isinstance(cache, RedisGenerationCache)

    await cache.close()


async def test_promotion_preserves_expiration(entry):
    now = [100.0]

    cache = InMemoryGenerationCache(
        ttl_seconds=300,
        clock=lambda: now[0],
    )

    await cache.put(KEY, entry)

    assert await cache.put_until(OTHER, entry, 102.0)

    now[0] = 103.0

    assert await cache.get(OTHER) is None
    assert await cache.get(KEY) == entry

    now[0] = 400.0

    assert await cache.get(KEY) is None


async def test_promotion_respects_local_ttl(entry):
    now = [100.0]

    cache = InMemoryGenerationCache(
        ttl_seconds=5,
        clock=lambda: now[0],
    )

    assert await cache.put_until(KEY, entry, 900.0)

    now[0] = 105.0

    assert await cache.get(KEY) is None


@pytest.mark.parametrize("deadline", [99.0, float("nan"), float("inf")])
async def test_invalid_promotion_deadline(entry, deadline):
    cache = InMemoryGenerationCache(clock=lambda: 100.0)

    assert not await cache.put_until(KEY, entry, deadline)


async def test_oversized_promotion(entry):
    cache = InMemoryGenerationCache(
        max_bytes=1,
        clock=lambda: 100.0,
    )

    assert not await cache.put_until(KEY, entry, 101.0)


async def test_bounded_pool_waits_for_connection(tmp_path, monkeypatch):
    from redis.asyncio import BlockingConnectionPool

    path = tmp_path / "secret"
    path.write_text("synthetic-test-credential")

    cache = create_redis_cache(
        Settings(
            _env_file=None,
            redis_password_file=path,
            redis_max_connections=1,
            redis_timeout_seconds=0.1,
        )
    )

    pool = cache._client.connection_pool

    assert isinstance(pool, BlockingConnectionPool)
    assert pool.max_connections == 1
    assert pool.timeout == 0.1

    monkeypatch.setattr(pool, "ensure_connection", AsyncMock())

    held = await pool.get_connection()
    waiting = asyncio.create_task(pool.get_connection())

    try:
        await asyncio.sleep(0)
        assert not waiting.done()

        await pool.release(held)

        acquired = await asyncio.wait_for(waiting, timeout=1)
        assert acquired is held

        try:
            with pytest.raises(ConnectionError):
                await pool.get_connection()
        finally:
            await pool.release(acquired)

    finally:
        if not waiting.done():
            waiting.cancel()
            await asyncio.gather(waiting, return_exceptions=True)

        await cache.close()


@pytest.mark.parametrize("acquired", [True, None])
async def test_distributed_lease_commands(client, acquired):
    redis, _ = client
    redis.set.return_value = acquired
    redis.execute_command = AsyncMock()

    cache = RedisGenerationCache(redis)
    key = f"genai:l2:v1:lease:{KEY}"

    assert await cache.try_acquire(KEY, "owner", 100000) is (acquired is True)

    redis.set.assert_awaited_once_with(key, "owner", nx=True, px=100000)

    await cache.release(KEY, "owner")

    redis.execute_command.assert_awaited_once_with(
        "SET", key, "owner", "IFEQ", "owner", "PX", 1
    )


@pytest.mark.parametrize("error", [ConnectionError, TimeoutError])
async def test_distributed_lease_unavailable(client, error):
    redis, _ = client
    redis.set.side_effect = error
    redis.execute_command = AsyncMock(side_effect=error)

    cache = RedisGenerationCache(redis)

    with pytest.raises(CacheUnavailableError):
        await cache.try_acquire(KEY, "owner", 100000)

    with pytest.raises(CacheUnavailableError):
        await cache.release(KEY, "owner")
