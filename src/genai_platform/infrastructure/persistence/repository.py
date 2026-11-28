"""Asynchronous SQLAlchemy persistence adapter."""

import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncEngine

from genai_platform.domain.exceptions import (
    PersistenceCommitUnknownError,
    PersistenceError,
    PersistenceTimeoutError,
    PersistenceUnavailableError,
)
from genai_platform.domain.generation_record import GenerationRecord
from genai_platform.infrastructure.persistence.models import GenerationRow


def _record_values(record: GenerationRecord) -> dict:
    """Map a domain record to relational column values."""

    provenance = record.provenance
    identity = provenance.configured

    return {
        "generation_id": record.generation_id,
        "product_id": record.product_id,
        "description": record.description,
        "generation_fingerprint": record.generation_fingerprint,
        "provider_name": identity.provider,
        "model_profile": identity.profile_id,
        "model_id": identity.model_id,
        "serving_id": identity.serving_id,
        "deployment_version": identity.deployment_version,
        "configured_revision": identity.configured_revision,
        "reported_model": provenance.reported_model,
        "verified_revision": provenance.verified_revision,
        "revision_evidence": provenance.revision_evidence,
        "prompt_version": record.prompt_version,
        "prompt_fingerprint": record.prompt_fingerprint,
        "prompt_builder_version": record.prompt_builder_version,
        "policy_version": record.policy_version,
        "temperature": record.temperature,
        "max_tokens": record.max_tokens,
        "seed": record.seed,
        "finish_reason": record.finish_reason,
        "input_tokens": record.input_tokens,
        "output_tokens": record.output_tokens,
        "inference_latency_ms": record.inference_latency_ms,
        "generation_latency_ms": record.generation_latency_ms,
        "created_at": record.created_at,
    }


def _normalize_error(exc: SQLAlchemyError) -> PersistenceError:
    """Translate infrastructure errors without exposing sensitive data."""

    if isinstance(exc, PoolTimeoutError):
        return PersistenceTimeoutError("Database connection acquisition timed out")

    if isinstance(exc, DBAPIError):
        state = getattr(exc.orig, "sqlstate", None) or ""

        if (
            exc.connection_invalidated
            or state.startswith("08")
            or state in {"57P01", "57P02", "57P03", "53300"}
            or (not state and isinstance(exc, OperationalError))
        ):
            return PersistenceUnavailableError("Database connection is unavailable")

    return PersistenceError("Generation persistence failed")


class SQLAlchemyGenerationRepository:
    """Persist completed generations using an externally owned engine."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def save(self, record: GenerationRecord) -> None:
        """Insert a generation and return after commit and release."""

        statement = sa.insert(GenerationRow.__table__).values(**_record_values(record))

        phase = "write"

        try:
            async with self._engine.connect() as connection:
                await connection.execute(statement)

                phase = "commit"
                await connection.commit()

                phase = "release"

        except SQLAlchemyError as exc:
            if phase == "commit":
                raise PersistenceCommitUnknownError(
                    "Generation commit outcome could not be established"
                ) from None

            if phase == "release":
                raise PersistenceError(
                    "Generation committed but connection cleanup failed"
                ) from None

            raise _normalize_error(exc) from None

    async def health(self) -> bool:
        """Check database connectivity and generation table access."""

        statement = sa.select(GenerationRow.__table__.c.generation_id).limit(0)

        try:
            async with self._engine.connect() as connection:
                await connection.execute(statement)

        except SQLAlchemyError:
            return False

        return True
