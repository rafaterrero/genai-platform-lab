"""Asynchronous database engine configuration."""

from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from genai_platform.config import Settings


def create_database_engine(settings: Settings) -> AsyncEngine:
    """Create a bounded database engine using a file-backed credential."""

    if settings.db_password_file is None:
        raise RuntimeError("Database credential file is required")

    try:
        password = settings.db_password_file.read_text(encoding="utf-8").strip()

    except (OSError, UnicodeError):
        raise RuntimeError("Database credential file could not be read") from None

    if not password:
        raise RuntimeError("Database credential is empty")

    url = URL.create(
        drivername="postgresql+psycopg",
        username=settings.db_user,
        password=password,
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )

    return create_async_engine(
        url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "connect_timeout": settings.db_connect_timeout,
            "options": (
                f"-c statement_timeout={settings.db_statement_timeout_ms} "
                f"-c lock_timeout={settings.db_lock_timeout_ms}"
            ),
        },
    )
