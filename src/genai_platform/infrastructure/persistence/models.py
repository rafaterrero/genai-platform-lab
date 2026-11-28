"""Relational mappings for durable generation records."""

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base metadata for persistence models."""


class GenerationRow(Base):
    """Relational representation of a completed generation."""

    __table__ = sa.Table(
        "generations",
        Base.metadata,
        sa.Column("generation_id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("generation_fingerprint", sa.String(64), nullable=False),
        sa.Column("provider_name", sa.Text(), nullable=False),
        sa.Column("model_profile", sa.Text(), nullable=False),
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.Column("serving_id", sa.Text(), nullable=False),
        sa.Column("deployment_version", sa.Text()),
        sa.Column("configured_revision", sa.Text()),
        sa.Column("reported_model", sa.Text()),
        sa.Column("verified_revision", sa.Text()),
        sa.Column("revision_evidence", sa.Text()),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("prompt_fingerprint", sa.String(64), nullable=False),
        sa.Column("prompt_builder_version", sa.Text(), nullable=False),
        sa.Column("policy_version", sa.Text(), nullable=False),
        sa.Column("temperature", sa.Double(), nullable=False),
        sa.Column("max_tokens", sa.BigInteger(), nullable=False),
        sa.Column("seed", sa.BigInteger()),
        sa.Column("finish_reason", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger()),
        sa.Column("output_tokens", sa.BigInteger()),
        sa.Column("inference_latency_ms", sa.Double(), nullable=False),
        sa.Column("generation_latency_ms", sa.Double(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(product_id) BETWEEN 1 AND 64",
            name="ck_generations_product_id",
        ),
        sa.CheckConstraint(
            "char_length(description) BETWEEN 1 AND 4000",
            name="ck_generations_description",
        ),
        sa.CheckConstraint(
            "generation_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_generations_fingerprint",
        ),
        sa.CheckConstraint(
            "prompt_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_generations_prompt_fingerprint",
        ),
        sa.CheckConstraint(
            "temperature BETWEEN 0 AND 2",
            name="ck_generations_temperature",
        ),
        sa.CheckConstraint(
            "max_tokens > 0",
            name="ck_generations_max_tokens",
        ),
        sa.CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name="ck_generations_input_tokens",
        ),
        sa.CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name="ck_generations_output_tokens",
        ),
        sa.CheckConstraint(
            "inference_latency_ms >= 0 AND "
            "inference_latency_ms < 'Infinity'::double precision",
            name="ck_generations_inference_latency",
        ),
        sa.CheckConstraint(
            "generation_latency_ms >= 0 AND "
            "generation_latency_ms < 'Infinity'::double precision",
            name="ck_generations_generation_latency",
        ),
        sa.CheckConstraint(
            "(verified_revision IS NULL) = (revision_evidence IS NULL)",
            name="ck_generations_revision_evidence",
        ),
        sa.Index(
            "ix_generations_fingerprint",
            "generation_fingerprint",
            unique=False,
        ),
        schema="genai",
    )


class GenerationDeliveryRow(Base):
    """Relational representation of an individual content delivery."""

    __table__ = sa.Table(
        "generation_deliveries",
        Base.metadata,
        sa.Column("delivery_id", sa.Uuid(), primary_key=True),
        sa.Column("generation_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.String(64), nullable=False),
        sa.Column("cache_status", sa.String(16), nullable=False),
        sa.Column(
            "pre_persistence_latency_ms",
            sa.Double(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["generation_id"],
            ["genai.generations.generation_id"],
            name="fk_generation_deliveries_generation",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "delivery_id <> generation_id",
            name="ck_generation_deliveries_independent_ids",
        ),
        sa.CheckConstraint(
            "char_length(product_id) BETWEEN 1 AND 64 AND "
            "product_id !~ '^[[:space:]]|[[:space:]]$'",
            name="ck_generation_deliveries_product_id",
        ),
        sa.CheckConstraint(
            "cache_status IN ('DISABLED', 'MISS', 'L1_HIT', 'L2_HIT', 'COALESCED')",
            name="ck_generation_deliveries_cache_status",
        ),
        sa.CheckConstraint(
            "pre_persistence_latency_ms >= 0 AND "
            "pre_persistence_latency_ms < 'Infinity'::double precision",
            name="ck_generation_deliveries_latency",
        ),
        sa.CheckConstraint(
            "isfinite(created_at)",
            name="ck_generation_deliveries_created_at",
        ),
        sa.Index(
            "ix_generation_deliveries_generation_id",
            "generation_id",
            unique=False,
        ),
        schema="genai",
    )
