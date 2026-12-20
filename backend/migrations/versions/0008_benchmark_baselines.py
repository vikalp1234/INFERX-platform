"""benchmark baselines: a name pointing at a benchmark ID (never any prompt or generated text)

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "benchmark_baselines",
        sa.Column("name", sa.String(64), primary_key=True),
        sa.Column("benchmark_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("benchmark_baselines")
