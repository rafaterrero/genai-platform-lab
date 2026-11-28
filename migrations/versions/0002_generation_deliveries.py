"""Create durable generation delivery storage.

Revision ID: 0002_generation_deliveries
Revises: 0001_generations
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_generation_deliveries"
down_revision = "0001_generations"
branch_labels = None
depends_on = None


def upgrade():
    """Add delivery storage without modifying historical generations."""

    op.create_table(
        "generation_deliveries",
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
        schema="genai",
    )

    op.create_index(
        "ix_generation_deliveries_generation_id",
        "generation_deliveries",
        ["generation_id"],
        unique=False,
        schema="genai",
    )

    op.execute("REVOKE ALL ON TABLE genai.generation_deliveries FROM PUBLIC")

    op.execute(
        "GRANT SELECT, INSERT ON TABLE genai.generation_deliveries TO genai_runtime"
    )


def downgrade():
    """Remove delivery storage without deleting original generations.

    This operation destroys stored delivery records.
    """

    op.drop_index(
        "ix_generation_deliveries_generation_id",
        table_name="generation_deliveries",
        schema="genai",
    )

    op.drop_table(
        "generation_deliveries",
        schema="genai",
    )
