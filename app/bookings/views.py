"""Response bodies for bookings, with both companies embedded (design decision 14)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings.models import Booking
from app.bookings.schemas import BookingOut
from app.companies.service import company_summaries
from app.listings.models import Listing


async def booking_views(session: AsyncSession, bookings: list[Booking]) -> list[BookingOut]:
    """Two queries per page however many bookings it has: listing owners, then companies."""
    listing_ids = {booking.listing_id for booking in bookings}
    owners: dict[uuid.UUID, uuid.UUID] = {}
    if listing_ids:
        rows = await session.execute(
            select(Listing.id, Listing.company_id).where(Listing.id.in_(listing_ids))
        )
        owners = {row.id: row.company_id for row in rows}
    companies = await company_summaries(
        session,
        [*owners.values(), *(booking.booker_company_id for booking in bookings)],
    )
    return [
        BookingOut.from_model(
            booking,
            owner_company=companies[owners[booking.listing_id]],
            booker_company=companies[booking.booker_company_id],
        )
        for booking in bookings
    ]


async def booking_view(session: AsyncSession, booking: Booking) -> BookingOut:
    return (await booking_views(session, [booking]))[0]
