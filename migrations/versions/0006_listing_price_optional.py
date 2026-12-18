"""listing asking price optional

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-18 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("listings", "price_minor", existing_type=sa.BigInteger(), nullable=True)
    op.drop_constraint(op.f("ck_listings_price_positive"), "listings", type_="check")
    op.create_check_constraint(
        op.f("ck_listings_price_positive"), "listings", "price_minor IS NULL OR price_minor > 0"
    )


def downgrade() -> None:
    # Fails while any listing has no asking price: there is no price to restore.
    op.drop_constraint(op.f("ck_listings_price_positive"), "listings", type_="check")
    op.create_check_constraint(op.f("ck_listings_price_positive"), "listings", "price_minor > 0")
    op.alter_column("listings", "price_minor", existing_type=sa.BigInteger(), nullable=False)
