import uuid
from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import Company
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
    offerer = await _company(session, "Carrier Logistics")
    listing = await _listing(session, owner.id)
    return listing, offerer


def _offer(listing: Listing, offerer: Company, **overrides) -> Offer:
    values = {
        "listing_id": listing.id,
        "offerer_company_id": offerer.id,
        "price_minor": 120000,
    } | overrides
    return Offer(**values)


async def test_offer_round_trips_with_defaults(db_session: AsyncSession) -> None:
    listing, offerer = await _parties(db_session)
    offer = _offer(listing, offerer)
    db_session.add(offer)
    await db_session.flush()
    await db_session.refresh(offer)

    assert offer.id.version == 4
    assert offer.status == OfferStatus.PENDING
    assert offer.price_minor == 120000
    assert offer.currency == "EUR"
    assert offer.created_at is not None
    await db_session.rollback()


async def test_second_pending_offer_from_one_company_is_rejected(db_session: AsyncSession) -> None:
    listing, offerer = await _parties(db_session)
    db_session.add(_offer(listing, offerer))
    await db_session.flush()

    db_session.add(_offer(listing, offerer, price_minor=110000))
    with pytest.raises(IntegrityError, match="uq_offers_one_pending_per_company_per_listing"):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.parametrize(
    "past_status", [OfferStatus.WITHDRAWN, OfferStatus.DECLINED, OfferStatus.REJECTED]
)
async def test_a_decided_offer_does_not_block_a_new_pending_one(
    db_session: AsyncSession, past_status: OfferStatus
) -> None:
    listing, offerer = await _parties(db_session)
    db_session.add(_offer(listing, offerer, status=past_status))
    db_session.add(_offer(listing, offerer, status=past_status))
    db_session.add(_offer(listing, offerer))

    await db_session.flush()
    await db_session.rollback()


async def test_different_companies_can_have_pending_offers_on_one_listing(
    db_session: AsyncSession,
) -> None:
    listing, offerer = await _parties(db_session)
    rival = await _company(db_session, "Rival Transport")
    db_session.add_all([_offer(listing, offerer), _offer(listing, rival)])

    await db_session.flush()
    await db_session.rollback()


async def test_a_listing_can_have_more_than_one_accepted_offer_over_time(
    db_session: AsyncSession,
) -> None:
    """ACCEPTED is history; after a cancelled booking the listing may accept another offer."""
    listing, offerer = await _parties(db_session)
    rival = await _company(db_session, "Rival Transport")
    db_session.add_all(
        [
            _offer(listing, offerer, status=OfferStatus.ACCEPTED),
            _offer(listing, rival, status=OfferStatus.ACCEPTED),
        ]
    )

    await db_session.flush()
    await db_session.rollback()


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"status": "ACTIVE"}, "ck_offers_status_valid"),
        ({"price_minor": 0}, "ck_offers_price_positive"),
        ({"price_minor": -100}, "ck_offers_price_positive"),
        ({"price_minor": None}, "price_minor"),  # not-null violation names the column
        ({"currency": "USD"}, "ck_offers_currency_supported"),
    ],
)
async def test_database_rejects_invalid_rows(
    db_session: AsyncSession, overrides: dict, constraint: str
) -> None:
    listing, offerer = await _parties(db_session)
    db_session.add(_offer(listing, offerer, **overrides))

    with pytest.raises(IntegrityError, match=constraint):
        await db_session.flush()
    await db_session.rollback()


async def test_offer_requires_existing_listing_and_company(db_session: AsyncSession) -> None:
    db_session.add(Offer(listing_id=uuid.uuid4(), offerer_company_id=uuid.uuid4(), price_minor=100))

    with pytest.raises(IntegrityError, match="fk_offers_"):
        await db_session.flush()
    await db_session.rollback()
