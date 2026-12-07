"""benchmark protocol fields

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("benchmark_runs") as batch:
        batch.add_column(sa.Column("protocol_version", sa.String(32), nullable=True))
        batch.add_column(sa.Column("prompt_sha256", sa.String(64), nullable=True))
        batch.add_column(sa.Column("prompt_chars", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("benchmark_runs") as batch:
        batch.drop_column("prompt_chars")
        batch.drop_column("prompt_sha256")
        batch.drop_column("protocol_version")
