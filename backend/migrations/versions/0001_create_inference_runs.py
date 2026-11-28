"""create inference_runs

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inference_runs",
        sa.Column("request_id", sa.String(64), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("model_id", sa.String(256), nullable=False),
        sa.Column("revision", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("finish_reason", sa.String(16)),
        sa.Column("error_code", sa.String(64)),
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("token_offsets_ns", sa.JSON(), nullable=False),
        sa.Column("ttft_ms", sa.Float()),
        sa.Column("tpot_ms", sa.Float()),
        sa.Column("decode_tps", sa.Float()),
        sa.Column("total_ms", sa.Float()),
        sa.Column("environment", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
    )
    op.create_index("ix_inference_runs_created_at", "inference_runs", ["created_at"])
    op.create_index("ix_inference_runs_status", "inference_runs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_inference_runs_status", table_name="inference_runs")
    op.drop_index("ix_inference_runs_created_at", table_name="inference_runs")
    op.drop_table("inference_runs")
