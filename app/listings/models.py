import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import CHAR, TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_UUID_DEFAULT = text("gen_random_uuid()")
_NOW = text("now()")


class ListingKind(enum.StrEnum):
    CARGO = "CARGO"  # needs transport
    CAPACITY = "CAPACITY"  # spare truck space


class LoadType(enum.StrEnum):
    LTL = "LTL"
    FTL = "FTL"


class ListingStatus(enum.StrEnum):
    OPEN = "OPEN"
    BOOKED = "BOOKED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


def _in(column: str, enum_cls: type[enum.StrEnum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint(_in("kind", ListingKind), name="kind_valid"),
        CheckConstraint(_in("load_type", LoadType), name="load_type_valid"),
        CheckConstraint(_in("status", ListingStatus), name="status_valid"),
        CheckConstraint("weight_kg > 0", name="weight_positive"),
        CheckConstraint("volume_m3 IS NULL OR volume_m3 > 0", name="volume_positive"),
        CheckConstraint("pallets IS NULL OR pallets > 0", name="pallets_positive"),
        CheckConstraint(
            "loading_meters IS NULL OR loading_meters > 0", name="loading_meters_positive"
        ),
        CheckConstraint("price_minor IS NULL OR price_minor > 0", name="price_positive"),
        CheckConstraint("currency = 'EUR'", name="currency_supported"),
        CheckConstraint("pickup_to >= pickup_from", name="pickup_window_ordered"),
        CheckConstraint("origin_country ~ '^[A-Z]{2}$'", name="origin_country_iso_alpha2"),
        CheckConstraint(
            "destination_country ~ '^[A-Z]{2}$'", name="destination_country_iso_alpha2"
        ),
        CheckConstraint(
            "NOT (origin_country = destination_country "
            "AND lower(origin_city) = lower(destination_city))",
            name="route_endpoints_differ",
        ),
        # Search only ever returns OPEN listings, so the search indexes cover only those
        # rows. Both end in `id` to match the (sort key, id) paging order.
        # Route search: country filters, then the default order (earliest pickup first).
        Index(
            "ix_listings_open_route",
            "origin_country",
            "destination_country",
            "pickup_from",
            "id",
            postgresql_where=text("status = 'OPEN'"),
        ),
        # Default search with no route filter.
        Index(
            "ix_listings_open_pickup",
            "pickup_from",
            "id",
            postgresql_where=text("status = 'OPEN'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=_UUID_DEFAULT
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    load_type: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default=ListingStatus.OPEN.value)

    origin_city: Mapped[str] = mapped_column(String(120))
    origin_country: Mapped[str] = mapped_column(String(2))
    destination_city: Mapped[str] = mapped_column(String(120))
    destination_country: Mapped[str] = mapped_column(String(2))

    weight_kg: Mapped[int] = mapped_column(Integer)
    volume_m3: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    pallets: Mapped[int | None] = mapped_column(Integer)
    loading_meters: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))

    # Optional asking price; NULL means the owner waits for offers.
    price_minor: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3), default="EUR")

    pickup_from: Mapped[date] = mapped_column(Date)
    pickup_to: Mapped[date] = mapped_column(Date)

    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=_NOW, onupdate=_NOW
    )
