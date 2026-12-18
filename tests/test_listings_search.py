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


# --- filters (task 4.2) -----------------------------------------------------------------------


async def test_route_filter_matches_city_and_country_case_insensitively(
    client, headers, poster
) -> None:
    warsaw_riga = await post_listing(client, poster)
    await post_listing(client, poster, origin={"city": "Berlin", "country": "DE"})
    await post_listing(client, poster, destination={"city": "Vilnius", "country": "LT"})

    found = await search(client, headers, origin_city="warsaw", destination_country="lv")

    assert found == [warsaw_riga]


@pytest.mark.parametrize(
    ("param", "value"),
    [
        ("origin_country", "PL"),
        ("origin_country", "pl"),
        ("origin_city", "WARSAW"),
        ("destination_country", "LV"),
        ("destination_city", "rIgA"),
    ],
)
async def test_each_route_filter_keeps_a_matching_listing(
    client, headers, poster, param, value
) -> None:
    match = await post_listing(client, poster)
    await post_listing(
        client,
        poster,
        origin={"city": "Berlin", "country": "DE"},
        destination={"city": "Vilnius", "country": "LT"},
    )

    assert await search(client, headers, **{param: value}) == [match]


async def test_kind_and_load_type_filters_combine(client, headers, poster) -> None:
    wanted = await post_listing(client, poster, kind="CAPACITY", load_type="LTL")
    await post_listing(client, poster, kind="CAPACITY", load_type="FTL")
    await post_listing(client, poster, kind="CARGO", load_type="LTL")

    assert await search(client, headers, kind="CAPACITY", load_type="LTL") == [wanted]


async def test_kind_filter_alone(client, headers, poster) -> None:
    cargo = await post_listing(client, poster, kind="CARGO")
    await post_listing(client, poster, kind="CAPACITY")

    assert await search(client, headers, kind="CARGO") == [cargo]


async def test_load_type_filter_alone(client, headers, poster) -> None:
    ftl = await post_listing(client, poster, load_type="FTL")
    await post_listing(client, poster, load_type="LTL")

    assert await search(client, headers, load_type="FTL") == [ftl]


async def test_max_price_is_inclusive(client, headers, poster) -> None:
    cheap = await post_listing(client, poster, price_minor=90000)
    exact = await post_listing(client, poster, price_minor=100000)
    await post_listing(client, poster, price_minor=100001)

    assert set(await search(client, headers, max_price_minor=100000)) == {cheap, exact}


async def test_max_price_excludes_unpriced_listings(client, headers, poster) -> None:
    priced = await post_listing(client, poster, price_minor=90000)
    unpriced = await post_listing(client, poster, price_minor=None)

    assert set(await search(client, headers, max_price_minor=100000)) == {priced}
    assert unpriced in await search(client, headers)  # still found without the filter


async def test_weight_range_is_inclusive_for_cargo_and_capacity(client, headers, poster) -> None:
    low = await post_listing(client, poster, weight_kg=500, kind="CARGO")
    high = await post_listing(client, poster, weight_kg=1500, kind="CAPACITY")
    await post_listing(client, poster, weight_kg=499)
    await post_listing(client, poster, weight_kg=1501)

    found = await search(client, headers, min_weight_kg=500, max_weight_kg=1500)

    assert set(found) == {low, high}


async def test_min_weight_filter_alone(client, headers, poster) -> None:
    heavy = await post_listing(client, poster, weight_kg=2000)
    await post_listing(client, poster, weight_kg=100)

    assert await search(client, headers, min_weight_kg=1000) == [heavy]


async def test_max_weight_filter_alone(client, headers, poster) -> None:
    light = await post_listing(client, poster, weight_kg=100)
    await post_listing(client, poster, weight_kg=2000)

    assert await search(client, headers, max_weight_kg=1000) == [light]


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        (("2026-12-10", "2026-12-12"), False),  # entirely before the listing's 20-22 Dec window
        (("2026-12-10", "2026-12-20"), True),  # touches the first day
        (("2026-12-21", "2026-12-21"), True),  # inside
        (("2026-12-22", "2026-12-30"), True),  # touches the last day
        (("2026-12-18", "2026-12-25"), True),  # contains it
        (("2026-12-23", "2026-12-30"), False),  # entirely after
    ],
)
async def test_date_filter_matches_overlapping_pickup_windows(
    client, headers, poster, window, expected
) -> None:
    listing_id = await post_listing(
        client, poster, pickup_from="2026-12-20", pickup_to="2026-12-22"
    )

    found = await search(client, headers, date_from=window[0], date_to=window[1])

    assert found == ([listing_id] if expected else [])


async def test_date_from_alone_and_date_to_alone(client, headers, poster) -> None:
    early = await post_listing(client, poster, pickup_from="2026-12-16", pickup_to="2026-12-17")
    late = await post_listing(client, poster, pickup_from="2026-12-28", pickup_to="2026-12-30")

    assert await search(client, headers, date_from="2026-12-20") == [late]
    assert await search(client, headers, date_to="2026-12-20") == [early]


async def test_filters_never_bring_back_non_bookable_listings(
    client, db_session, headers, poster
) -> None:
    booked = await post_listing(client, poster, kind="CAPACITY")
    await force(db_session, booked, status="BOOKED")

    assert await search(client, headers, kind="CAPACITY") == []


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"kind": "TRUCK"}, "kind"),
        ({"load_type": "PARTIAL"}, "load_type"),
        ({"origin_country": "POL"}, "origin_country"),
        ({"destination_country": "1"}, "destination_country"),
        ({"origin_city": ""}, "origin_city"),
        ({"max_price_minor": "cheap"}, "max_price_minor"),
        ({"max_price_minor": 0}, "max_price_minor"),
        ({"min_weight_kg": -1}, "min_weight_kg"),
        ({"max_weight_kg": 0}, "max_weight_kg"),
        ({"min_weight_kg": 2000, "max_weight_kg": 1000}, "max_weight_kg"),
        ({"date_from": "12 June"}, "date_from"),
        ({"date_from": "2026-12-12", "date_to": "2026-12-10"}, "date_to"),
        ({"max_price": 100}, "max_price"),  # a misspelt filter is an error, not ignored
    ],
)
async def test_invalid_filter_values_are_validation_errors(client, headers, params, field) -> None:
    response = await client.get(LISTINGS, params=params, headers=headers)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in [d["field"] for d in error["details"]]
