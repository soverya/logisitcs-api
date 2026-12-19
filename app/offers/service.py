import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.listings.models import Listing, ListingStatus
from app.offers.models import Offer, OfferStatus
from app.offers.schemas import OfferCreate


def _invalid(field: str, location: str, message: str) -> ValidationFailed:
    return ValidationFailed(
        "Request validation failed.",
        details=[{"field": field, "location": location, "message": message}],
    )


async def make_offer(
    session: AsyncSession,
    *,
    listing_id: uuid.UUID,
    company_id: uuid.UUID,
    data: OfferCreate,
    today: date,
) -> Offer:
    # FOR SHARE, held until the commit below (design decision 4): an accept or a cancel
    # locks the listing FOR UPDATE, so it waits for this offer to commit and then rejects it
    # with the other PENDING offers. Without the lock the uncommitted offer is invisible to
    # them and stays PENDING on a BOOKED or CANCELLED listing. Offers do not block each other.
    listing = (
        await session.execute(
            select(Listing)
            .where(Listing.id == listing_id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if listing is None:
        raise NotFound("Listing not found.")
    if listing.company_id == company_id:
        raise _invalid("listing_id", "path", "A company cannot make an offer on its own listing")
    if listing.status != ListingStatus.OPEN.value:
        raise Conflict("Offers can only be made on an OPEN listing.", code="listing_not_open")
    if listing.pickup_to < today:
        raise Conflict("The listing's pickup window has passed.", code="listing_expired")

    price_minor = data.price_minor if data.price_minor is not None else listing.price_minor
    if price_minor is None:
        raise _invalid("price_minor", "body", "price_minor is required: the listing has no price")

    offer = Offer(
        listing_id=listing.id,
        offerer_company_id=company_id,
        status=OfferStatus.PENDING.value,
        price_minor=price_minor,
        currency=data.currency,
    )
    session.add(offer)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        # The partial unique index decides, so two simultaneous offers cannot both stay pending.
        if "uq_offers_one_pending_per_company_per_listing" in str(exc.orig):
            raise Conflict(
                "Your company already has a PENDING offer on this listing.",
                code="pending_offer_exists",
            ) from exc
        raise
    await session.refresh(offer)
    return offer
