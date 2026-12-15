import uuid
from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_today
from app.listings.models import Listing

LISTINGS = "/api/v1/listings"
TODAY = date(2026, 12, 15)


@pytest.fixture(autouse=True)
def fixed_today(app) -> None:
    app.dependency_overrides[utc_today] = lambda: TODAY


def payload(**overrides) -> dict:
    return {
        "kind": "CARGO",
        "load_type": "LTL",
        "origin": {"city": "Warsaw", "country": "PL"},
        "destination": {"city": "Riga", "country": "LV"},
        "weight_kg": 1200,
        "price_minor": 125000,
        "pickup_from": "2026-12-20",
        "pickup_to": "2026-12-22",
    } | overrides


@pytest.fixture
async def headers(make_account) -> dict[str, str]:
    return await make_account("Searcher Ltd", "searcher@searcher.example")


@pytest.fixture
async def poster(make_account) -> dict[str, str]:
    return await make_account("Poster Ltd", "poster@poster.example")


async def post_listing(client: AsyncClient, headers: dict[str, str], **overrides) -> str:
    response = await client.post(LISTINGS, json=payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def search(client: AsyncClient, headers: dict[str, str], **params) -> list[str]:
    response = await client.get(LISTINGS, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


async def force(db_session: AsyncSession, listing_id: str, **values) -> None:
    """Set columns directly: booking and time travel are not available through the API."""
    await db_session.execute(
        update(Listing).where(Listing.id == uuid.UUID(listing_id)).values(**values)
    )
    await db_session.commit()


async def test_search_returns_open_listings_of_all_companies(client, headers, poster) -> None:
    mine = await post_listing(client, headers)
    theirs = await post_listing(client, poster)

    assert set(await search(client, headers)) == {mine, theirs}


async def test_search_item_has_the_listing_shape(client, headers, poster) -> None:
    listing_id = await post_listing(client, poster)

    response = await client.get(LISTINGS, headers=headers)

    (item,) = response.json()["items"]
    assert item == (await client.get(f"{LISTINGS}/{listing_id}", headers=headers)).json()


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_search_excludes_non_open_listings(
    client, db_session, headers, poster, status
) -> None:
    open_id = await post_listing(client, poster)
    other_id = await post_listing(client, poster)
    await force(db_session, other_id, status=status)

    assert await search(client, headers) == [open_id]


async def test_search_excludes_a_listing_whose_last_pickup_was_yesterday(
    client, db_session, headers, poster
) -> None:
    current = await post_listing(client, poster)
    expired = await post_listing(client, poster)
    await force(
        db_session,
        expired,
        pickup_from=TODAY - timedelta(days=3),
        pickup_to=TODAY - timedelta(days=1),
    )

    assert await search(client, headers) == [current]


async def test_search_includes_a_listing_whose_last_pickup_is_today(
    client, db_session, headers, poster
) -> None:
    last_day = await post_listing(client, poster)
    await force(db_session, last_day, pickup_from=TODAY - timedelta(days=2), pickup_to=TODAY)

    assert await search(client, headers) == [last_day]


async def test_expiry_follows_the_injected_clock(client, app, headers, poster) -> None:
    listing_id = await post_listing(client, poster, pickup_to="2026-12-22")

    app.dependency_overrides[utc_today] = lambda: date(2026, 12, 22)
    assert await search(client, headers) == [listing_id]

    app.dependency_overrides[utc_today] = lambda: date(2026, 12, 23)
    assert await search(client, headers) == []


async def test_search_requires_authentication(client) -> None:
    response = await client.get(LISTINGS)
    assert response.status_code == 401
