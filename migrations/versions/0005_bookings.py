"""bookings

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "bookings",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("listing_id", sa.UUID(), nullable=False),
        sa.Column("booker_company_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("price_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'CANCELLED', 'COMPLETED')",
            name=op.f("ck_bookings_status_valid"),
        ),
        sa.CheckConstraint("price_minor > 0", name=op.f("ck_bookings_price_positive")),
        sa.CheckConstraint("currency = 'EUR'", name=op.f("ck_bookings_currency_supported")),
        sa.ForeignKeyConstraint(
            ["listing_id"],
            ["listings.id"],
            name=op.f("fk_bookings_listing_id_listings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["booker_company_id"],
            ["companies.id"],
            name=op.f("fk_bookings_booker_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bookings")),
    )
    op.create_index(op.f("ix_bookings_listing_id"), "bookings", ["listing_id"], unique=False)
    op.create_index(
        op.f("ix_bookings_booker_company_id"), "bookings", ["booker_company_id"], unique=False
    )
    op.create_index(
        "uq_bookings_one_active_per_listing",
        "bookings",
        ["listing_id"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_bookings_one_active_per_listing", table_name="bookings")
    op.drop_index(op.f("ix_bookings_booker_company_id"), table_name="bookings")
    op.drop_index(op.f("ix_bookings_listing_id"), table_name="bookings")
    op.drop_table("bookings")
