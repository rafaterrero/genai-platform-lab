"""Validate the asynchronous SQLAlchemy delivery repository."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from genai_platform.domain.exceptions import (
    PersistenceCommitUnknownError,
    PersistenceError,
    PersistenceTimeoutError,
)
from genai_platform.domain.generation_delivery import (
    DeliveryCacheStatus,
    GenerationDelivery,
)
from genai_platform.infrastructure.persistence.repository import (
    SQLAlchemyGenerationDeliveryRepository,
)


@pytest.fixture
def delivery():
    return GenerationDelivery(
        delivery_id=uuid4(),
        generation_id=uuid4(),
        product_id="SKU-000123",
        cache_status=DeliveryCacheStatus.L1_HIT,
        pre_persistence_latency_ms=2.5,
        created_at=datetime.now(UTC),
    )


@pytest.fixture
def database():
    engine = MagicMock()
    connection = MagicMock()

    connection.execute = AsyncMock()
    connection.commit = AsyncMock()

    manager = engine.connect.return_value
    manager.__aenter__.return_value = connection
    manager.__aexit__.return_value = False

    return engine, connection, manager


@pytest.mark.parametrize("status", list(DeliveryCacheStatus))
async def test_save_maps_all_columns(database, delivery, status):
    delivery = replace(delivery, cache_status=status)

    engine, connection, manager = database

    repository = SQLAlchemyGenerationDeliveryRepository(engine)

    await repository.save(delivery)

    statement = connection.execute.await_args.args[0]

    assert statement.table.fullname == "genai.generation_deliveries"

    assert statement.compile().params == {
        "delivery_id": delivery.delivery_id,
        "generation_id": delivery.generation_id,
        "product_id": delivery.product_id,
        "cache_status": status.value,
        "pre_persistence_latency_ms": 2.5,
        "created_at": delivery.created_at,
    }

    engine.connect.assert_called_once_with()
    connection.execute.assert_awaited_once()
    connection.commit.assert_awaited_once_with()
    manager.__aexit__.assert_awaited_once()


async def test_commit_and_release_order(database, delivery):
    engine, connection, manager = database
    events = []

    async def acquire():
        events.append("acquire")
        return connection

    async def execute(statement):
        events.append("insert")

    async def commit():
        events.append("commit")

    async def release(*args):
        events.append("release")
        return False

    manager.__aenter__.side_effect = acquire
    connection.execute.side_effect = execute
    connection.commit.side_effect = commit
    manager.__aexit__.side_effect = release

    repository = SQLAlchemyGenerationDeliveryRepository(engine)

    await repository.save(delivery)

    events.append("complete")

    assert events == [
        "acquire",
        "insert",
        "commit",
        "release",
        "complete",
    ]


@pytest.mark.parametrize(
    ("phase", "error", "expected"),
    [
        ("acquire", PoolTimeoutError, PersistenceTimeoutError),
        ("insert", SQLAlchemyError, PersistenceError),
        ("commit", SQLAlchemyError, PersistenceCommitUnknownError),
        ("release", SQLAlchemyError, PersistenceError),
    ],
)
async def test_transaction_failure(database, delivery, phase, error, expected):
    engine, connection, manager = database

    operations = {
        "acquire": manager.__aenter__,
        "insert": connection.execute,
        "commit": connection.commit,
        "release": manager.__aexit__,
    }

    operations[phase].side_effect = error("synthetic-sensitive-driver-error")

    repository = SQLAlchemyGenerationDeliveryRepository(engine)

    with pytest.raises(expected) as caught:
        await repository.save(delivery)

    assert type(caught.value) is expected

    assert "synthetic-sensitive-driver-error" not in str(caught.value)

    engine.connect.assert_called_once_with()

    if phase in {"acquire", "insert"}:
        connection.commit.assert_not_awaited()
    else:
        connection.commit.assert_awaited_once()


async def test_cancellation_propagates(database, delivery):
    engine, connection, manager = database

    connection.execute.side_effect = asyncio.CancelledError

    repository = SQLAlchemyGenerationDeliveryRepository(engine)

    with pytest.raises(asyncio.CancelledError):
        await repository.save(delivery)

    connection.commit.assert_not_awaited()
    manager.__aexit__.assert_awaited_once()

    engine.connect.assert_called_once_with()


@pytest.mark.parametrize("available", [True, False])
async def test_delivery_health(database, available):
    engine, connection, manager = database

    if not available:
        connection.execute.side_effect = SQLAlchemyError("Synthetic database failure")

    repository = SQLAlchemyGenerationDeliveryRepository(engine)

    assert await repository.health() is available

    statement = connection.execute.await_args.args[0]

    assert list(statement.selected_columns.keys()) == ["delivery_id"]
    assert "genai.generation_deliveries" in str(statement)

    connection.commit.assert_not_awaited()
    manager.__aexit__.assert_awaited_once()
