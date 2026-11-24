"""cards table synced from Scryfall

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
        "cards",
        sa.Column("oracle_id", sa.String(36), primary_key=True),
        sa.Column("scryfall_id", sa.String(36), nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("lookup_name", sa.Text, nullable=False),
        sa.Column("color_identity", sa.JSON, nullable=False),
        sa.Column("type_line", sa.Text, nullable=False),
        sa.Column("cmc", sa.Float, nullable=False),
        sa.Column("legalities", sa.JSON, nullable=False),
        sa.Column("image_uris", sa.JSON, nullable=True),
    )
    op.create_index("ix_cards_name", "cards", ["name"])
    op.create_index("ix_cards_lookup_name", "cards", ["lookup_name"])


def downgrade() -> None:
    op.drop_table("cards")
