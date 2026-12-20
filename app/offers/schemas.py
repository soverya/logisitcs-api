import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.summaries import CompanySummary
from app.listings.schemas import MAX_PRICE_MINOR
from app.offers.models import Offer, OfferStatus


class OfferCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_minor: int | None = Field(
        default=None,
        gt=0,
        le=MAX_PRICE_MINOR,
        description="Offered price in euro cents. Omit to offer the listing's asking price.",
    )
    currency: Literal["EUR"] = "EUR"


class OfferOut(BaseModel):
    id: uuid.UUID
    listing_id: uuid.UUID
    offerer_company_id: uuid.UUID
    offerer_company: CompanySummary = Field(description="The company that made the offer.")
    status: OfferStatus
    booking_id: uuid.UUID | None = Field(
        description="The booking this offer formed. Set only when the offer is ACCEPTED."
    )
    price_minor: int
    currency: str
    created_at: datetime

    @classmethod
    def from_model(
        cls, offer: Offer, offerer_company: CompanySummary, booking_id: uuid.UUID | None
    ) -> "OfferOut":
        return cls(
            id=offer.id,
            listing_id=offer.listing_id,
            offerer_company_id=offer.offerer_company_id,
            offerer_company=offerer_company,
            status=OfferStatus(offer.status),
            booking_id=booking_id,
            price_minor=offer.price_minor,
            currency=offer.currency,
            created_at=offer.created_at,
        )


class OfferList(BaseModel):
    items: list[OfferOut]
