import uuid
from datetime import date

from sqlalchemy import Select, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings.models import Booking, BookingStatus
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.listings import service as listings_service
from app.listings.models import Listing, ListingStatus
from app.listings.service import claim_for_booking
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


async def _get_visible_offer(
    session: AsyncSession, *, offer_id: uuid.UUID, company_id: uuid.UUID, lock: bool = False
) -> tuple[Offer, uuid.UUID]:
    """An offer the company may see, with the listing owner's id; `lock` takes the offer row
    FOR UPDATE until the caller commits.

    Offers are sealed (design decision 13): only the offerer and the listing owner see one,
    so anyone else gets not found.
    """
    query = (
        select(Offer, Listing.company_id)
        .join(Listing, Listing.id == Offer.listing_id)
        .where(Offer.id == offer_id)
    )
    if lock:
        query = query.with_for_update(of=Offer).execution_options(populate_existing=True)
    row = (await session.execute(query)).one_or_none()
    if row is None or company_id not in (row.Offer.offerer_company_id, row.company_id):
        raise NotFound("Offer not found.")
    return row.Offer, row.company_id


async def _close_pending_offer(session: AsyncSession, offer: Offer, status: OfferStatus) -> Offer:
    if offer.status != OfferStatus.PENDING.value:
        raise Conflict(
            f"Only a PENDING offer can be changed; this one is {offer.status}.",
            code="offer_not_pending",
        )
    offer.status = status.value
    await session.commit()
    await session.refresh(offer)
    return offer


async def withdraw_offer(
    session: AsyncSession, *, offer_id: uuid.UUID, company_id: uuid.UUID
) -> Offer:
    offer, _ = await _get_visible_offer(
        session, offer_id=offer_id, company_id=company_id, lock=True
    )
    if offer.offerer_company_id != company_id:
        raise Forbidden("Only the company that made the offer can withdraw it.")
    return await _close_pending_offer(session, offer, OfferStatus.WITHDRAWN)


async def decline_offer(
    session: AsyncSession, *, offer_id: uuid.UUID, company_id: uuid.UUID
) -> Offer:
    offer, owner_id = await _get_visible_offer(
        session, offer_id=offer_id, company_id=company_id, lock=True
    )
    if owner_id != company_id:
        raise Forbidden("Only the listing owner can decline an offer.")
    return await _close_pending_offer(session, offer, OfferStatus.DECLINED)


async def get_offer(session: AsyncSession, *, offer_id: uuid.UUID, company_id: uuid.UUID) -> Offer:
    offer, _ = await _get_visible_offer(session, offer_id=offer_id, company_id=company_id)
    return offer


def _newest_first(query: Select[tuple[Offer]], status: OfferStatus | None) -> Select[tuple[Offer]]:
    if status is not None:
        query = query.where(Offer.status == status.value)
    return query.order_by(Offer.created_at.desc(), Offer.id.desc())


async def list_listing_offers(
    session: AsyncSession,
    *,
    listing_id: uuid.UUID,
    company_id: uuid.UUID,
    status: OfferStatus | None,
) -> list[Offer]:
    """Every offer on a listing, for its owner only. Other companies get not found, so they
    cannot learn how many offers a listing has (design decision 13)."""
    owned = await session.scalar(
        select(Listing.id).where(Listing.id == listing_id, Listing.company_id == company_id)
    )
    if owned is None:
        raise NotFound("Listing not found.")
    query = _newest_first(select(Offer).where(Offer.listing_id == listing_id), status)
    return list((await session.scalars(query)).all())


async def list_company_offers(
    session: AsyncSession, *, company_id: uuid.UUID, status: OfferStatus | None
) -> list[Offer]:
    """The offers a company has made, on any listing."""
    query = _newest_first(select(Offer).where(Offer.offerer_company_id == company_id), status)
    return list((await session.scalars(query)).all())


async def _reject_pending_offers(session: AsyncSession, *, listing_id: uuid.UUID) -> None:
    """Reject every PENDING offer on a listing that is closing. The caller must already hold
    the listing's row lock, so an offer still being made (FOR SHARE) has committed first and
    is rejected here too. It does not commit."""
    await session.execute(
        update(Offer)
        .where(Offer.listing_id == listing_id, Offer.status == OfferStatus.PENDING.value)
        .values(status=OfferStatus.REJECTED.value)
    )


async def cancel_listing(
    session: AsyncSession, *, listing_id: uuid.UUID, company_id: uuid.UUID
) -> Listing:
    """Cancel an OPEN listing and reject its PENDING offers in one transaction. It lives here,
    not in listings, because listings must not depend on offers (design decision 2)."""
    # Lock order: listing first, then offers, as in accept_offer.
    listing = await listings_service.cancel_listing(
        session, listing_id=listing_id, company_id=company_id
    )
    await _reject_pending_offers(session, listing_id=listing_id)
    await session.commit()
    await session.refresh(listing)
    return listing


async def accept_offer(
    session: AsyncSession, *, offer_id: uuid.UUID, company_id: uuid.UUID, today: date
) -> Booking:
    """Book the listing for this offer in one transaction (design decision 4): claim the
    listing, accept the offer, reject the listing's other PENDING offers, insert the booking.
    Any conflict raises before the commit, so the session rolls back and nothing changes."""
    offer, owner_id = await _get_visible_offer(session, offer_id=offer_id, company_id=company_id)
    if owner_id != company_id:
        raise Forbidden("Only the listing owner can accept an offer.")

    # Lock order: listing first, then offers. Anything else that changes a listing's offers
    # (cancel_listing) must take the listing lock first too, or the two can deadlock.
    await claim_for_booking(session, listing_id=offer.listing_id, today=today)
    accepted = await session.scalar(
        update(Offer)
        .where(Offer.id == offer.id, Offer.status == OfferStatus.PENDING.value)
        .values(status=OfferStatus.ACCEPTED.value)
        .returning(Offer.id)
    )
    if accepted is None:
        raise Conflict("Only a PENDING offer can be accepted.", code="offer_not_pending")
    await _reject_pending_offers(session, listing_id=offer.listing_id)
    booking = Booking(
        listing_id=offer.listing_id,
        booker_company_id=offer.offerer_company_id,
        offer_id=offer.id,
        status=BookingStatus.ACTIVE.value,
        price_minor=offer.price_minor,
        currency=offer.currency,
    )
    session.add(booking)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        # Second line of defence; the claim above should already have stopped a second winner.
        if "uq_bookings_one_active_per_listing" in str(exc.orig):
            raise Conflict("The listing is already booked.", code="listing_not_open") from exc
        raise
    await session.refresh(booking)
    return booking
