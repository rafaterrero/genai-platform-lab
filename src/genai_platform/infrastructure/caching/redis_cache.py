"""Optional Redis generation cache with bounded operations."""

import asyncio
import re
import time
from collections.abc import Callable

from pydantic import TypeAdapter
from redis.asyncio import BlockingConnectionPool, Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from genai_platform.config import Settings
from genai_platform.domain.generation_cache import (
    CachedGeneration,
    CacheUnavailableError,
)
from genai_platform.tracing import traced

KEY_PREFIX = "genai:l2:v1:"
MAX_VALUE_BYTES = 32768

CODEC = TypeAdapter(CachedGeneration)


def redis_key(key: str) -> str:
    """Map a canonical fingerprint into the authorized namespace."""
    if not isinstance(key, str) or re.fullmatch(r"[a-f0-9]{64}", key) is None:
        raise ValueError("Invalid canonical cache key")

    return KEY_PREFIX + key


def encode_entry(key: str, entry: CachedGeneration) -> bytes:
    """Serialize a versioned cache entry bound to its key."""

    prefix = f"{redis_key(key)}:".encode("ascii")

    return prefix + CODEC.dump_json(entry)


def decode_entry(key: str, raw: bytes) -> CachedGeneration:
    """Reject incompatible, oversized or malformed cache entries."""

    prefix = f"{redis_key(key)}:".encode("ascii")

    if (
        not isinstance(raw, bytes)
        or len(raw) > MAX_VALUE_BYTES
        or not raw.startswith(prefix)
    ):
        raise ValueError("Invalid cache envelope")

    entry = CODEC.validate_json(
        raw[len(prefix) :],
        strict=True,
    )

    # Reject unexpected fields and noncanonical encodings.
    if encode_entry(key, entry) != raw:
        raise ValueError("Noncanonical cache entry")

    return entry


class RedisGenerationCache:
    """Shared, disposable generation cache."""

    def __init__(
        self,
        client: Redis,
        *,
        ttl_ms: int = 900000,
        timeout_seconds: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._ttl_ms = ttl_ms
        self._timeout_seconds = timeout_seconds
        self._clock = clock

    @traced("cache.l2.lookup")
    async def get(self, key: str) -> tuple[CachedGeneration, float] | None:
        storage_key = redis_key(key)
        started = self._clock()

        try:
            async with asyncio.timeout(self._timeout_seconds):
                async with self._client.pipeline(transaction=True) as pipe:
                    pipe.get(storage_key)
                    pipe.pttl(storage_key)

                    raw, remaining_ms = await pipe.execute()

        except (RedisError, TimeoutError):
            raise CacheUnavailableError("Shared cache read unavailable") from None

        if (
            raw is None
            or type(remaining_ms) is not int
            or remaining_ms <= 0
            or remaining_ms > self._ttl_ms
        ):
            return None

        # Anchor the lifetime before network I/O.
        deadline = started + remaining_ms / 1000

        try:
            entry = decode_entry(key, raw)
        except (ValueError, RecursionError):
            return None

        if deadline <= self._clock():
            return None

        return entry, deadline

    @traced("cache.l2.write")
    async def put(
        self,
        key: str,
        value: CachedGeneration,
    ) -> bool:
        storage_key = redis_key(key)
        raw = encode_entry(key, value)

        if len(raw) > MAX_VALUE_BYTES:
            return False

        try:
            async with asyncio.timeout(self._timeout_seconds):
                admitted = await self._client.set(
                    storage_key,
                    raw,
                    px=self._ttl_ms,
                )

        except (RedisError, TimeoutError):
            raise CacheUnavailableError("Shared cache write unavailable") from None

        return admitted is True

    @traced("coordination.lease.acquire")
    async def try_acquire(self, key: str, owner: str, ttl_ms: int) -> bool:
        """Atomically acquire an expiring producer lease."""

        storage_key = KEY_PREFIX + "lease:" + redis_key(key)[len(KEY_PREFIX) :]

        try:
            async with asyncio.timeout(self._timeout_seconds):
                acquired = await self._client.set(
                    storage_key, owner, nx=True, px=ttl_ms
                )
        except (RedisError, TimeoutError):
            raise CacheUnavailableError(
                "Distributed lease acquisition unavailable"
            ) from None

        return acquired is True

    @traced("coordination.lease.release")
    async def release(self, key: str, owner: str) -> None:
        """Expire only the lease still owned by this producer."""

        storage_key = KEY_PREFIX + "lease:" + redis_key(key)[len(KEY_PREFIX) :]

        try:
            async with asyncio.timeout(self._timeout_seconds):
                await self._client.execute_command(
                    "SET", storage_key, owner, "IFEQ", owner, "PX", 1
                )
        except (RedisError, TimeoutError):
            raise CacheUnavailableError(
                "Distributed lease release unavailable"
            ) from None

    async def close(self) -> None:
        """Release Redis connections."""

        await self._client.aclose()


def create_redis_cache(config: Settings) -> RedisGenerationCache:
    """Create a lazy client using a mounted credential."""

    path = config.redis_password_file

    if path is None:
        raise RuntimeError("Redis credential file is required")

    try:
        password = path.read_text().strip()
    except OSError:
        raise RuntimeError("Redis credential file is unreadable") from None

    if not password:
        raise RuntimeError("Redis credential is empty")

    pool = BlockingConnectionPool(
        host=config.redis_host,
        port=config.redis_port,
        username=config.redis_user,
        password=password,
        protocol=2,
        decode_responses=False,
        max_connections=config.redis_max_connections,
        timeout=config.redis_timeout_seconds,
        socket_connect_timeout=config.redis_timeout_seconds,
        socket_timeout=config.redis_timeout_seconds,
        retry=Retry(NoBackoff(), 0),
    )

    return RedisGenerationCache(
        Redis.from_pool(pool),
        ttl_ms=config.l2_cache_ttl_seconds * 1000,
        timeout_seconds=config.redis_timeout_seconds,
    )
