"""Create durable generation storage.

Revision ID: 0001_generations
Revises: None
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_generations"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    """Create generation storage and explicit runtime permissions."""

    op.create_table(
        "generations",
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
        schema="genai",
    )

    op.create_index(
        "ix_generations_fingerprint",
        "generations",
        ["generation_fingerprint"],
        unique=False,
        schema="genai",
    )

    op.execute("REVOKE ALL ON TABLE genai.generations FROM PUBLIC")

    op.execute("GRANT SELECT, INSERT ON TABLE genai.generations TO genai_runtime")


def downgrade():
    """Remove generation storage.

    This operation destroys stored generation records.
    """

    op.drop_index(
        "ix_generations_fingerprint",
        table_name="generations",
        schema="genai",
    )

    op.drop_table("generations", schema="genai")
