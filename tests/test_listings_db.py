import uuid
from datetime import date

import pytest
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import Company
from app.listings.models import Listing, ListingStatus


async def _company(session: AsyncSession) -> Company:
    company = Company(name="Acme Freight", country="PL")
    session.add(company)
    await session.flush()
    return company


def _listing(company_id: uuid.UUID, **overrides) -> Listing:
    values = {
        "company_id": company_id,
        "kind": "CARGO",
        "load_type": "LTL",
        "origin_city": "Warsaw",
        "origin_country": "PL",
        "destination_city": "Riga",
        "destination_country": "LV",
        "weight_kg": 1000,
        "price_minor": 125000,
        "currency": "EUR",
        "pickup_from": date(2026, 12, 20),
        "pickup_to": date(2026, 12, 22),
    } | overrides
    return Listing(**values)


async def test_listing_round_trips_with_defaults(db_session: AsyncSession) -> None:
    company = await _company(db_session)
    listing = _listing(company.id, volume_m3="12.50", pallets=6, loading_meters="3.2")
    db_session.add(listing)
    await db_session.flush()
    await db_session.refresh(listing)

    assert listing.id.version == 4
    assert listing.status == ListingStatus.OPEN
    assert listing.price_minor == 125000
    assert listing.currency == "EUR"
    assert listing.created_at is not None
    await db_session.rollback()


async def test_listing_without_asking_price_is_stored_as_null(db_session: AsyncSession) -> None:
    company = await _company(db_session)
    listing = _listing(company.id, price_minor=None)
    db_session.add(listing)
    await db_session.flush()
    await db_session.refresh(listing)

    assert listing.price_minor is None
    assert listing.currency == "EUR"
    await db_session.rollback()


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"weight_kg": 0}, "ck_listings_weight_positive"),
        ({"weight_kg": -5}, "ck_listings_weight_positive"),
        ({"price_minor": 0}, "ck_listings_price_positive"),
        ({"price_minor": -100}, "ck_listings_price_positive"),
        ({"currency": "USD"}, "ck_listings_currency_supported"),
        (
            {"pickup_from": date(2026, 12, 22), "pickup_to": date(2026, 12, 21)},
            "ck_listings_pickup_window_ordered",
        ),
        ({"volume_m3": 0}, "ck_listings_volume_positive"),
        ({"pallets": 0}, "ck_listings_pallets_positive"),
        ({"loading_meters": -1}, "ck_listings_loading_meters_positive"),
        ({"kind": "OTHER"}, "ck_listings_kind_valid"),
        ({"load_type": "FCL"}, "ck_listings_load_type_valid"),
        ({"status": "LOST"}, "ck_listings_status_valid"),
        ({"origin_country": "pl"}, "ck_listings_origin_country_iso_alpha2"),
        (
            {"destination_city": "WARSAW", "destination_country": "PL", "origin_city": "warsaw"},
            "ck_listings_route_endpoints_differ",
        ),
    ],
)
async def test_database_rejects_invalid_rows(
    db_session: AsyncSession, overrides: dict, constraint: str
) -> None:
    company = await _company(db_session)
    db_session.add(_listing(company.id, **overrides))

    with pytest.raises(IntegrityError, match=constraint):
        await db_session.flush()
    await db_session.rollback()


async def test_same_city_name_in_another_country_is_a_valid_route(
    db_session: AsyncSession,
) -> None:
    company = await _company(db_session)
    db_session.add(
        _listing(
            company.id,
            origin_city="Valencia",
            origin_country="ES",
            destination_city="Valencia",
            destination_country="VE",
        )
    )

    await db_session.flush()
    await db_session.rollback()


async def test_one_day_pickup_window_is_allowed(db_session: AsyncSession) -> None:
    company = await _company(db_session)
    db_session.add(
        _listing(company.id, pickup_from=date(2026, 12, 20), pickup_to=date(2026, 12, 20))
    )

    await db_session.flush()
    await db_session.rollback()


async def test_listing_requires_an_existing_company(db_session: AsyncSession) -> None:
    db_session.add(_listing(uuid.uuid4()))

    with pytest.raises(IntegrityError, match="fk_listings_company_id_companies"):
        await db_session.flush()
    await db_session.rollback()


async def test_overlong_country_code_is_rejected(db_session: AsyncSession) -> None:
    company = await _company(db_session)
    db_session.add(_listing(company.id, origin_country="POL"))

    with pytest.raises(DataError):
        await db_session.flush()
    await db_session.rollback()
