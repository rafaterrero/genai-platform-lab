"""Validate the asynchronous repository against real PostgreSQL."""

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
from genai_platform.domain.generation_record import GenerationRecord
from genai_platform.domain.model_identity import (
    ModelIdentity,
    ModelProvenance,
)
from genai_platform.infrastructure.persistence.models import GenerationRow
from genai_platform.infrastructure.persistence.repository import (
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

    # Deliberately small pool to validate exhaustion.
    engine = create_async_engine(
        url,
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.5,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c statement_timeout=5000 -c lock_timeout=5000",
        },
    )

    verifier = create_async_engine(
        url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )

    repository = SQLAlchemyGenerationRepository(engine)
    table = GenerationRow.__table__

    record = GenerationRecord(
        generation_id=uuid4(),
        product_id="repository-validation",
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
        generation_fingerprint="c" * 64,
        prompt_version="1.0.0",
        prompt_fingerprint="d" * 64,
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

    try:
        assert await repository.health()
        assert engine.pool.checkedout() == 0

        print("REPOSITORY HEALTH: PASS")

        await repository.save(record)

        assert engine.pool.checkedout() == 0

        print("ASYNC INSERT AND COMMIT: PASS")
        print("CONNECTION RELEASE: PASS")

        # Verify committed data using an independent engine.
        async with verifier.connect() as connection:
            result = await connection.execute(
                sa.select(table).where(table.c.generation_id == record.generation_id)
            )

            row = dict(result.mappings().one())

        expected = {
            "generation_id": record.generation_id,
            "product_id": "repository-validation",
            "description": "A synthetic product description.",
            "generation_fingerprint": "c" * 64,
            "provider_name": "synthetic-provider",
            "model_profile": "retail-fast",
            "model_id": "synthetic-model",
            "serving_id": "synthetic-serving-id",
            "deployment_version": "test-v1",
            "configured_revision": "revision-a",
            "reported_model": "synthetic-serving-id",
            "verified_revision": "revision-a",
            "revision_evidence": "synthetic-verification",
            "prompt_version": "1.0.0",
            "prompt_fingerprint": "d" * 64,
            "prompt_builder_version": "1.0.0",
            "policy_version": "1.0.0",
            "temperature": 0.0,
            "max_tokens": 512,
            "seed": 42,
            "finish_reason": "stop",
            "input_tokens": 275,
            "output_tokens": 34,
            "inference_latency_ms": 380.0,
            "generation_latency_ms": 390.0,
            "created_at": record.created_at,
        }

        assert len(row) == 26
        assert row == expected

        print("RELATIONAL MAPPING: PASS (26/26)")
        print("INDEPENDENT COMMIT VISIBILITY: PASS")

        # Duplicate UUID must fail without poisoning the pool.
        try:
            await repository.save(record)
        except PersistenceError as exc:
            assert type(exc) is PersistenceError
        else:
            raise AssertionError("Duplicate UUID was accepted")

        assert engine.pool.checkedout() == 0
        assert await repository.health()

        print("DUPLICATE UUID REJECTION: PASS")
        print("CONNECTION RECOVERY AFTER FAILURE: PASS")

        second = replace(record, generation_id=uuid4())

        # Exhaust the only available connection.
        async with engine.connect():
            assert engine.pool.checkedout() == 1

            try:
                await repository.save(second)
            except PersistenceTimeoutError:
                print("POOL EXHAUSTION: PASS")
            else:
                raise AssertionError("Expected pool timeout")

            assert engine.pool.checkedout() == 1

        assert engine.pool.checkedout() == 0

        # The failed acquisition must not have written any data.
        async with verifier.connect() as connection:
            count = await connection.scalar(
                sa.select(sa.func.count())
                .select_from(table)
                .where(table.c.generation_id == second.generation_id)
            )

            assert count == 0

        print("NO WRITE AFTER POOL TIMEOUT: PASS")

        # Explicit new operation after the pool becomes available.
        await repository.save(second)

        print("POOL RECOVERY: PASS")

        async with verifier.connect() as connection:
            count = await connection.scalar(
                sa.select(sa.func.count())
                .select_from(table)
                .where(table.c.generation_fingerprint == "c" * 64)
            )

            assert count == 2

        assert engine.pool.checkedout() == 0

        print("REPEATED FINGERPRINT: PASS")
        print("FINAL DATA INTEGRITY: PASS")

    finally:
        await engine.dispose()
        await verifier.dispose()

    assert engine.pool.checkedout() == 0
    assert engine.pool.checkedin() == 0

    print("ENGINE DISPOSAL: PASS")
    print("LIVE REPOSITORY VALIDATION: PASS")


asyncio.run(main())
