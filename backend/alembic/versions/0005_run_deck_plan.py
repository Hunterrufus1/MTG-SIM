"""run decks: the deck type its owner forced, and Forge's read of the deck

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
    op.add_column("run_decks", sa.Column("archetype_override", sa.String(length=12), nullable=True))
    op.add_column("run_decks", sa.Column("plan", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("run_decks", "plan")
    op.drop_column("run_decks", "archetype_override")
