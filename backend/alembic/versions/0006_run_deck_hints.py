"""run decks: the themes and card tags (deck hints) the run used

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("run_decks", sa.Column("hints", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("run_decks", "hints")
