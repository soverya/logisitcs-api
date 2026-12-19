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
async def rival(make_account) -> dict[str, str]:
    return await make_account("Rival Ltd", "ops@rival.example")


@pytest.fixture
async def listing_id(client, owner) -> str:
    return await post_listing(client, owner, price_minor=100000)


def ids(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [offer["id"] for offer in response.json()["items"]]


# --- owner ----------------------------------------------------------------------------------


async def test_owner_sees_all_offers_on_the_listing(
    client, owner, carrier, rival, listing_id
) -> None:
    first = await post_offer(client, carrier, listing_id, price_minor=90000)
    second = await post_offer(client, rival, listing_id, price_minor=95000)

    response = await client.get(offers_url(listing_id), headers=owner)

    assert ids(response) == [second, first]  # newest first
    items = response.json()["items"]
    assert [(o["price_minor"], o["status"]) for o in items] == [
        (95000, "PENDING"),
        (90000, "PENDING"),
    ]


async def test_owner_filters_offers_by_status(client, owner, carrier, rival, listing_id) -> None:
    declined = await post_offer(client, carrier, listing_id)
    pending = await post_offer(client, rival, listing_id)
    await client.post(f"{OFFERS}/{declined}/decline", headers=owner)

    pending_only = await client.get(
        offers_url(listing_id), params={"status": "PENDING"}, headers=owner
    )
    declined_only = await client.get(
        offers_url(listing_id), params={"status": "DECLINED"}, headers=owner
    )

    assert ids(pending_only) == [pending]
    assert ids(declined_only) == [declined]


async def test_unknown_status_filter_is_rejected(client, owner, listing_id) -> None:
    response = await client.get(offers_url(listing_id), params={"status": "LOST"}, headers=owner)

    assert response.status_code == 422


async def test_other_companies_cannot_list_offers_on_a_listing(
    client, carrier, rival, listing_id
) -> None:
    await post_offer(client, carrier, listing_id)

    for headers in (carrier, rival):
        response = await client.get(offers_url(listing_id), headers=headers)
        assert response.status_code == 404


# --- offering company -----------------------------------------------------------------------


async def test_company_sees_only_its_own_offers(client, owner, carrier, rival) -> None:
    first_listing = await post_listing(client, owner)
    second_listing = await post_listing(client, owner)
    mine = [
        await post_offer(client, carrier, first_listing),
        await post_offer(client, carrier, second_listing),
    ]
    await post_offer(client, rival, first_listing)

    response = await client.get(OFFERS, headers=carrier)

    assert ids(response) == list(reversed(mine))


async def test_company_filters_its_offers_by_status(client, owner, carrier) -> None:
    first_listing = await post_listing(client, owner)
    second_listing = await post_listing(client, owner)
    withdrawn = await post_offer(client, carrier, first_listing)
    pending = await post_offer(client, carrier, second_listing)
    await client.post(f"{OFFERS}/{withdrawn}/withdraw", headers=carrier)

    response = await client.get(OFFERS, params={"status": "PENDING"}, headers=carrier)

    assert ids(response) == [pending]


# --- single offer ---------------------------------------------------------------------------


async def test_offerer_and_owner_can_read_an_offer(client, owner, carrier, listing_id) -> None:
    offer_id = await post_offer(client, carrier, listing_id)

    for headers in (carrier, owner):
        response = await client.get(f"{OFFERS}/{offer_id}", headers=headers)
        assert response.status_code == 200
        assert response.json()["id"] == offer_id


async def test_another_companys_offer_is_not_found(client, carrier, rival, listing_id) -> None:
    offer_id = await post_offer(client, carrier, listing_id)

    response = await client.get(f"{OFFERS}/{offer_id}", headers=rival)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_unknown_offer_is_not_found(client, carrier) -> None:
    response = await client.get(f"{OFFERS}/{uuid.uuid4()}", headers=carrier)

    assert response.status_code == 404


# --- no offer count -------------------------------------------------------------------------


async def test_listing_and_search_responses_carry_no_offer_count(
    client, owner, carrier, rival, listing_id
) -> None:
    await post_offer(client, carrier, listing_id)
    with_offer = await client.get(f"{LISTINGS}/{listing_id}", headers=rival)
    search = await client.get(LISTINGS, headers=rival)
    assert with_offer.status_code == 200 and search.status_code == 200

    await post_offer(client, rival, listing_id)
    with_two_offers = await client.get(f"{LISTINGS}/{listing_id}", headers=rival)

    # Nothing in the body mentions offers, and a second offer changes nothing in it.
    assert "offer" not in with_offer.text.lower()
    assert "offer" not in search.text.lower()
    assert with_two_offers.json() == with_offer.json()
