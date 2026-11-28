"""Unit tests for asynchronous generation persistence."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from genai_platform.domain.exceptions import (
    PersistenceCommitUnknownError,
    PersistenceError,
    PersistenceTimeoutError,
    PersistenceUnavailableError,
)
from genai_platform.domain.generation_record import GenerationRecord
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)
from genai_platform.infrastructure.persistence.repository import (
    SQLAlchemyGenerationRepository,
)


@pytest.fixture
def record():
    from uuid import uuid4

    return GenerationRecord(
        generation_id=uuid4(),
        product_id="synthetic-product",
        description="A synthetic product description.",
        provenance=ModelProvenance(
            configured=ModelIdentity(
                provider="synthetic-provider",
                profile_id="retail-fast",
                model_id="synthetic-model",
                serving_id="synthetic-serving-id",
                deployment_version="test-v1",
                configured_revision="revision-a",
            ),
            reported_model="synthetic-serving-id",
            verified_revision="revision-a",
            revision_evidence="synthetic-verification",
        ),
        generation_fingerprint="a" * 64,
        prompt_version="1.0.0",
        prompt_fingerprint="b" * 64,
        prompt_builder_version="1.0.0",
        policy_version="1.0.0",
        temperature=0.0,
        max_tokens=512,
        seed=42,
        finish_reason="stop",
        input_tokens=275,
        output_tokens=34,
        inference_latency_ms=380.0,
        generation_latency_ms=390.0,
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


async def test_save_generation(record, database):
    engine, connection, manager = database

    repository = SQLAlchemyGenerationRepository(engine)

    await repository.save(record)

    engine.connect.assert_called_once_with()
    connection.execute.assert_awaited_once()
    connection.commit.assert_awaited_once_with()
    manager.__aexit__.assert_awaited_once()

    statement = connection.execute.call_args.args[0]

    assert isinstance(statement, sa.sql.dml.Insert)

    values = statement.compile().params

    assert len(values) == 26
    assert values["generation_id"] == record.generation_id
    assert values["product_id"] == record.product_id
    assert values["description"] == record.description
    assert values["generation_fingerprint"] == "a" * 64
    assert values["provider_name"] == "synthetic-provider"
    assert values["model_profile"] == "retail-fast"
    assert values["model_id"] == "synthetic-model"
    assert values["serving_id"] == "synthetic-serving-id"
    assert values["deployment_version"] == "test-v1"
    assert values["configured_revision"] == "revision-a"
    assert values["reported_model"] == "synthetic-serving-id"
    assert values["verified_revision"] == "revision-a"
    assert values["revision_evidence"] == "synthetic-verification"
    assert values["prompt_version"] == "1.0.0"
    assert values["prompt_fingerprint"] == "b" * 64
    assert values["prompt_builder_version"] == "1.0.0"
    assert values["policy_version"] == "1.0.0"
    assert values["temperature"] == 0.0
    assert values["max_tokens"] == 512
    assert values["seed"] == 42
    assert values["finish_reason"] == "stop"
    assert values["input_tokens"] == 275
    assert values["output_tokens"] == 34
    assert values["inference_latency_ms"] == 380.0
    assert values["generation_latency_ms"] == 390.0
    assert values["created_at"] == record.created_at


def driver_error(
    state=None,
    *,
    invalidated=False,
    operational=False,
):
    original = Exception("Synthetic driver error")
    original.sqlstate = state

    error_type = OperationalError if operational else DBAPIError

    return error_type(
        None,
        None,
        original,
        connection_invalidated=invalidated,
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            PoolTimeoutError("Synthetic pool timeout"),
            PersistenceTimeoutError,
        ),
        (
            driver_error(invalidated=True),
            PersistenceUnavailableError,
        ),
        (
            driver_error("08006"),
            PersistenceUnavailableError,
        ),
        (
            driver_error("57P01"),
            PersistenceUnavailableError,
        ),
        (
            driver_error("57P03"),
            PersistenceUnavailableError,
        ),
        (
            driver_error("53300"),
            PersistenceUnavailableError,
        ),
        (
            driver_error(operational=True),
            PersistenceUnavailableError,
        ),
        (
            driver_error("23505"),
            PersistenceError,
        ),
        (
            driver_error("23514"),
            PersistenceError,
        ),
        (
            driver_error("42501", operational=True),
            PersistenceError,
        ),
        (
            driver_error(),
            PersistenceError,
        ),
        (
            SQLAlchemyError("Synthetic infrastructure error"),
            PersistenceError,
        ),
    ],
)
async def test_write_error_mapping(
    record,
    database,
    error,
    expected,
):
    engine, connection, manager = database

    connection.execute.side_effect = error

    repository = SQLAlchemyGenerationRepository(engine)

    with pytest.raises(expected) as raised:
        await repository.save(record)

    assert type(raised.value) is expected
    assert "Synthetic" not in str(raised.value)

    connection.commit.assert_not_awaited()
    manager.__aexit__.assert_awaited_once()


async def test_connection_acquisition_failure(record, database):
    engine, connection, manager = database

    manager.__aenter__.side_effect = PoolTimeoutError()

    repository = SQLAlchemyGenerationRepository(engine)

    with pytest.raises(PersistenceTimeoutError):
        await repository.save(record)

    connection.execute.assert_not_awaited()
    connection.commit.assert_not_awaited()


async def test_commit_outcome_unknown(record, database):
    engine, connection, manager = database

    connection.commit.side_effect = driver_error(
        "08006",
        invalidated=True,
    )

    repository = SQLAlchemyGenerationRepository(engine)

    with pytest.raises(PersistenceCommitUnknownError):
        await repository.save(record)

    connection.execute.assert_awaited_once()
    connection.commit.assert_awaited_once()
    manager.__aexit__.assert_awaited_once()


async def test_cleanup_failure_after_commit(record, database):
    engine, connection, manager = database

    manager.__aexit__.side_effect = SQLAlchemyError()

    repository = SQLAlchemyGenerationRepository(engine)

    with pytest.raises(
        PersistenceError,
        match="committed but connection cleanup failed",
    ):
        await repository.save(record)

    connection.commit.assert_awaited_once()


async def test_cancellation_propagates(record, database):
    engine, connection, manager = database

    connection.commit.side_effect = asyncio.CancelledError()

    repository = SQLAlchemyGenerationRepository(engine)

    with pytest.raises(asyncio.CancelledError):
        await repository.save(record)

    connection.commit.assert_awaited_once()
    manager.__aexit__.assert_awaited_once()


async def test_health_success(database):
    engine, connection, manager = database

    repository = SQLAlchemyGenerationRepository(engine)

    assert await repository.health() is True

    connection.execute.assert_awaited_once()
    connection.commit.assert_not_awaited()
    manager.__aexit__.assert_awaited_once()


async def test_health_failure(database):
    engine, connection, manager = database

    connection.execute.side_effect = SQLAlchemyError()

    repository = SQLAlchemyGenerationRepository(engine)

    assert await repository.health() is False

    manager.__aexit__.assert_awaited_once()
