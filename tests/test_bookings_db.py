import uuid
from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import Company
from app.bookings.models import Booking, BookingStatus
from app.listings.models import Listing
from app.offers.models import Offer, OfferStatus


async def _company(session: AsyncSession, name: str) -> Company:
    company = Company(name=name, country="PL")
    session.add(company)
    await session.flush()
    return company


async def _listing(session: AsyncSession, company_id: uuid.UUID) -> Listing:
    listing = Listing(
        company_id=company_id,
        kind="CARGO",
        load_type="LTL",
        origin_city="Warsaw",
        origin_country="PL",
        destination_city="Riga",
        destination_country="LV",
        weight_kg=1000,
        price_minor=125000,
        currency="EUR",
        pickup_from=date(2026, 12, 20),
        pickup_to=date(2026, 12, 22),
    )
    session.add(listing)
    await session.flush()
    return listing


async def _parties(session: AsyncSession) -> tuple[Listing, Company]:
    owner = await _company(session, "Owner Freight")
    booker = await _company(session, "Booker Logistics")
    listing = await _listing(session, owner.id)
    return listing, booker


async def _booking(
    session: AsyncSession, listing: Listing, booker: Company, **overrides
) -> Booking:
    """A booking with its own accepted offer, which is flushed first. Without a
    relationship() between the models SQLAlchemy does not order the inserts by the foreign
    key, so the booking could otherwise be inserted before its offer. The booking is
    returned unsaved for the caller to add."""
    offer = Offer(
        listing_id=listing.id,
        offerer_company_id=booker.id,
        status=OfferStatus.ACCEPTED,
        price_minor=120000,
    )
    session.add(offer)
    await session.flush()
    values = {
        "listing_id": listing.id,
        "booker_company_id": booker.id,
        "offer_id": offer.id,
        "price_minor": offer.price_minor,
        "currency": "EUR",
    } | overrides
    return Booking(**values)


async def test_booking_round_trips_with_defaults(db_session: AsyncSession) -> None:
    listing, booker = await _parties(db_session)
    booking = await _booking(db_session, listing, booker)
    db_session.add(booking)
    await db_session.flush()
    await db_session.refresh(booking)

    assert booking.id.version == 4
    assert booking.status == BookingStatus.ACTIVE
    assert booking.price_minor == 120000
    assert booking.currency == "EUR"
    assert booking.created_at is not None
    await db_session.rollback()


async def test_second_active_booking_for_a_listing_is_rejected(db_session: AsyncSession) -> None:
    listing, booker = await _parties(db_session)
    other_booker = await _company(db_session, "Late Logistics")
    db_session.add(await _booking(db_session, listing, booker))
    await db_session.flush()

    db_session.add(await _booking(db_session, listing, other_booker))
    with pytest.raises(IntegrityError, match="uq_bookings_one_active_per_listing"):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.parametrize("past_status", [BookingStatus.CANCELLED, BookingStatus.COMPLETED])
async def test_inactive_bookings_do_not_block_a_new_active_one(
    db_session: AsyncSession, past_status: BookingStatus
) -> None:
    listing, booker = await _parties(db_session)
    db_session.add(await _booking(db_session, listing, booker, status=past_status))
    db_session.add(await _booking(db_session, listing, booker, status=past_status))
    db_session.add(await _booking(db_session, listing, booker))

    await db_session.flush()
    await db_session.rollback()


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"status": "PENDING"}, "ck_bookings_status_valid"),
        ({"price_minor": 0}, "ck_bookings_price_positive"),
        ({"price_minor": -100}, "ck_bookings_price_positive"),
        ({"currency": "USD"}, "ck_bookings_currency_supported"),
    ],
)
async def test_database_rejects_invalid_rows(
    db_session: AsyncSession, overrides: dict, constraint: str
) -> None:
    listing, booker = await _parties(db_session)
    db_session.add(await _booking(db_session, listing, booker, **overrides))

    with pytest.raises(IntegrityError, match=constraint):
        await db_session.flush()
    await db_session.rollback()


async def test_booking_requires_existing_listing_company_and_offer(
    db_session: AsyncSession,
) -> None:
    db_session.add(
        Booking(
            listing_id=uuid.uuid4(),
            booker_company_id=uuid.uuid4(),
            offer_id=uuid.uuid4(),
            price_minor=100,
            currency="EUR",
        )
    )

    with pytest.raises(IntegrityError, match="fk_bookings_"):
        await db_session.flush()
    await db_session.rollback()


async def test_booking_requires_an_offer(db_session: AsyncSession) -> None:
    listing, booker = await _parties(db_session)
    db_session.add(await _booking(db_session, listing, booker, offer_id=None))

    with pytest.raises(IntegrityError, match="offer_id"):
        await db_session.flush()
    await db_session.rollback()


async def test_one_offer_forms_at_most_one_booking(db_session: AsyncSession) -> None:
    listing, booker = await _parties(db_session)
    first = await _booking(db_session, listing, booker, status=BookingStatus.CANCELLED)
    db_session.add(first)
    await db_session.flush()

    db_session.add(await _booking(db_session, listing, booker, offer_id=first.offer_id))
    with pytest.raises(IntegrityError, match="uq_bookings_offer_id"):
        await db_session.flush()
    await db_session.rollback()
