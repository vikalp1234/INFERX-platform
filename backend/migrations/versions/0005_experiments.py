"""experiments, experiment runs and point tags on benchmark records

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "experiments",
        sa.Column("experiment_id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("question", sa.String(500), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("warmup_runs", sa.Integer(), nullable=False),
        sa.Column("measured_runs", sa.Integer(), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("prompt_sha256", sa.String(64)),
        sa.Column("prompt_chars", sa.Integer()),
        sa.Column("sweep_targets", sa.JSON(none_as_null=True)),
        sa.Column("sweep_filler", sa.String(500)),
        sa.Column("sweep_filler_version", sa.String(32)),
    )
    op.create_index("ix_experiments_created_at", "experiments", ["created_at"])
    op.create_table(
        "experiment_runs",
        sa.Column("run_id", sa.String(64), primary_key=True),
        sa.Column("experiment_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("points_planned", sa.Integer(), nullable=False),
        sa.Column("points_done", sa.Integer(), nullable=False),
    )
    op.create_index("ix_experiment_runs_experiment_id", "experiment_runs", ["experiment_id"])
    with op.batch_alter_table("benchmark_runs") as batch:
        batch.add_column(sa.Column("experiment_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("experiment_run_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("point_index", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("point_label", sa.String(64), nullable=True))
        batch.add_column(sa.Column("kv_cache_estimate_bytes", sa.Integer(), nullable=True))
        batch.create_index("ix_benchmark_runs_experiment_id", ["experiment_id"])
        batch.create_index("ix_benchmark_runs_experiment_run_id", ["experiment_run_id"])


def downgrade() -> None:
    with op.batch_alter_table("benchmark_runs") as batch:
        batch.drop_index("ix_benchmark_runs_experiment_run_id")
        batch.drop_index("ix_benchmark_runs_experiment_id")
        batch.drop_column("kv_cache_estimate_bytes")
        batch.drop_column("point_label")
        batch.drop_column("point_index")
        batch.drop_column("experiment_run_id")
        batch.drop_column("experiment_id")
    op.drop_index("ix_experiment_runs_experiment_id", table_name="experiment_runs")
    op.drop_table("experiment_runs")
    op.drop_index("ix_experiments_created_at", table_name="experiments")
    op.drop_table("experiments")
