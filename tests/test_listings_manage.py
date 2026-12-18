import uuid
from datetime import date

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
async def owner(make_account) -> dict[str, str]:
    return await make_account("Owner Ltd", "owner@owner.example")


@pytest.fixture
async def other(make_account) -> dict[str, str]:
    return await make_account("Other Ltd", "other@other.example")


async def post_listing(client: AsyncClient, headers: dict[str, str], **overrides) -> dict:
    response = await client.post(LISTINGS, json=payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def force_status(db_session: AsyncSession, listing_id: str, status: str) -> None:
    """Stand in for booking, which does not exist yet."""
    await db_session.execute(
        update(Listing).where(Listing.id == uuid.UUID(listing_id)).values(status=status)
    )
    await db_session.commit()


def fields(response) -> list[str]:
    return [d["field"] for d in response.json()["error"]["details"]]


# --- read ---------------------------------------------------------------------------------


async def test_open_listing_is_visible_to_another_company(client, owner, other) -> None:
    listing = await post_listing(client, owner)

    response = await client.get(f"{LISTINGS}/{listing['id']}", headers=other)

    assert response.status_code == 200
    assert response.json() == listing


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_non_open_listing_is_not_found_for_other_companies(
    client, db_session, owner, other, status
) -> None:
    listing = await post_listing(client, owner)
    await force_status(db_session, listing["id"], status)

    response = await client.get(f"{LISTINGS}/{listing['id']}", headers=other)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_owner_can_still_read_a_non_open_listing(client, db_session, owner) -> None:
    listing = await post_listing(client, owner)
    await force_status(db_session, listing["id"], "BOOKED")

    response = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)

    assert response.status_code == 200
    assert response.json()["status"] == "BOOKED"


async def test_unknown_listing_is_not_found(client, owner) -> None:
    response = await client.get(f"{LISTINGS}/{uuid.uuid4()}", headers=owner)
    assert response.status_code == 404


async def test_malformed_listing_id_is_a_validation_error(client, owner) -> None:
    response = await client.get(f"{LISTINGS}/not-a-uuid", headers=owner)
    assert response.status_code == 422


@pytest.mark.parametrize(("method", "suffix"), [("GET", ""), ("PATCH", ""), ("POST", "/cancel")])
async def test_listing_endpoints_require_authentication(client, method, suffix) -> None:
    response = await client.request(method, f"{LISTINGS}/{uuid.uuid4()}{suffix}")
    assert response.status_code == 401


# --- edit ---------------------------------------------------------------------------------


async def test_owner_edits_the_price_of_an_open_listing(client, owner) -> None:
    listing = await post_listing(client, owner)

    response = await client.patch(
        f"{LISTINGS}/{listing['id']}", json={"price_minor": 99000}, headers=owner
    )

    assert response.status_code == 200
    assert response.json()["price_minor"] == 99000
    assert response.json()["weight_kg"] == 1200  # untouched fields are kept
    reread = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)
    assert reread.json()["price_minor"] == 99000


async def test_owner_clears_the_asking_price(client, owner) -> None:
    listing = await post_listing(client, owner)

    response = await client.patch(
        f"{LISTINGS}/{listing['id']}", json={"price_minor": None}, headers=owner
    )

    assert response.status_code == 200, response.text
    assert (response.json()["price_minor"], response.json()["currency"]) == (None, "EUR")
    reread = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)
    assert reread.json()["price_minor"] is None


async def test_edit_without_price_keeps_the_asking_price(client, owner) -> None:
    listing = await post_listing(client, owner)

    response = await client.patch(f"{LISTINGS}/{listing['id']}", json={"pallets": 4}, headers=owner)

    assert response.status_code == 200, response.text
    assert response.json()["price_minor"] == 125000


async def test_owner_sets_a_price_on_an_unpriced_listing(client, owner) -> None:
    listing = await post_listing(client, owner, price_minor=None)

    response = await client.patch(
        f"{LISTINGS}/{listing['id']}", json={"price_minor": 80000}, headers=owner
    )

    assert response.status_code == 200, response.text
    assert response.json()["price_minor"] == 80000


async def test_edit_can_replace_the_route_and_clear_an_optional_field(client, owner) -> None:
    listing = await post_listing(client, owner, pallets=10)

    response = await client.patch(
        f"{LISTINGS}/{listing['id']}",
        json={"destination": {"city": "Tallinn", "country": "ee"}, "pallets": None},
        headers=owner,
    )

    assert response.status_code == 200
    assert response.json()["destination"] == {"city": "Tallinn", "country": "EE"}
    assert response.json()["pallets"] is None


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_owner_cannot_edit_a_non_open_listing(client, db_session, owner, status) -> None:
    listing = await post_listing(client, owner)
    await force_status(db_session, listing["id"], status)

    response = await client.patch(
        f"{LISTINGS}/{listing['id']}", json={"price_minor": 1}, headers=owner
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "listing_not_open"


async def test_another_company_cannot_edit_and_gets_not_found(client, owner, other) -> None:
    listing = await post_listing(client, owner)

    response = await client.patch(
        f"{LISTINGS}/{listing['id']}", json={"price_minor": 1}, headers=other
    )

    assert response.status_code == 404
    reread = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)
    assert reread.json()["price_minor"] == 125000


@pytest.mark.parametrize("body", [{"status": "CANCELLED"}, {"status": "BOOKED", "price_minor": 5}])
async def test_a_request_cannot_set_status(client, owner, body) -> None:
    listing = await post_listing(client, owner)

    response = await client.patch(f"{LISTINGS}/{listing['id']}", json=body, headers=owner)

    assert response.status_code == 422
    assert "status" in fields(response)
    reread = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)
    assert reread.json()["status"] == "OPEN"
    assert reread.json()["price_minor"] == 125000


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"weight_kg": 0}, "weight_kg"),
        ({"price_minor": -1}, "price_minor"),
        ({"currency": "USD"}, "currency"),
        ({"weight_kg": None}, "weight_kg"),
        ({"destination": {"city": "warsaw", "country": "PL"}}, "destination"),
        ({"pickup_to": "2026-12-19"}, "pickup_to"),  # before the stored pickup_from
        ({"pickup_from": "2026-12-23"}, "pickup_to"),  # after the stored pickup_to
        ({"pickup_from": "2026-12-01", "pickup_to": "2026-12-14"}, "pickup_to"),  # before today
    ],
)
async def test_edit_applies_the_create_rules_to_the_resulting_listing(
    client, owner, body, field
) -> None:
    listing = await post_listing(client, owner)

    response = await client.patch(f"{LISTINGS}/{listing['id']}", json=body, headers=owner)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert field in fields(response)
    reread = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)
    assert reread.json() == listing


async def test_editing_the_price_of_an_expired_open_listing_is_allowed(client, owner, app) -> None:
    listing = await post_listing(client, owner)
    app.dependency_overrides[utc_today] = lambda: date(2027, 1, 10)  # window is now in the past

    response = await client.patch(
        f"{LISTINGS}/{listing['id']}", json={"price_minor": 5}, headers=owner
    )

    assert response.status_code == 200


# --- cancel -------------------------------------------------------------------------------


async def test_owner_cancels_an_open_listing(client, owner) -> None:
    listing = await post_listing(client, owner)

    response = await client.post(f"{LISTINGS}/{listing['id']}/cancel", headers=owner)

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    reread = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)
    assert reread.json()["status"] == "CANCELLED"


async def test_another_company_cannot_cancel_and_gets_not_found(client, owner, other) -> None:
    listing = await post_listing(client, owner)

    response = await client.post(f"{LISTINGS}/{listing['id']}/cancel", headers=other)

    assert response.status_code == 404
    reread = await client.get(f"{LISTINGS}/{listing['id']}", headers=owner)
    assert reread.json()["status"] == "OPEN"


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_cancelling_a_non_open_listing_is_a_conflict(
    client, db_session, owner, status
) -> None:
    listing = await post_listing(client, owner)
    await force_status(db_session, listing["id"], status)

    response = await client.post(f"{LISTINGS}/{listing['id']}/cancel", headers=owner)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "illegal_status_transition"
