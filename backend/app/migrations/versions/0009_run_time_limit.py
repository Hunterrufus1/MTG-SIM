"""runs: a time limit, and the time spent playing so far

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
    op.add_column("runs", sa.Column("time_limit_s", sa.Integer(), nullable=True))
    op.add_column("runs", sa.Column("time_used_s", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("runs", "time_used_s")
    op.drop_column("runs", "time_limit_s")
