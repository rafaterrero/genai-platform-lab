"""Validate the asynchronous delivery repository against real PostgreSQL."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from genai_platform.domain.exceptions import (
    PersistenceError,
    PersistenceTimeoutError,
)
from genai_platform.domain.generation_delivery import (
    DeliveryCacheStatus,
    GenerationDelivery,
)
from genai_platform.infrastructure.persistence.models import (
    GenerationDeliveryRow,
    GenerationRow,
)
from genai_platform.infrastructure.persistence.repository import (
    SQLAlchemyGenerationDeliveryRepository,
    SQLAlchemyGenerationRepository,
)


async def main():
    url = URL.create(
        "postgresql+psycopg",
        username="genai_runtime",
        password=Path("/run/secrets/password").read_text().strip(),
        host="postgres",
        database="genai_platform",
    )

    engine = create_async_engine(
        url,
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.5,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )

    observer = create_async_engine(
        url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )

    repository = SQLAlchemyGenerationDeliveryRepository(engine)
    generation_repository = SQLAlchemyGenerationRepository(engine)

    generations = GenerationRow.__table__
    deliveries = GenerationDeliveryRow.__table__

    async def generation_count():
        async with observer.connect() as connection:
            return await connection.scalar(
                sa.select(sa.func.count()).select_from(generations)
            )

    async def delivery_count():
        async with observer.connect() as connection:
            return await connection.scalar(
                sa.select(sa.func.count()).select_from(deliveries)
            )

    async def read_delivery(delivery_id):
        async with observer.connect() as connection:
            result = await connection.execute(
                sa.select(deliveries).where(deliveries.c.delivery_id == delivery_id)
            )

            return result.mappings().one_or_none()

    async def verify(delivery):
        row = await read_delivery(delivery.delivery_id)

        assert row is not None

        assert dict(row) == {
            "delivery_id": delivery.delivery_id,
            "generation_id": delivery.generation_id,
            "product_id": delivery.product_id,
            "cache_status": delivery.cache_status.value,
            "pre_persistence_latency_ms": (delivery.pre_persistence_latency_ms),
            "created_at": delivery.created_at,
        }

    async def expect_error(label, delivery, expected):
        try:
            await repository.save(delivery)
        except PersistenceError as error:
            assert type(error) is expected
        else:
            raise AssertionError(f"{label}: unexpectedly succeeded")

        print(f"{label}: PASS")

    try:
        assert await repository.health()
        assert await generation_repository.health()
        assert engine.pool.checkedout() == 0

        print("SHARED ENGINE REPOSITORY HEALTH: PASS")

        original_count = await generation_count()

        assert original_count >= 2
        assert await delivery_count() == 0

        async with observer.connect() as connection:
            generation_id = await connection.scalar(
                sa.select(generations.c.generation_id)
                .order_by(generations.c.generation_id)
                .limit(1)
            )

        assert generation_id is not None

        committed = []

        for index, status in enumerate(DeliveryCacheStatus):
            delivery = GenerationDelivery(
                delivery_id=uuid4(),
                generation_id=generation_id,
                product_id=f"repository-delivery-{index}",
                cache_status=status,
                pre_persistence_latency_ms=2.5,
                created_at=datetime.now(UTC),
            )

            await repository.save(delivery)

            assert engine.pool.checkedout() == 0

            await verify(delivery)

            committed.append(delivery)

        assert await delivery_count() == 5

        print("ALL FIVE DELIVERY OUTCOMES: PASS")
        print("INDEPENDENT COMMIT VISIBILITY: PASS")
        print("RELATIONAL MAPPING: PASS (6/6)")
        print("CONNECTION RELEASE AFTER SAVE: PASS")
        print("MULTIPLE DELIVERIES PER GENERATION: PASS")

        await expect_error(
            "DUPLICATE DELIVERY REJECTION",
            committed[0],
            PersistenceError,
        )

        assert engine.pool.checkedout() == 0

        invalid = replace(
            committed[0],
            delivery_id=uuid4(),
            generation_id=uuid4(),
        )

        await expect_error(
            "UNKNOWN GENERATION REJECTION",
            invalid,
            PersistenceError,
        )

        assert engine.pool.checkedout() == 0
        assert await read_delivery(invalid.delivery_id) is None
        assert await delivery_count() == 5

        print("FAILED INSERT RECOVERY: PASS")

        pending = replace(
            committed[0],
            delivery_id=uuid4(),
            product_id="pool-timeout-recovery",
        )

        async with engine.connect():
            assert engine.pool.checkedout() == 1

            await expect_error(
                "BOUNDED POOL ACQUISITION TIMEOUT",
                pending,
                PersistenceTimeoutError,
            )

            assert await read_delivery(pending.delivery_id) is None
            assert await delivery_count() == 5

            print("NO WRITE AFTER POOL TIMEOUT: PASS")

        assert engine.pool.checkedout() == 0

        await repository.save(pending)

        assert engine.pool.checkedout() == 0

        await verify(pending)

        assert await delivery_count() == 6

        print("EXPLICIT SAVE AFTER POOL RECOVERY: PASS")

        for delivery in committed:
            await verify(delivery)

        assert await generation_count() == original_count
        assert await repository.health()
        assert await generation_repository.health()
        assert engine.pool.checkedout() == 0

        print("PREVIOUS DELIVERIES PRESERVED: PASS")
        print("ORIGINAL GENERATION COUNT UNCHANGED: PASS")
        print("FINAL REPOSITORY HEALTH: PASS")

        print("Committed deliveries:", await delivery_count())

    finally:
        await observer.dispose()
        await engine.dispose()

    assert engine.pool.checkedout() == 0
    assert engine.pool.checkedin() == 0

    print("ENGINE DISPOSAL: PASS")
    print("LIVE DELIVERY REPOSITORY VALIDATION: PASS")


if __name__ == "__main__":
    asyncio.run(main())
