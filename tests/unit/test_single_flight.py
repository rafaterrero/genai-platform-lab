"""Validate bounded single-flight coordination and task lifecycle."""

import asyncio

import pytest

from genai_platform.application.single_flight import (
    SingleFlightCapacityError,
    SingleFlightClosedError,
    SingleFlightCoordinator,
)

KEY_A = "a" * 64
KEY_B = "b" * 64


async def unexpected_producer():
    pytest.fail("An additional producer must not execute")


async def successful_producer():
    return "generated-content"


@pytest.mark.parametrize(
    "field",
    ["max_keys", "max_consumers_per_key"],
)
@pytest.mark.parametrize("value", [None, 0, -1, True, 1.5])
def test_invalid_capacity(field, value):
    with pytest.raises(ValueError):
        SingleFlightCoordinator(**{field: value})


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        "95",
        0,
        -1,
        float("nan"),
        float("inf"),
        10**400,
    ],
)
def test_invalid_timeout(value):
    with pytest.raises(ValueError, match="timeout"):
        SingleFlightCoordinator(timeout_seconds=value)


@pytest.mark.parametrize(
    "key",
    [None, "", "a" * 63, "G" * 64],
)
async def test_invalid_key(key):
    coordinator = SingleFlightCoordinator()

    with pytest.raises(ValueError, match="cache key"):
        await coordinator.run(key, unexpected_producer)

    assert coordinator.active_keys == 0

    await coordinator.close()


async def test_single_operation():
    coordinator = SingleFlightCoordinator()

    result, joined = await coordinator.run(
        KEY_A,
        successful_producer,
    )

    assert result == "generated-content"
    assert joined is False
    assert coordinator.active_keys == 0
    assert coordinator.active_consumers == 0

    await coordinator.close()


async def test_sixteen_equivalent_requests_share_one_producer():
    coordinator = SingleFlightCoordinator()

    started = asyncio.Event()
    release = asyncio.Event()

    calls = 0
    original = object()

    async def producer():
        nonlocal calls

        calls += 1
        started.set()

        await release.wait()

        return original

    leader = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    consumers = [
        asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))
        for _ in range(15)
    ]

    await asyncio.sleep(0)

    assert coordinator.active_keys == 1
    assert coordinator.active_consumers == 16

    release.set()

    results = await asyncio.gather(leader, *consumers)

    assert calls == 1

    assert all(result is original for result, _ in results)

    assert results[0][1] is False

    assert sum(joined for _, joined in results) == 15

    assert coordinator.active_keys == 0
    assert coordinator.active_consumers == 0

    await coordinator.close()


async def test_independent_keys_execute_concurrently():
    coordinator = SingleFlightCoordinator(max_keys=2)

    started_a = asyncio.Event()
    started_b = asyncio.Event()
    release = asyncio.Event()

    async def producer(started, result):
        started.set()

        await release.wait()

        return result

    first = asyncio.create_task(
        coordinator.run(
            KEY_A,
            lambda: producer(started_a, "first"),
        )
    )

    second = asyncio.create_task(
        coordinator.run(
            KEY_B,
            lambda: producer(started_b, "second"),
        )
    )

    await started_a.wait()
    await started_b.wait()

    assert coordinator.active_keys == 2

    release.set()

    assert await first == ("first", False)
    assert await second == ("second", False)

    assert coordinator.active_keys == 0

    await coordinator.close()


async def test_producer_capacity_is_bounded():
    coordinator = SingleFlightCoordinator(max_keys=1)

    started = asyncio.Event()
    release = asyncio.Event()

    async def producer():
        started.set()

        await release.wait()

        return "shared"

    first = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    with pytest.raises(SingleFlightCapacityError):
        await coordinator.run(
            KEY_B,
            unexpected_producer,
        )

    # Existing keys can still accept consumers.

    second = asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))

    await asyncio.sleep(0)

    assert coordinator.active_keys == 1
    assert coordinator.active_consumers == 2

    release.set()

    assert await first == ("shared", False)
    assert await second == ("shared", True)

    assert await coordinator.run(KEY_B, successful_producer) == (
        "generated-content",
        False,
    )

    await coordinator.close()


async def test_consumer_capacity_is_bounded():
    coordinator = SingleFlightCoordinator(
        max_consumers_per_key=2,
    )

    started = asyncio.Event()
    release = asyncio.Event()

    async def producer():
        started.set()

        await release.wait()

        return "shared"

    first = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    second = asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))

    await asyncio.sleep(0)

    with pytest.raises(SingleFlightCapacityError):
        await coordinator.run(KEY_A, unexpected_producer)

    assert coordinator.active_consumers == 2

    release.set()

    assert await first == ("shared", False)
    assert await second == ("shared", True)

    await coordinator.close()


@pytest.mark.parametrize(
    "cancel_leader",
    [True, False],
)
async def test_consumer_cancellation_does_not_cancel_producer(
    cancel_leader,
):
    coordinator = SingleFlightCoordinator()

    started = asyncio.Event()
    release = asyncio.Event()

    async def producer():
        started.set()

        await release.wait()

        return "shared"

    leader = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    follower = asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))

    await asyncio.sleep(0)

    cancelled = leader if cancel_leader else follower
    survivor = follower if cancel_leader else leader

    cancelled.cancel()

    with pytest.raises(asyncio.CancelledError):
        await cancelled

    assert coordinator.active_keys == 1
    assert coordinator.active_consumers == 1

    release.set()

    assert await survivor == ("shared", cancel_leader)

    assert coordinator.active_keys == 0
    assert coordinator.active_consumers == 0

    await coordinator.close()


async def test_cancelled_consumer_releases_admission_capacity():
    coordinator = SingleFlightCoordinator(
        max_consumers_per_key=2,
    )

    started = asyncio.Event()
    release = asyncio.Event()

    async def producer():
        started.set()

        await release.wait()

        return "shared"

    first = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    cancelled = asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))

    await asyncio.sleep(0)

    cancelled.cancel()

    with pytest.raises(asyncio.CancelledError):
        await cancelled

    replacement = asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))

    await asyncio.sleep(0)

    assert coordinator.active_consumers == 2

    release.set()

    assert await first == ("shared", False)
    assert await replacement == ("shared", True)

    await coordinator.close()


async def test_producer_continues_without_consumers():
    coordinator = SingleFlightCoordinator()

    started = asyncio.Event()
    release = asyncio.Event()
    finished = asyncio.Event()

    async def producer():
        started.set()

        await release.wait()

        finished.set()

        return "shared"

    consumer = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    consumer.cancel()

    with pytest.raises(asyncio.CancelledError):
        await consumer

    assert coordinator.active_keys == 1
    assert coordinator.active_consumers == 0

    release.set()

    await finished.wait()
    await asyncio.sleep(0)

    assert coordinator.active_keys == 0

    await coordinator.close()


async def test_producer_failure_is_shared_and_state_is_recovered():
    coordinator = SingleFlightCoordinator()

    started = asyncio.Event()
    release = asyncio.Event()

    async def producer():
        started.set()

        await release.wait()

        raise RuntimeError("Synthetic producer failure")

    leader = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    follower = asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))

    await asyncio.sleep(0)

    release.set()

    results = await asyncio.gather(
        leader,
        follower,
        return_exceptions=True,
    )

    assert all(isinstance(result, RuntimeError) for result in results)

    assert coordinator.active_keys == 0

    assert await coordinator.run(KEY_A, successful_producer) == (
        "generated-content",
        False,
    )

    await coordinator.close()


async def test_unobserved_producer_failure_is_collected():
    coordinator = SingleFlightCoordinator()

    started = asyncio.Event()
    release = asyncio.Event()
    finished = asyncio.Event()

    async def producer():
        started.set()

        await release.wait()

        finished.set()

        raise RuntimeError("Synthetic producer failure")

    consumer = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    consumer.cancel()

    with pytest.raises(asyncio.CancelledError):
        await consumer

    release.set()

    await finished.wait()
    await asyncio.sleep(0)

    assert coordinator.active_keys == 0

    await coordinator.close()


async def test_producer_deadline_and_recovery():
    coordinator = SingleFlightCoordinator(
        timeout_seconds=0.01,
    )

    blocked = asyncio.Event()

    async def producer():
        await blocked.wait()

    with pytest.raises(TimeoutError):
        await coordinator.run(KEY_A, producer)

    assert coordinator.active_keys == 0
    assert coordinator.active_consumers == 0

    assert await coordinator.run(KEY_A, successful_producer) == (
        "generated-content",
        False,
    )

    await coordinator.close()


async def test_shutdown_cancels_and_collects_producers():
    coordinator = SingleFlightCoordinator()

    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def producer():
        started.set()

        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    consumer = asyncio.create_task(coordinator.run(KEY_A, producer))

    await started.wait()

    await coordinator.close()

    with pytest.raises(asyncio.CancelledError):
        await consumer

    assert cancelled.is_set()
    assert coordinator.active_keys == 0
    assert coordinator.active_consumers == 0

    with pytest.raises(SingleFlightClosedError):
        await coordinator.run(KEY_B, unexpected_producer)

    # Repeated shutdown is safe.

    await coordinator.close()


async def test_shutdown_before_producer_starts():
    coordinator = SingleFlightCoordinator()

    consumer = asyncio.create_task(coordinator.run(KEY_A, unexpected_producer))

    await asyncio.sleep(0)

    assert coordinator.active_keys == 1

    await coordinator.close()

    with pytest.raises(asyncio.CancelledError):
        await consumer

    assert coordinator.active_keys == 0
    assert coordinator.active_consumers == 0
