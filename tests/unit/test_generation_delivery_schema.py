"""Validate delivery relational metadata and additive migrations."""

import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from genai_platform.domain.generation_delivery import DeliveryCacheStatus
from genai_platform.infrastructure.persistence.models import (
    Base,
    GenerationDeliveryRow,
    GenerationRow,
)

ROOT = Path(__file__).resolve().parents[2]


def offline_migration(*arguments):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            *arguments,
            "--sql",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )

    return result.stdout


@pytest.fixture
def table():
    return GenerationDeliveryRow.__table__


def test_delivery_table_identity(table):
    assert table.name == "generation_deliveries"
    assert table.schema == "genai"

    assert Base.metadata.tables["genai.generation_deliveries"] is table

    assert list(table.columns.keys()) == [
        "delivery_id",
        "generation_id",
        "product_id",
        "cache_status",
        "pre_persistence_latency_ms",
        "created_at",
    ]


def test_primary_key(table):
    assert list(table.primary_key.columns.keys()) == ["delivery_id"]

    assert isinstance(table.c.delivery_id.type, sa.Uuid)


def test_foreign_key(table):
    assert len(table.foreign_keys) == 1

    foreign_key = next(iter(table.foreign_keys))

    assert foreign_key.target_fullname == "genai.generations.generation_id"

    assert foreign_key.column is GenerationRow.__table__.c.generation_id
    assert foreign_key.ondelete == "RESTRICT"


def test_generation_index_is_not_unique(table):
    assert len(table.indexes) == 1

    index = next(iter(table.indexes))

    assert index.name == "ix_generation_deliveries_generation_id"
    assert index.unique is False
    assert list(index.columns.keys()) == ["generation_id"]


def test_all_columns_are_required(table):
    assert all(not column.nullable for column in table.columns)


def test_column_types(table):
    assert isinstance(table.c.generation_id.type, sa.Uuid)
    assert table.c.product_id.type.length == 64
    assert table.c.cache_status.type.length == 16

    assert isinstance(
        table.c.pre_persistence_latency_ms.type,
        sa.Double,
    )

    assert table.c.created_at.type.timezone


def test_check_constraints(table):
    constraints = {
        item.name for item in table.constraints if isinstance(item, sa.CheckConstraint)
    }

    assert constraints == {
        "ck_generation_deliveries_independent_ids",
        "ck_generation_deliveries_product_id",
        "ck_generation_deliveries_cache_status",
        "ck_generation_deliveries_latency",
        "ck_generation_deliveries_created_at",
    }


def test_domain_cache_status_alignment(table):
    constraint = next(
        item
        for item in table.constraints
        if item.name == "ck_generation_deliveries_cache_status"
    )

    statuses = ", ".join(f"'{status.value}'" for status in DeliveryCacheStatus)

    assert str(constraint.sqltext) == (f"cache_status IN ({statuses})")


def test_postgresql_ddl(table):
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))

    assert "CREATE TABLE genai.generation_deliveries" in ddl
    assert "PRIMARY KEY (delivery_id)" in ddl
    assert "ON DELETE RESTRICT" in ddl
    assert "DOUBLE PRECISION" in ddl
    assert "TIMESTAMP WITH TIME ZONE" in ddl
    assert "isfinite(created_at)" in ddl


def test_additive_upgrade_sql():
    ddl = offline_migration(
        "upgrade",
        "0001_generations:0002_generation_deliveries",
    )

    assert "CREATE TABLE genai.generation_deliveries" in ddl

    assert "CREATE INDEX ix_generation_deliveries_generation_id" in ddl

    assert (
        "GRANT SELECT, INSERT ON TABLE "
        "genai.generation_deliveries TO genai_runtime" in ddl
    )

    assert "REVOKE ALL ON TABLE genai.generation_deliveries FROM PUBLIC" in ddl

    assert "CREATE TABLE genai.generations" not in ddl
    assert "ALTER TABLE genai.generations" not in ddl
    assert "DROP TABLE" not in ddl
    assert "GRANT ALL" not in ddl

    assert "0002_generation_deliveries" in ddl


def test_metadata_constraints_match_upgrade(table):
    ddl = offline_migration(
        "upgrade",
        "0001_generations:0002_generation_deliveries",
    )

    for constraint in table.constraints:
        if isinstance(
            constraint,
            (sa.CheckConstraint, sa.ForeignKeyConstraint),
        ):
            assert constraint.name in ddl

        if isinstance(constraint, sa.CheckConstraint):
            assert str(constraint.sqltext) in ddl


def test_delivery_only_downgrade_sql():
    ddl = offline_migration(
        "downgrade",
        "0002_generation_deliveries:0001_generations",
    )

    assert "DROP TABLE genai.generation_deliveries" in ddl
    assert "DROP TABLE genai.generations" not in ddl
    assert "DELETE FROM genai.generations" not in ddl
    assert "ALTER TABLE genai.generations" not in ddl


def test_complete_upgrade_chain():
    ddl = offline_migration("upgrade", "head")

    generation_position = ddl.index("CREATE TABLE genai.generations")

    delivery_position = ddl.index("CREATE TABLE genai.generation_deliveries")

    assert generation_position < delivery_position


def test_complete_downgrade_chain():
    ddl = offline_migration(
        "downgrade",
        "0002_generation_deliveries:base",
    )

    delivery_position = ddl.index("DROP TABLE genai.generation_deliveries")

    generation_position = ddl.index("DROP TABLE genai.generations")

    assert delivery_position < generation_position
