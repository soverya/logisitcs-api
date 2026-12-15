"""listing search indexes

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15 15:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(
        "ix_listings_open_route",
        "listings",
        ["origin_country", "destination_country", "pickup_from", "id"],
        unique=False,
        postgresql_where=sa.text("status = 'OPEN'"),
    )
    op.create_index(
        "ix_listings_open_pickup",
        "listings",
        ["pickup_from", "id"],
        unique=False,
        postgresql_where=sa.text("status = 'OPEN'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_listings_open_pickup", table_name="listings")
    op.drop_index("ix_listings_open_route", table_name="listings")
