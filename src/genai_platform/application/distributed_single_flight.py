"""Best-effort distributed generation coordination."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import uuid4

from genai_platform.application.single_flight import SingleFlightCapacityError
from genai_platform.domain.generation_cache import CacheUnavailableError


class LeaseStore(Protocol):
    async def try_acquire(self, key: str, owner: str, ttl_ms: int) -> bool: ...

    async def release(self, key: str, owner: str) -> None: ...


class DistributedSingleFlight[T]:
    """Coordinate producers without holding database connections."""

    def __init__(
        self,
        store: LeaseStore,
        *,
        lease_ms: int = 100000,
        wait_seconds: float = 5.0,
        poll_seconds: float = 0.075,
    ) -> None:
        self._store = store
        self._lease_ms = lease_ms
        self._wait_seconds = wait_seconds
        self._poll_seconds = poll_seconds

    async def run(
        self,
        key: str,
        lookup: Callable[[], Awaitable[T | None]],
        produce: Callable[[], Awaitable[T]],
    ) -> T:
        owner = uuid4().hex

        try:
            async with asyncio.timeout(self._wait_seconds):
                while True:
                    existing = await lookup()

                    if existing is not None:
                        return existing

                    acquired = await self._store.try_acquire(key, owner, self._lease_ms)

                    if acquired:
                        break

                    await asyncio.sleep(self._poll_seconds)

        except CacheUnavailableError:
            # Redis is optional. Local coordination remains active.
            return await produce()

        except TimeoutError:
            raise SingleFlightCapacityError(
                "Distributed generation wait exceeded"
            ) from None

        try:
            # Another producer may have published before acquisition.
            try:
                existing = await lookup()
            except CacheUnavailableError:
                existing = None

            if existing is not None:
                return existing

            return await produce()

        finally:
            try:
                await self._store.release(key, owner)
            except CacheUnavailableError:
                # The finite lease will expire without explicit release.
                pass
