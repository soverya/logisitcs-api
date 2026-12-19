import uuid

import pytest

from tests.helpers import LISTINGS, OFFERS, offers_url, post_listing, post_offer

pytestmark = pytest.mark.usefixtures("fixed_today")


@pytest.fixture
async def listing_id(client, owner) -> str:
    return await post_listing(client, owner)


@pytest.fixture
async def offer_id(client, carrier, listing_id) -> str:
    return await post_offer(client, carrier, listing_id)


# --- withdraw -------------------------------------------------------------------------------


async def test_offerer_withdraws_a_pending_offer(client, carrier, offer_id) -> None:
    response = await client.post(f"{OFFERS}/{offer_id}/withdraw", headers=carrier)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "WITHDRAWN"


async def test_offer_again_after_withdrawing(client, carrier, listing_id, offer_id) -> None:
    await client.post(f"{OFFERS}/{offer_id}/withdraw", headers=carrier)

    response = await client.post(offers_url(listing_id), json={}, headers=carrier)

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "PENDING"


async def test_withdrawing_a_decided_offer_is_a_conflict(client, owner, carrier, offer_id) -> None:
    await client.post(f"{OFFERS}/{offer_id}/decline", headers=owner)

    response = await client.post(f"{OFFERS}/{offer_id}/withdraw", headers=carrier)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "offer_not_pending"


async def test_owner_cannot_withdraw_an_offer(client, owner, offer_id) -> None:
    response = await client.post(f"{OFFERS}/{offer_id}/withdraw", headers=owner)

    assert response.status_code == 403


# --- decline --------------------------------------------------------------------------------


async def test_owner_declines_a_pending_offer(client, owner, listing_id, offer_id) -> None:
    response = await client.post(f"{OFFERS}/{offer_id}/decline", headers=owner)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "DECLINED"
    listing = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
    assert listing.json()["status"] == "OPEN"


async def test_declining_a_decided_offer_is_a_conflict(client, owner, carrier, offer_id) -> None:
    await client.post(f"{OFFERS}/{offer_id}/withdraw", headers=carrier)

    response = await client.post(f"{OFFERS}/{offer_id}/decline", headers=owner)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "offer_not_pending"


async def test_offerer_cannot_decline_its_own_offer(client, carrier, offer_id) -> None:
    response = await client.post(f"{OFFERS}/{offer_id}/decline", headers=carrier)

    assert response.status_code == 403


# --- third parties --------------------------------------------------------------------------


@pytest.mark.parametrize("action", ["withdraw", "decline"])
async def test_third_party_gets_not_found(client, carrier, rival, offer_id, action) -> None:
    response = await client.post(f"{OFFERS}/{offer_id}/{action}", headers=rival)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("action", ["withdraw", "decline"])
async def test_unknown_offer_is_not_found(client, carrier, action) -> None:
    response = await client.post(f"{OFFERS}/{uuid.uuid4()}/{action}", headers=carrier)

    assert response.status_code == 404


# --- cancelling the listing -----------------------------------------------------------------


async def test_cancelling_a_listing_rejects_its_pending_offers(
    client, owner, carrier, rival, listing_id, offer_id
) -> None:
    rival_offer = await post_offer(client, rival, listing_id)
    await client.post(f"{OFFERS}/{rival_offer}/decline", headers=owner)
    pending_again = await post_offer(client, rival, listing_id, price_minor=90000)

    response = await client.post(f"{LISTINGS}/{listing_id}/cancel", headers=owner)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"
    statuses = {
        offer["id"]: offer["status"]
        for offer in (await client.get(offers_url(listing_id), headers=owner)).json()["items"]
    }
    assert statuses == {offer_id: "REJECTED", rival_offer: "DECLINED", pending_again: "REJECTED"}


async def test_a_refused_cancel_leaves_offers_pending(
    client, carrier, listing_id, offer_id
) -> None:
    response = await client.post(f"{LISTINGS}/{listing_id}/cancel", headers=carrier)

    assert response.status_code == 404
    offer = await client.get(f"{OFFERS}/{offer_id}", headers=carrier)
    assert offer.json()["status"] == "PENDING"
