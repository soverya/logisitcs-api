import uuid

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings.models import Booking, BookingStatus
from app.core.errors import Conflict, Forbidden, NotFound
from app.listings.models import Listing, ListingStatus
from app.listings.service import move_listing


async def _get_party_booking(
    session: AsyncSession, *, booking_id: uuid.UUID, company_id: uuid.UUID
) -> tuple[Booking, uuid.UUID]:
    """The booking and its listing's owner, if `company_id` is the booker or the owner.
    Anyone else gets 404, so the booking's existence is not leaked (design decision 9)."""
    row = (
        await session.execute(
            select(Booking, Listing.company_id)
            .join(Listing, Listing.id == Booking.listing_id)
            .where(Booking.id == booking_id)
        )
    ).one_or_none()
    if row is None or company_id not in (row[0].booker_company_id, row[1]):
        raise NotFound("Booking not found.")
    return row[0], row[1]


async def _end_booking(
    session: AsyncSession,
    booking: Booking,
    *,
    booking_status: BookingStatus,
    listing_status: ListingStatus,
) -> Booking:
    """Close an ACTIVE booking and move its listing, in one transaction.

    The conditional UPDATE locks the booking row, so a concurrent cancel and complete queue
    and the second finds the booking no longer ACTIVE. The listing is then locked and moved
    through transition_status. This order is the one model-checked in verify-booking-race.
    """
    ended = await session.scalar(
        update(Booking)
        .where(Booking.id == booking.id, Booking.status == BookingStatus.ACTIVE.value)
        .values(status=booking_status.value)
        .returning(Booking.id)
    )
    if ended is None:
        raise Conflict("Only an ACTIVE booking can be changed.", code="booking_not_active")
    await move_listing(session, listing_id=booking.listing_id, target=listing_status)
    await session.commit()
    await session.refresh(booking)
    return booking


async def cancel_booking(
    session: AsyncSession, *, booking_id: uuid.UUID, company_id: uuid.UUID
) -> Booking:
    """Either party cancels; the listing returns to OPEN. Offers rejected when the booking
    was made stay REJECTED (specs/offers)."""
    booking, _ = await _get_party_booking(session, booking_id=booking_id, company_id=company_id)
    return await _end_booking(
        session,
        booking,
        booking_status=BookingStatus.CANCELLED,
        listing_status=ListingStatus.OPEN,
    )


async def complete_booking(
    session: AsyncSession, *, booking_id: uuid.UUID, company_id: uuid.UUID
) -> Booking:
    """Only the listing owner marks a booking completed (design.md, open question 1)."""
    booking, owner_id = await _get_party_booking(
        session, booking_id=booking_id, company_id=company_id
    )
    if owner_id != company_id:
        raise Forbidden("Only the listing owner can complete a booking.")
    return await _end_booking(
        session,
        booking,
        booking_status=BookingStatus.COMPLETED,
        listing_status=ListingStatus.COMPLETED,
    )


async def list_company_bookings(
    session: AsyncSession, *, company_id: uuid.UUID, status: BookingStatus | None
) -> list[Booking]:
    """Bookings where the company is the booker or owns the listing, newest first."""
    query = (
        select(Booking)
        .join(Listing, Listing.id == Booking.listing_id)
        .where(or_(Booking.booker_company_id == company_id, Listing.company_id == company_id))
    )
    if status is not None:
        query = query.where(Booking.status == status.value)
    query = query.order_by(Booking.created_at.desc(), Booking.id.desc())
    return list((await session.scalars(query)).all())
