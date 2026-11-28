"""Bounded process-local single-flight coordination."""

import asyncio
import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


class SingleFlightCapacityError(Exception):
    """The coordinator cannot admit additional work."""


class SingleFlightClosedError(Exception):
    """The coordinator has been closed."""


@dataclass(slots=True)
class _Flight[T]:
    task: asyncio.Task[T]
    consumers: int = 0


class SingleFlightCoordinator[T]:
    """Coalesce equivalent operations within one application event loop.

    Consumer cancellation does not cancel the shared producer.
    Producer tasks remain tracked until completion.
    """

    def __init__(
        self,
        *,
        max_keys: int = 64,
        max_consumers_per_key: int = 128,
        timeout_seconds: float = 95.0,
    ) -> None:
        if type(max_keys) is not int or max_keys <= 0:
            raise ValueError("Invalid single-flight key capacity")

        if type(max_consumers_per_key) is not int or max_consumers_per_key <= 0:
            raise ValueError("Invalid single-flight consumer capacity")

        if type(timeout_seconds) not in (int, float):
            raise ValueError("Invalid single-flight timeout")

        try:
            timeout = float(timeout_seconds)
        except OverflowError:
            raise ValueError("Invalid single-flight timeout") from None

        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Invalid single-flight timeout")

        self._max_keys = max_keys
        self._max_consumers_per_key = max_consumers_per_key
        self._timeout_seconds = timeout

        self._flights: dict[str, _Flight[T]] = {}
        self._closed = False

    @property
    def active_keys(self) -> int:
        """Return the number of tracked producer operations."""

        return len(self._flights)

    @property
    def active_consumers(self) -> int:
        """Return the number of consumers awaiting producers."""

        return sum(flight.consumers for flight in self._flights.values())

    async def _produce(
        self,
        producer: Callable[[], Awaitable[T]],
    ) -> T:
        async with asyncio.timeout(self._timeout_seconds):
            return await producer()

    def _finished(
        self,
        key: str,
        task: asyncio.Task[T],
    ) -> None:
        """Retrieve task failures and remove completed operations."""

        if not task.cancelled():
            task.exception()

        self._flights.pop(key)

    async def run(
        self,
        key: str,
        producer: Callable[[], Awaitable[T]],
    ) -> tuple[T, bool]:
        """Return the producer result and whether the caller joined it."""

        if self._closed:
            raise SingleFlightClosedError("Single-flight coordinator is closed")

        if not isinstance(key, str) or re.fullmatch(r"[0-9a-f]{64}", key) is None:
            raise ValueError("Invalid canonical cache key")

        flight = self._flights.get(key)
        joined = flight is not None

        if flight is None:
            if len(self._flights) >= self._max_keys:
                raise SingleFlightCapacityError(
                    "Single-flight producer capacity exceeded"
                )

            task = asyncio.create_task(self._produce(producer))

            flight = _Flight(task=task)

            self._flights[key] = flight

            task.add_done_callback(lambda completed: self._finished(key, completed))

        if flight.consumers >= self._max_consumers_per_key:
            raise SingleFlightCapacityError("Single-flight consumer capacity exceeded")

        flight.consumers += 1

        try:
            result = await asyncio.shield(flight.task)

            return result, joined

        finally:
            flight.consumers -= 1

    async def close(self) -> None:
        """Reject new work and cancel and collect existing producers."""

        self._closed = True

        tasks = [flight.task for flight in self._flights.values()]

        for task in tasks:
            task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True,
        )
