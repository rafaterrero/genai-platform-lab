"""Alembic migration environment."""

import os
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from genai_platform.infrastructure.persistence.models import Base

target_metadata = Base.metadata


def include_name(name, type_, parent_names):
    """Restrict schema comparison to application-owned objects."""
    if type_ == "schema":
        return name == "genai"

    return True


def run_migrations_offline():
    """Generate migration SQL without connecting to a database."""

    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        include_schemas=True,
        version_table_schema="genai",
        include_name=include_name,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Execute migrations with dedicated database credentials."""

    password = (
        Path(os.environ["GENAI_DB_MIGRATION_PASSWORD_FILE"])
        .read_text(encoding="utf-8")
        .strip()
    )

    if not password:
        raise RuntimeError("Empty migration credential")

    url = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("GENAI_DB_MIGRATION_USER", "genai_migrator"),
        password=password,
        host=os.getenv("GENAI_DB_HOST", "postgres"),
        port=int(os.getenv("GENAI_DB_PORT", "5432")),
        database=os.getenv("GENAI_DB_NAME", "genai_platform"),
    )

    engine = create_engine(
        url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": (
                "-c search_path=pg_catalog "
                "-c lock_timeout=5000 "
                "-c statement_timeout=60000"
            ),
        },
    )

    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                include_schemas=True,
                version_table_schema="genai",
                include_name=include_name,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
