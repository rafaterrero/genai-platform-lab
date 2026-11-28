"""Tests for database configuration and engine creation."""

from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from genai_platform.config import Settings
from genai_platform.infrastructure.persistence.database import (
    create_database_engine,
)


def test_persistence_disabled_by_default():
    settings = Settings(_env_file=None)

    assert settings.persistence_enabled is False
    assert settings.db_pool_size == 5
    assert settings.db_max_overflow == 2


def test_persistence_environment(monkeypatch, tmp_path):
    path = tmp_path / "synthetic-credential"

    monkeypatch.setenv("GENAI_PERSISTENCE_ENABLED", "true")
    monkeypatch.setenv("GENAI_DB_PASSWORD_FILE", str(path))
    monkeypatch.setenv("GENAI_DB_POOL_SIZE", "4")
    monkeypatch.setenv("GENAI_DB_MAX_OVERFLOW", "1")

    settings = Settings(_env_file=None)

    assert settings.persistence_enabled is True
    assert settings.db_password_file == path
    assert settings.db_pool_size == 4
    assert settings.db_max_overflow == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("db_host", ""),
        ("db_name", ""),
        ("db_user", ""),
        ("db_port", 0),
        ("db_port", 65536),
        ("db_pool_size", 0),
        ("db_max_overflow", -1),
        ("db_pool_timeout", 0),
        ("db_pool_timeout", float("inf")),
        ("db_connect_timeout", 1),
        ("db_statement_timeout_ms", 0),
        ("db_lock_timeout_ms", 0),
        ("persistence_timeout_seconds", 0),
        ("persistence_timeout_seconds", float("nan")),
        ("persistence_readiness_timeout_seconds", 0),
        ("persistence_readiness_timeout_seconds", float("inf")),
    ],
)
def test_invalid_database_configuration(field, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_missing_credential_configuration():
    settings = Settings(_env_file=None)

    with pytest.raises(RuntimeError, match="credential file is required"):
        create_database_engine(settings)


def test_unreadable_credential_file(tmp_path):
    settings = Settings(
        _env_file=None,
        db_password_file=tmp_path / "missing",
    )

    with pytest.raises(RuntimeError, match="could not be read"):
        create_database_engine(settings)


def test_invalid_credential_encoding(tmp_path):
    path = tmp_path / "synthetic-credential"
    path.write_bytes(b"\xff")

    settings = Settings(
        _env_file=None,
        db_password_file=path,
    )

    with pytest.raises(RuntimeError, match="could not be read"):
        create_database_engine(settings)


def test_empty_credential_file(tmp_path):
    path = tmp_path / "synthetic-credential"
    path.write_text("   \n")

    settings = Settings(
        _env_file=None,
        db_password_file=path,
    )

    with pytest.raises(RuntimeError, match="credential is empty"):
        create_database_engine(settings)


def test_create_database_engine(monkeypatch, tmp_path):
    path = tmp_path / "synthetic-credential"
    path.write_text("synthetic-value\n")

    settings = Settings(
        _env_file=None,
        persistence_enabled=True,
        db_password_file=path,
    )

    factory = Mock()

    monkeypatch.setattr(
        "genai_platform.infrastructure.persistence.database.create_async_engine",
        factory,
    )

    engine = create_database_engine(settings)

    assert engine is factory.return_value

    url = factory.call_args.args[0]
    kwargs = factory.call_args.kwargs

    assert url.drivername == "postgresql+psycopg"
    assert url.username == "genai_runtime"
    assert url.password == "synthetic-value"
    assert url.host == "postgres"
    assert url.database == "genai_platform"
    assert url.port == 5432
    assert "synthetic-value" not in str(url)

    assert kwargs["pool_size"] == 5
    assert kwargs["max_overflow"] == 2
    assert kwargs["pool_timeout"] == 5.0
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["hide_parameters"] is True

    assert kwargs["connect_args"] == {
        "connect_timeout": 5,
        "options": ("-c statement_timeout=5000 -c lock_timeout=3000"),
    }
