import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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
    status: OfferStatus
    price_minor: int
    currency: str
    created_at: datetime

    @classmethod
    def from_model(cls, offer: Offer) -> "OfferOut":
        return cls(
            id=offer.id,
            listing_id=offer.listing_id,
            offerer_company_id=offer.offerer_company_id,
            status=OfferStatus(offer.status),
            price_minor=offer.price_minor,
            currency=offer.currency,
            created_at=offer.created_at,
        )


class OfferList(BaseModel):
    items: list[OfferOut]

    @classmethod
    def from_models(cls, offers: list[Offer]) -> "OfferList":
        return cls(items=[OfferOut.from_model(offer) for offer in offers])
