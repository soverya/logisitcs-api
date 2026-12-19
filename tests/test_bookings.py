import uuid
from dataclasses import dataclass

import pytest

from tests.helpers import BOOKINGS, LISTINGS, OFFERS, offers_url, post_listing, post_offer

pytestmark = pytest.mark.usefixtures("fixed_today")


@dataclass
class Deal:
    listing_id: str
    booking_id: str
    rejected_offer_id: str


@pytest.fixture
async def third(make_account) -> dict[str, str]:
    return await make_account("Third Ltd", "ops@third.example")


@pytest.fixture
async def deal(client, owner, carrier, rival) -> Deal:
    """The owner accepted the carrier's offer; the rival's offer was rejected."""
    listing_id = await post_listing(client, owner)
    offer_id = await post_offer(client, carrier, listing_id)
    rejected_offer_id = await post_offer(client, rival, listing_id)
    accepted = await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)
    assert accepted.status_code == 201, accepted.text
    return Deal(listing_id, accepted.json()["id"], rejected_offer_id)


async def listing_status(client, owner, deal: Deal) -> str:
    return (await client.get(f"{LISTINGS}/{deal.listing_id}", headers=owner)).json()["status"]


async def booking_ids(client, headers, **params) -> list[str]:
    response = await client.get(BOOKINGS, headers=headers, params=params)
    assert response.status_code == 200, response.text
    return [booking["id"] for booking in response.json()["items"]]


# --- cancel ---------------------------------------------------------------------------------


@pytest.mark.parametrize("party", ["carrier", "owner"])
async def test_either_party_cancels_and_the_listing_reopens(
    client, request, owner, deal, party
) -> None:
    response = await client.post(
        f"{BOOKINGS}/{deal.booking_id}/cancel", headers=request.getfixturevalue(party)
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"
    assert await listing_status(client, owner, deal) == "OPEN"


async def test_third_party_cannot_cancel_and_gets_not_found(client, owner, third, deal) -> None:
    response = await client.post(f"{BOOKINGS}/{deal.booking_id}/cancel", headers=third)

    assert response.status_code == 404
    assert await listing_status(client, owner, deal) == "BOOKED"


async def test_cancelling_twice_is_a_conflict(client, carrier, deal) -> None:
    await client.post(f"{BOOKINGS}/{deal.booking_id}/cancel", headers=carrier)

    response = await client.post(f"{BOOKINGS}/{deal.booking_id}/cancel", headers=carrier)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "booking_not_active"


async def test_after_a_cancel_rejected_offers_stay_rejected_and_new_offers_are_allowed(
    client, owner, carrier, rival, deal
) -> None:
    await client.post(f"{BOOKINGS}/{deal.booking_id}/cancel", headers=owner)

    old = await client.get(f"{OFFERS}/{deal.rejected_offer_id}", headers=rival)
    new = await client.post(offers_url(deal.listing_id), json={}, headers=rival)

    assert old.json()["status"] == "REJECTED"
    assert new.status_code == 201, new.text
    assert new.json()["status"] == "PENDING"


# --- complete -------------------------------------------------------------------------------


async def test_owner_completes_the_booking_and_the_listing(client, owner, deal) -> None:
    response = await client.post(f"{BOOKINGS}/{deal.booking_id}/complete", headers=owner)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "COMPLETED"
    assert await listing_status(client, owner, deal) == "COMPLETED"


async def test_booker_cannot_complete(client, owner, carrier, deal) -> None:
    response = await client.post(f"{BOOKINGS}/{deal.booking_id}/complete", headers=carrier)

    assert response.status_code == 403
    assert await listing_status(client, owner, deal) == "BOOKED"


async def test_third_party_cannot_complete_and_gets_not_found(client, third, deal) -> None:
    response = await client.post(f"{BOOKINGS}/{deal.booking_id}/complete", headers=third)

    assert response.status_code == 404


@pytest.mark.parametrize("action", ["cancel", "complete"])
async def test_unknown_booking_is_not_found(client, owner, action) -> None:
    response = await client.post(f"{BOOKINGS}/{uuid.uuid4()}/{action}", headers=owner)

    assert response.status_code == 404


async def test_a_cancelled_booking_cannot_be_completed(client, owner, deal) -> None:
    await client.post(f"{BOOKINGS}/{deal.booking_id}/cancel", headers=owner)

    response = await client.post(f"{BOOKINGS}/{deal.booking_id}/complete", headers=owner)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "booking_not_active"
    assert await listing_status(client, owner, deal) == "OPEN"


# --- list -----------------------------------------------------------------------------------


async def test_both_parties_see_the_booking_and_others_do_not(
    client, owner, carrier, rival, third, deal
) -> None:
    assert await booking_ids(client, owner) == [deal.booking_id]
    assert await booking_ids(client, carrier) == [deal.booking_id]
    assert await booking_ids(client, rival) == []
    assert await booking_ids(client, third) == []


async def test_list_filters_by_status_newest_first(client, owner, carrier, rival, deal) -> None:
    await client.post(f"{BOOKINGS}/{deal.booking_id}/cancel", headers=owner)
    offer_id = await post_offer(client, rival, deal.listing_id)
    rebooked = (await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)).json()["id"]

    assert await booking_ids(client, owner) == [rebooked, deal.booking_id]
    assert await booking_ids(client, owner, status="ACTIVE") == [rebooked]
    assert await booking_ids(client, owner, status="CANCELLED") == [deal.booking_id]
    assert await booking_ids(client, carrier, status="ACTIVE") == []


async def test_unknown_status_filter_is_a_validation_error(client, owner) -> None:
    response = await client.get(BOOKINGS, headers=owner, params={"status": "LOST"})

    assert response.status_code == 422
