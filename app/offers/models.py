import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import CHAR, TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_UUID_DEFAULT = text("gen_random_uuid()")
_NOW = text("now()")


class OfferStatus(enum.StrEnum):
    PENDING = "PENDING"  # waiting for the listing owner
    ACCEPTED = "ACCEPTED"  # formed a deal; the booking carries the deal's state from here
    DECLINED = "DECLINED"  # the owner said no to this offer
    WITHDRAWN = "WITHDRAWN"  # the offerer took it back
    REJECTED = "REJECTED"  # closed by the system: another offer won or the listing was cancelled


_STATUS_VALUES = ", ".join(f"'{member.value}'" for member in OfferStatus)


class Offer(Base):
    __tablename__ = "offers"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        CheckConstraint("price_minor > 0", name="price_positive"),
        CheckConstraint("currency = 'EUR'", name="currency_supported"),
        # One open offer per company per listing: a company changes its price by withdrawing
        # and offering again. Decided offers are history and stay outside the index.
        # There is deliberately no "one ACCEPTED offer per listing" index (design decision 4).
        Index(
            "uq_offers_one_pending_per_company_per_listing",
            "listing_id",
            "offerer_company_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=_UUID_DEFAULT
    )
    listing_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), index=True
    )
    offerer_company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(16), default=OfferStatus.PENDING.value)

    # Always set: when the request omits it, the listing's asking price is copied as a
    # number, so later listing edits cannot change the offer (design decision 5).
    price_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3), default="EUR")

    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=_NOW, onupdate=_NOW
    )
