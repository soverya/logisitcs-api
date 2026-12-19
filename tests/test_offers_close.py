import uuid

import pytest

from tests.helpers import LISTINGS, offers_url, post_listing, post_offer

pytestmark = pytest.mark.usefixtures("fixed_today")

OFFERS = "/api/v1/offers"


@pytest.fixture
async def owner(make_account) -> dict[str, str]:
    return await make_account("Owner Ltd", "owner@owner.example")


@pytest.fixture
async def carrier(make_account) -> dict[str, str]:
    return await make_account("Carrier Ltd", "dispatch@carrier.example")


@pytest.fixture
async def stranger(make_account) -> dict[str, str]:
    return await make_account("Stranger Ltd", "ops@stranger.example")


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
async def test_third_party_gets_not_found(client, carrier, stranger, offer_id, action) -> None:
    response = await client.post(f"{OFFERS}/{offer_id}/{action}", headers=stranger)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("action", ["withdraw", "decline"])
async def test_unknown_offer_is_not_found(client, carrier, action) -> None:
    response = await client.post(f"{OFFERS}/{uuid.uuid4()}/{action}", headers=carrier)

    assert response.status_code == 404
