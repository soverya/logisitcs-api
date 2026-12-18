import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import CHAR, TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_UUID_DEFAULT = text("gen_random_uuid()")
_NOW = text("now()")


class BookingStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


_STATUS_VALUES = ", ".join(f"'{member.value}'" for member in BookingStatus)


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        CheckConstraint("price_minor > 0", name="price_positive"),
        CheckConstraint("currency = 'EUR'", name="currency_supported"),
        # Second line of defence against double-booking (design decision 4): at most one
        # ACTIVE booking per listing. Cancelled and completed bookings are history and
        # stay outside the index, so a listing can be booked again after a cancellation.
        Index(
            "uq_bookings_one_active_per_listing",
            "listing_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=_UUID_DEFAULT
    )
    # The owner is listing.company_id; it is not copied here so it cannot drift.
    listing_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), index=True
    )
    booker_company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    # The accepted offer this deal came from. Unique: one offer forms at most one booking,
    # even after that booking is cancelled.
    offer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("offers.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[str] = mapped_column(String(16), default=BookingStatus.ACTIVE.value)

    # Copied from the accepted offer, so the deal keeps its price whatever happens later.
    price_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3))

    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=_NOW, onupdate=_NOW
    )
