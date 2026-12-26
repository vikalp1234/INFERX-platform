"""precision matrices: counts, codes, IDs and agreement numbers (never prompt or output text)

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "benchmark_matrices",
        sa.Column("matrix_id", sa.String(64), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.String(64)),
        sa.Column("prompt_sha256", sa.String(64), nullable=False),
        sa.Column("prompt_chars", sa.Integer, nullable=False),
        sa.Column("config", sa.JSON, nullable=False),
        sa.Column("variants", sa.JSON, nullable=False),
    )
    op.create_index("ix_benchmark_matrices_created_at", "benchmark_matrices", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_benchmark_matrices_created_at", table_name="benchmark_matrices")
    op.drop_table("benchmark_matrices")
