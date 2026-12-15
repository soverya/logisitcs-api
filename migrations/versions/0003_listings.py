"""listings

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15 14:01:58.760343

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "listings",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("load_type", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("origin_city", sa.String(length=120), nullable=False),
        sa.Column("origin_country", sa.String(length=2), nullable=False),
        sa.Column("destination_city", sa.String(length=120), nullable=False),
        sa.Column("destination_country", sa.String(length=2), nullable=False),
        sa.Column("weight_kg", sa.Integer(), nullable=False),
        sa.Column("volume_m3", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("pallets", sa.Integer(), nullable=True),
        sa.Column("loading_meters", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("price_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("pickup_from", sa.Date(), nullable=False),
        sa.Column("pickup_to", sa.Date(), nullable=False),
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
        sa.CheckConstraint("currency = 'EUR'", name=op.f("ck_listings_currency_supported")),
        sa.CheckConstraint(
            "destination_country ~ '^[A-Z]{2}$'",
            name=op.f("ck_listings_destination_country_iso_alpha2"),
        ),
        sa.CheckConstraint("kind IN ('CARGO', 'CAPACITY')", name=op.f("ck_listings_kind_valid")),
        sa.CheckConstraint("load_type IN ('LTL', 'FTL')", name=op.f("ck_listings_load_type_valid")),
        sa.CheckConstraint(
            "origin_country ~ '^[A-Z]{2}$'", name=op.f("ck_listings_origin_country_iso_alpha2")
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'BOOKED', 'COMPLETED', 'CANCELLED')",
            name=op.f("ck_listings_status_valid"),
        ),
        sa.CheckConstraint(
            "NOT (origin_country = destination_country "
            "AND lower(origin_city) = lower(destination_city))",
            name=op.f("ck_listings_route_endpoints_differ"),
        ),
        sa.CheckConstraint(
            "loading_meters IS NULL OR loading_meters > 0",
            name=op.f("ck_listings_loading_meters_positive"),
        ),
        sa.CheckConstraint(
            "pallets IS NULL OR pallets > 0", name=op.f("ck_listings_pallets_positive")
        ),
        sa.CheckConstraint(
            "pickup_to >= pickup_from", name=op.f("ck_listings_pickup_window_ordered")
        ),
        sa.CheckConstraint("price_minor > 0", name=op.f("ck_listings_price_positive")),
        sa.CheckConstraint(
            "volume_m3 IS NULL OR volume_m3 > 0", name=op.f("ck_listings_volume_positive")
        ),
        sa.CheckConstraint("weight_kg > 0", name=op.f("ck_listings_weight_positive")),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_listings_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_listings")),
    )
    op.create_index(op.f("ix_listings_company_id"), "listings", ["company_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_listings_company_id"), table_name="listings")
    op.drop_table("listings")
