"""benchmark jobs: status, counts and IDs only (never any prompt or generated text)

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "benchmark_jobs",
        sa.Column("job_id", sa.String(64), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("label", sa.String(64)),
        sa.Column("completed_runs", sa.Integer(), nullable=False),
        sa.Column("total_runs", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("benchmark_id", sa.String(64)),
        sa.Column("error_code", sa.String(64)),
    )
    op.create_index("ix_benchmark_jobs_created_at", "benchmark_jobs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_benchmark_jobs_created_at", table_name="benchmark_jobs")
    op.drop_table("benchmark_jobs")
