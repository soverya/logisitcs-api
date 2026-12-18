import uuid
from datetime import date

import pytest

from app.core.clock import utc_today
from tests.helpers import (
    LISTINGS,
    error_fields,
    force_listing,
    listing_payload,
    post_listing,
)

pytestmark = pytest.mark.usefixtures("fixed_today")


@pytest.fixture
async def owner(make_account) -> dict[str, str]:
    return await make_account("Owner Ltd", "owner@owner.example")


@pytest.fixture
async def other(make_account) -> dict[str, str]:
    return await make_account("Other Ltd", "other@other.example")


# --- read ---------------------------------------------------------------------------------


async def test_open_listing_is_visible_to_another_company(client, owner, other) -> None:
    created = (await client.post(LISTINGS, json=listing_payload(), headers=owner)).json()

    response = await client.get(f"{LISTINGS}/{created['id']}", headers=other)

    assert response.status_code == 200
    assert response.json() == created


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_non_open_listing_is_not_found_for_other_companies(
    client, db_session, owner, other, status
) -> None:
    listing_id = await post_listing(client, owner)
    await force_listing(db_session, listing_id, status=status)

    response = await client.get(f"{LISTINGS}/{listing_id}", headers=other)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_owner_can_still_read_a_non_open_listing(client, db_session, owner) -> None:
    listing_id = await post_listing(client, owner)
    await force_listing(db_session, listing_id, status="BOOKED")

    response = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)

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
    listing_id = await post_listing(client, owner)

    response = await client.patch(
        f"{LISTINGS}/{listing_id}", json={"price_minor": 99000}, headers=owner
    )

    assert response.status_code == 200
    assert response.json()["price_minor"] == 99000
    assert response.json()["weight_kg"] == 1200  # untouched fields are kept
    reread = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
    assert reread.json()["price_minor"] == 99000


async def test_owner_clears_the_asking_price(client, owner) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.patch(
        f"{LISTINGS}/{listing_id}", json={"price_minor": None}, headers=owner
    )

    assert response.status_code == 200, response.text
    assert (response.json()["price_minor"], response.json()["currency"]) == (None, "EUR")
    reread = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
    assert reread.json()["price_minor"] is None


async def test_edit_without_price_keeps_the_asking_price(client, owner) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.patch(f"{LISTINGS}/{listing_id}", json={"pallets": 4}, headers=owner)

    assert response.status_code == 200, response.text
    assert response.json()["price_minor"] == 125000


async def test_owner_sets_a_price_on_an_unpriced_listing(client, owner) -> None:
    listing_id = await post_listing(client, owner, price_minor=None)

    response = await client.patch(
        f"{LISTINGS}/{listing_id}", json={"price_minor": 80000}, headers=owner
    )

    assert response.status_code == 200, response.text
    assert response.json()["price_minor"] == 80000


async def test_edit_can_replace_the_route_and_clear_an_optional_field(client, owner) -> None:
    listing_id = await post_listing(client, owner, pallets=10)

    response = await client.patch(
        f"{LISTINGS}/{listing_id}",
        json={"destination": {"city": "Tallinn", "country": "ee"}, "pallets": None},
        headers=owner,
    )

    assert response.status_code == 200
    assert response.json()["destination"] == {"city": "Tallinn", "country": "EE"}
    assert response.json()["pallets"] is None


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_owner_cannot_edit_a_non_open_listing(client, db_session, owner, status) -> None:
    listing_id = await post_listing(client, owner)
    await force_listing(db_session, listing_id, status=status)

    response = await client.patch(
        f"{LISTINGS}/{listing_id}", json={"price_minor": 1}, headers=owner
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "listing_not_open"


async def test_another_company_cannot_edit_and_gets_not_found(client, owner, other) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.patch(
        f"{LISTINGS}/{listing_id}", json={"price_minor": 1}, headers=other
    )

    assert response.status_code == 404
    reread = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
    assert reread.json()["price_minor"] == 125000


@pytest.mark.parametrize("body", [{"status": "CANCELLED"}, {"status": "BOOKED", "price_minor": 5}])
async def test_a_request_cannot_set_status(client, owner, body) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.patch(f"{LISTINGS}/{listing_id}", json=body, headers=owner)

    assert response.status_code == 422
    assert "status" in error_fields(response)
    reread = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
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
    created = (await client.post(LISTINGS, json=listing_payload(), headers=owner)).json()

    response = await client.patch(f"{LISTINGS}/{created['id']}", json=body, headers=owner)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert field in error_fields(response)
    reread = await client.get(f"{LISTINGS}/{created['id']}", headers=owner)
    assert reread.json() == created


async def test_editing_the_price_of_an_expired_open_listing_is_allowed(client, owner, app) -> None:
    listing_id = await post_listing(client, owner)
    app.dependency_overrides[utc_today] = lambda: date(2027, 1, 10)  # window is now in the past

    response = await client.patch(
        f"{LISTINGS}/{listing_id}", json={"price_minor": 5}, headers=owner
    )

    assert response.status_code == 200


# --- cancel -------------------------------------------------------------------------------


async def test_owner_cancels_an_open_listing(client, owner) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.post(f"{LISTINGS}/{listing_id}/cancel", headers=owner)

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    reread = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
    assert reread.json()["status"] == "CANCELLED"


async def test_another_company_cannot_cancel_and_gets_not_found(client, owner, other) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.post(f"{LISTINGS}/{listing_id}/cancel", headers=other)

    assert response.status_code == 404
    reread = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
    assert reread.json()["status"] == "OPEN"


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_cancelling_a_non_open_listing_is_a_conflict(
    client, db_session, owner, status
) -> None:
    listing_id = await post_listing(client, owner)
    await force_listing(db_session, listing_id, status=status)

    response = await client.post(f"{LISTINGS}/{listing_id}/cancel", headers=owner)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "illegal_status_transition"
