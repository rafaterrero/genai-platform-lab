"""Validate distributed producer coordination."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from genai_platform.application.distributed_single_flight import (
    DistributedSingleFlight,
)
from genai_platform.application.single_flight import (
    SingleFlightCapacityError,
)
from genai_platform.domain.generation_cache import CacheUnavailableError

KEY = "a" * 64


@pytest.fixture
def store():
    store = AsyncMock()
    store.try_acquire.return_value = True
    return store


@pytest.mark.parametrize("stage", ["initial", "after_acquisition", "waiting"])
async def test_reuse_existing_result(store, stage):
    sequences = {
        "initial": ["cached"],
        "after_acquisition": [None, "cached"],
        "waiting": [None, "cached"],
    }

    if stage == "waiting":
        store.try_acquire.return_value = False

    lookup = AsyncMock(side_effect=sequences[stage])
    produce = AsyncMock()

    service = DistributedSingleFlight(store, poll_seconds=0.001)

    assert await service.run(KEY, lookup, produce) == "cached"

    produce.assert_not_awaited()

    if stage == "after_acquisition":
        store.release.assert_awaited_once()
    else:
        store.release.assert_not_awaited()


async def test_producer_acquires_and_releases(store):
    service = DistributedSingleFlight(store)
    produce = AsyncMock(return_value="generated")

    assert await service.run(KEY, AsyncMock(return_value=None), produce) == "generated"

    key, owner, ttl = store.try_acquire.call_args.args

    assert key == KEY
    assert len(owner) == 32
    assert ttl == 100000

    store.release.assert_awaited_once_with(KEY, owner)
    produce.assert_awaited_once()


@pytest.mark.parametrize("stage", ["lookup", "acquire", "recheck", "release"])
async def test_redis_failure(store, stage):
    lookup = AsyncMock(return_value=None)
    produce = AsyncMock(return_value="generated")

    if stage == "lookup":
        lookup.side_effect = CacheUnavailableError
    elif stage == "acquire":
        store.try_acquire.side_effect = CacheUnavailableError
    elif stage == "recheck":
        lookup.side_effect = [None, CacheUnavailableError()]
    else:
        store.release.side_effect = CacheUnavailableError

    service = DistributedSingleFlight(store)

    assert await service.run(KEY, lookup, produce) == "generated"
    produce.assert_awaited_once()


async def test_contention_timeout_never_duplicates_inference(store):
    store.try_acquire.return_value = False
    produce = AsyncMock()

    service = DistributedSingleFlight(store, wait_seconds=0.01, poll_seconds=0.001)

    with pytest.raises(SingleFlightCapacityError):
        await service.run(KEY, AsyncMock(return_value=None), produce)

    produce.assert_not_awaited()
    store.release.assert_not_awaited()


@pytest.mark.parametrize("error", [RuntimeError, asyncio.CancelledError])
async def test_failed_producer_releases_owned_lease(store, error):
    service = DistributedSingleFlight(store)

    with pytest.raises(error):
        await service.run(
            KEY,
            AsyncMock(return_value=None),
            AsyncMock(side_effect=error),
        )

    store.release.assert_awaited_once()


async def test_waiter_can_acquire_after_owner_disappears(store):
    store.try_acquire.side_effect = [False, True]

    service = DistributedSingleFlight(store, poll_seconds=0.001)

    assert (
        await service.run(
            KEY,
            AsyncMock(return_value=None),
            AsyncMock(return_value="recovered"),
        )
        == "recovered"
    )

    assert store.try_acquire.await_count == 2
    store.release.assert_awaited_once()


async def test_two_coordinators_share_one_producer(store):
    held = False
    published = None
    entered = asyncio.Event()
    release = asyncio.Event()

    async def acquire(*args):
        nonlocal held
        if held:
            return False
        held = True
        return True

    async def unlock(*args):
        nonlocal held
        held = False

    async def lookup():
        return published

    async def produce():
        nonlocal published
        entered.set()
        await release.wait()
        published = "generated"
        return published

    store.try_acquire.side_effect = acquire
    store.release.side_effect = unlock
    producer = AsyncMock(side_effect=produce)

    a = DistributedSingleFlight(store, poll_seconds=0.001)
    b = DistributedSingleFlight(store, poll_seconds=0.001)

    first = asyncio.create_task(a.run(KEY, lookup, producer))
    await asyncio.wait_for(entered.wait(), 1)

    second = asyncio.create_task(b.run(KEY, lookup, producer))

    try:
        await asyncio.sleep(0)
        assert not second.done()

        release.set()

        assert await asyncio.wait_for(asyncio.gather(first, second), 1) == [
            "generated",
            "generated",
        ]

        producer.assert_awaited_once()
    finally:
        release.set()
        await asyncio.gather(first, second, return_exceptions=True)
