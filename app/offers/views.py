"""Response bodies for offers, with the offering company and, once accepted, the booking id
embedded (design decision 14)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings.models import Booking
from app.companies.service import company_summaries
from app.offers.models import Offer, OfferStatus
from app.offers.schemas import OfferList, OfferOut


async def offer_views(session: AsyncSession, offers: list[Offer]) -> list[OfferOut]:
    """At most two queries per page however many offers it has: companies, then bookings."""
    companies = await company_summaries(session, (offer.offerer_company_id for offer in offers))
    # An ACCEPTED offer formed exactly one booking (unique offer_id); it keeps pointing at it
    # after the booking is cancelled or completed.
    accepted = [offer.id for offer in offers if offer.status == OfferStatus.ACCEPTED.value]
    bookings: dict[uuid.UUID, uuid.UUID] = {}
    if accepted:
        rows = await session.execute(
            select(Booking.offer_id, Booking.id).where(Booking.offer_id.in_(accepted))
        )
        bookings = {row.offer_id: row.id for row in rows}
    return [
        OfferOut.from_model(offer, companies[offer.offerer_company_id], bookings.get(offer.id))
        for offer in offers
    ]


async def offer_view(session: AsyncSession, offer: Offer) -> OfferOut:
    return (await offer_views(session, [offer]))[0]


async def offer_list(session: AsyncSession, offers: list[Offer]) -> OfferList:
    return OfferList(items=await offer_views(session, offers))
