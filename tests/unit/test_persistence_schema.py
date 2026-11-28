"""Tests for relational metadata and offline migrations."""

import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from genai_platform.infrastructure.persistence.models import (
    Base,
    GenerationRow,
)

ROOT = Path(__file__).resolve().parents[2]


def test_generation_table_identity():
    table = GenerationRow.__table__

    assert table.name == "generations"
    assert table.schema == "genai"
    assert Base.metadata.tables["genai.generations"] is table
    assert len(table.columns) == 26


def test_generation_primary_key():
    table = GenerationRow.__table__

    assert list(table.primary_key.columns.keys()) == ["generation_id"]
    assert isinstance(table.c.generation_id.type, sa.Uuid)


def test_fingerprint_index_is_not_unique():
    table = GenerationRow.__table__

    index = next(
        item for item in table.indexes if item.name == "ix_generations_fingerprint"
    )

    assert index.unique is False
    assert list(index.columns.keys()) == ["generation_fingerprint"]


def test_nullable_metadata():
    table = GenerationRow.__table__

    for name in (
        "deployment_version",
        "configured_revision",
        "reported_model",
        "verified_revision",
        "revision_evidence",
        "seed",
        "input_tokens",
        "output_tokens",
    ):
        assert table.c[name].nullable


def test_timestamp_is_timezone_aware():
    assert GenerationRow.__table__.c.created_at.type.timezone


def test_data_minimization():
    columns = GenerationRow.__table__.columns.keys()

    assert "messages" not in columns
    assert "request_payload" not in columns
    assert "raw_prompt" not in columns


def test_postgresql_constraints():
    table = GenerationRow.__table__

    constraints = {
        item.name for item in table.constraints if isinstance(item, sa.CheckConstraint)
    }

    assert len(constraints) == 11

    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))

    assert "CREATE TABLE genai.generations" in ddl
    assert "PRIMARY KEY (generation_id)" in ddl
    assert "TIMESTAMP WITH TIME ZONE" in ddl
    assert "ck_generations_revision_evidence" in ddl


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


def test_initial_upgrade_sql():
    ddl = offline_migration("upgrade", "0001_generations")

    assert "CREATE TABLE genai.alembic_version" in ddl
    assert "CREATE TABLE genai.generations" in ddl
    assert "CREATE INDEX ix_generations_fingerprint" in ddl

    assert ("GRANT SELECT, INSERT ON TABLE genai.generations TO genai_runtime") in ddl

    assert "CREATE UNIQUE INDEX ix_generations_fingerprint" not in ddl

    assert "GRANT ALL" not in ddl


def test_initial_downgrade_sql():
    ddl = offline_migration(
        "downgrade",
        "0001_generations:base",
    )

    assert "DROP TABLE genai.generations" in ddl
