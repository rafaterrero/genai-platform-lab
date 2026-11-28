"""Bounded process-local generation cache with fixed TTL and LRU."""

import json
import math
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict, dataclass

from genai_platform.domain.generation_cache import CachedGeneration

ESTIMATED_ENTRY_OVERHEAD = 512


def estimate_entry_bytes(
    key: str,
    value: CachedGeneration,
) -> int:
    """Estimate entry size, not actual Python heap or process RSS."""

    payload = json.dumps(
        {
            "generation_id": str(value.generation_id),
            "result": asdict(value.result),
        },
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )

    return (
        len(key.encode("utf-8"))
        + len(payload.encode("utf-8"))
        + ESTIMATED_ENTRY_OVERHEAD
    )


def _validate_key(key: str) -> None:
    if not isinstance(key, str) or re.fullmatch(r"[0-9a-f]{64}", key) is None:
        raise ValueError("Invalid canonical cache key")


@dataclass(frozen=True, slots=True)
class CacheStatistics:
    """Snapshot of local cache state and cumulative counters."""

    entries: int
    estimated_bytes: int
    hits: int
    misses: int
    evictions: int
    expirations: int
    rejected: int


class InMemoryGenerationCache:
    """Single-event-loop cache with bounded estimated memory.

    Operations contain no suspension points and must be used
    from their owning application event loop.

    Cache reads update LRU ordering but never renew expiration.
    """

    def __init__(
        self,
        *,
        max_entries: int = 10000,
        max_bytes: int = 64 * 1024 * 1024,
        ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if type(max_entries) is not int or max_entries <= 0:
            raise ValueError("Invalid cache entry capacity")

        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("Invalid cache memory budget")

        if type(ttl_seconds) not in (int, float):
            raise ValueError("Invalid cache TTL")

        try:
            ttl = float(ttl_seconds)
        except OverflowError:
            raise ValueError("Invalid cache TTL") from None

        if not math.isfinite(ttl) or ttl <= 0:
            raise ValueError("Invalid cache TTL")

        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._ttl_seconds = ttl
        self._clock = clock

        self._entries: OrderedDict[str, tuple[CachedGeneration, int]] = OrderedDict()

        self._deadlines: OrderedDict[str, float] = OrderedDict()

        self._estimated_bytes = 0

        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._expirations = 0
        self._rejected = 0

    def _remove(self, key: str) -> None:
        _, size = self._entries.pop(key)
        del self._deadlines[key]
        self._estimated_bytes -= size

    def _expire(self, now: float) -> None:
        while self._deadlines:
            key, deadline = next(iter(self._deadlines.items()))

            if deadline > now:
                break

            self._remove(key)
            self._expirations += 1

    async def get(self, key: str) -> CachedGeneration | None:
        _validate_key(key)

        self._expire(self._clock())

        entry = self._entries.get(key)

        if entry is None:
            self._misses += 1
            return None

        self._entries.move_to_end(key)
        self._hits += 1

        return entry[0]

    async def put(
        self,
        key: str,
        value: CachedGeneration,
    ) -> bool:
        _validate_key(key)

        if not isinstance(value, CachedGeneration):
            raise ValueError("Invalid cache entry")

        now = self._clock()

        self._expire(now)

        size = estimate_entry_bytes(key, value)

        if size > self._max_bytes:
            self._rejected += 1
            return False

        if key in self._entries:
            self._remove(key)

        while (
            len(self._entries) >= self._max_entries
            or self._estimated_bytes + size > self._max_bytes
        ):
            oldest = next(iter(self._entries))

            self._remove(oldest)
            self._evictions += 1

        self._entries[key] = (value, size)
        self._deadlines[key] = now + self._ttl_seconds

        self._estimated_bytes += size

        return True

    async def put_until(
        self,
        key: str,
        value: CachedGeneration,
        deadline: float,
    ) -> bool:
        """Promote an entry without extending its remaining lifetime."""

        if not math.isfinite(deadline) or deadline <= self._clock():
            return False

        if not await self.put(key, value):
            return False

        self._deadlines[key] = min(
            self._deadlines[key],
            deadline,
        )

        self._deadlines = OrderedDict(
            sorted(
                self._deadlines.items(),
                key=lambda item: item[1],
            )
        )

        return True

    def statistics(self) -> CacheStatistics:
        """Expire stale entries and return current local statistics."""

        self._expire(self._clock())

        return CacheStatistics(
            entries=len(self._entries),
            estimated_bytes=self._estimated_bytes,
            hits=self._hits,
            misses=self._misses,
            evictions=self._evictions,
            expirations=self._expirations,
            rejected=self._rejected,
        )

    def clear(self) -> None:
        """Remove local entries while retaining cumulative counters."""

        self._entries.clear()
        self._deadlines.clear()
        self._estimated_bytes = 0
