"""booking offer_id

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-18 15:00:01.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Fails if any booking exists: there is no offer to link it to. Bookings could not be
    created through the API before offers existed, so none are expected.
    """
    op.add_column("bookings", sa.Column("offer_id", sa.UUID(), nullable=False))
    op.create_foreign_key(
        op.f("fk_bookings_offer_id_offers"),
        "bookings",
        "offers",
        ["offer_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(op.f("uq_bookings_offer_id"), "bookings", ["offer_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("uq_bookings_offer_id"), "bookings", type_="unique")
    op.drop_constraint(op.f("fk_bookings_offer_id_offers"), "bookings", type_="foreignkey")
    op.drop_column("bookings", "offer_id")
