"""Validate delivery constraints and runtime database permissions."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from genai_platform.domain.generation_delivery import DeliveryCacheStatus
from genai_platform.infrastructure.persistence.models import (
    GenerationDeliveryRow,
    GenerationRow,
)

url = URL.create(
    "postgresql+psycopg",
    username="genai_runtime",
    password=Path("/run/secrets/password").read_text().strip(),
    host="postgres",
    database="genai_platform",
)

engine = sa.create_engine(
    url,
    poolclass=NullPool,
    hide_parameters=True,
    connect_args={"connect_timeout": 5},
)

generations = GenerationRow.__table__
deliveries = GenerationDeliveryRow.__table__


def expect_error(label, statement, expected):
    try:
        with engine.begin() as connection:
            connection.execute(statement)
    except DBAPIError as exc:
        actual = getattr(exc.orig, "sqlstate", None)
        assert actual == expected, (label, actual, expected)
        print(f"{label}: PASS ({actual})")
    else:
        raise AssertionError(f"{label}: unexpectedly succeeded")


try:
    with engine.connect() as connection:
        generation_id = connection.scalar(
            sa.select(generations.c.generation_id)
            .order_by(generations.c.generation_id)
            .limit(1)
        )

        assert generation_id is not None

    values = {
        "delivery_id": uuid4(),
        "generation_id": generation_id,
        "product_id": "synthetic-delivery",
        "cache_status": "MISS",
        "pre_persistence_latency_ms": 5.25,
        "created_at": datetime.now(UTC),
    }

    def insertion(**changes):
        record = {
            **values,
            "delivery_id": uuid4(),
            **changes,
        }

        return sa.insert(deliveries).values(**record)

    with engine.begin() as connection:
        for index, status in enumerate(DeliveryCacheStatus):
            connection.execute(
                insertion(
                    cache_status=status.value,
                    product_id=f"synthetic-delivery-{index}",
                )
            )

    with engine.connect() as connection:
        rows = connection.execute(sa.select(deliveries)).mappings().all()

        assert len(rows) == 5

        assert {row["generation_id"] for row in rows} == {
            generation_id,
        }

        assert len({row["delivery_id"] for row in rows}) == 5

        assert {row["cache_status"] for row in rows} == {
            status.value for status in DeliveryCacheStatus
        }

        existing_delivery_id = rows[0]["delivery_id"]

    print("ALL FIVE DELIVERY OUTCOMES: PASS")
    print("MULTIPLE DELIVERIES PER GENERATION: PASS")
    print("RUNTIME INSERT AND SELECT: PASS")

    expect_error(
        "DUPLICATE DELIVERY UUID",
        insertion(delivery_id=existing_delivery_id),
        "23505",
    )

    expect_error(
        "UNKNOWN GENERATION UUID",
        insertion(generation_id=uuid4()),
        "23503",
    )

    expect_error(
        "IDENTICAL GENERATION AND DELIVERY UUID",
        insertion(delivery_id=generation_id),
        "23514",
    )

    expect_error(
        "INVALID CACHE STATUS",
        insertion(cache_status="INVALID"),
        "23514",
    )

    expect_error(
        "EMPTY PRODUCT IDENTIFIER",
        insertion(product_id=""),
        "23514",
    )

    expect_error(
        "LEADING WHITESPACE",
        insertion(product_id=" invalid"),
        "23514",
    )

    expect_error(
        "TRAILING WHITESPACE",
        insertion(product_id="invalid "),
        "23514",
    )

    expect_error(
        "PRODUCT IDENTIFIER LENGTH",
        insertion(product_id="x" * 65),
        "22001",
    )

    for label, latency in (
        ("NEGATIVE LATENCY", -1.0),
        ("NAN LATENCY", float("nan")),
        ("INFINITE LATENCY", float("inf")),
        ("NEGATIVE INFINITE LATENCY", float("-inf")),
    ):
        expect_error(
            label,
            insertion(pre_persistence_latency_ms=latency),
            "23514",
        )

    expect_error(
        "INFINITE TIMESTAMP",
        insertion(created_at=sa.text("'infinity'::timestamptz")),
        "23514",
    )

    for column in deliveries.columns:
        expect_error(
            f"NULL REJECTION: {column.name}",
            insertion(**{column.name: None}),
            "23502",
        )

    expect_error(
        "RUNTIME UPDATE DENIED",
        sa.update(deliveries).values(product_id="modified"),
        "42501",
    )

    expect_error(
        "RUNTIME DELETE DENIED",
        sa.delete(deliveries),
        "42501",
    )

    expect_error(
        "RUNTIME TRUNCATE DENIED",
        sa.text("TRUNCATE genai.generation_deliveries"),
        "42501",
    )

    expect_error(
        "RUNTIME ALTER DENIED",
        sa.text(
            "ALTER TABLE genai.generation_deliveries ADD COLUMN unauthorized integer"
        ),
        "42501",
    )

    expect_error(
        "ALEMBIC METADATA READ DENIED",
        sa.text("SELECT * FROM genai.alembic_version"),
        "42501",
    )

    with engine.connect() as connection:
        count = connection.scalar(sa.select(sa.func.count()).select_from(deliveries))

        assert count == 5

        original_count = connection.scalar(
            sa.select(sa.func.count()).select_from(generations)
        )

        assert original_count == 2999

        privileges = connection.execute(
            sa.text("""
            SELECT
                has_table_privilege(
                    current_user,
                    'genai.generation_deliveries',
                    'SELECT'
                ),
                has_table_privilege(
                    current_user,
                    'genai.generation_deliveries',
                    'INSERT'
                ),
                has_table_privilege(
                    current_user,
                    'genai.generation_deliveries',
                    'UPDATE'
                ),
                has_table_privilege(
                    current_user,
                    'genai.generation_deliveries',
                    'DELETE'
                )
        """)
        ).one()

        assert tuple(privileges) == (True, True, False, False)

    print("RUNTIME PRIVILEGES: PASS")
    print("DATA INTEGRITY AFTER REJECTED OPERATIONS: PASS")

finally:
    engine.dispose()

print("DELIVERY AUTHORIZATION AND INTEGRITY: PASS")
