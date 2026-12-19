import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.offers.models import Offer
from tests.helpers import TODAY, error_fields, force_listing, offers_url, post_listing

pytestmark = pytest.mark.usefixtures("fixed_today")


@pytest.fixture
async def owner(make_account) -> dict[str, str]:
    return await make_account("Owner Ltd", "owner@owner.example")


@pytest.fixture
async def carrier(make_account) -> dict[str, str]:
    return await make_account("Carrier Ltd", "dispatch@carrier.example")


async def test_offer_on_an_open_listing_is_pending(client, owner, carrier) -> None:
    listing_id = await post_listing(client, owner, price_minor=100000)
    me = (await client.get("/api/v1/me", headers=carrier)).json()

    response = await client.post(
        offers_url(listing_id), json={"price_minor": 95000}, headers=carrier
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "PENDING"
    assert body["listing_id"] == listing_id
    assert body["offerer_company_id"] == me["company"]["id"]
    assert (body["price_minor"], body["currency"]) == (95000, "EUR")


async def test_price_defaults_to_the_asking_price(client, owner, carrier) -> None:
    listing_id = await post_listing(client, owner, price_minor=100000)

    response = await client.post(offers_url(listing_id), json={}, headers=carrier)

    assert response.status_code == 201, response.text
    assert (response.json()["price_minor"], response.json()["currency"]) == (100000, "EUR")


async def test_offer_keeps_its_price_when_the_asking_price_changes(
    client, db_session, owner, carrier
) -> None:
    listing_id = await post_listing(client, owner, price_minor=100000)
    offer = (await client.post(offers_url(listing_id), json={}, headers=carrier)).json()

    edited = await client.patch(
        f"/api/v1/listings/{listing_id}", json={"price_minor": 80000}, headers=owner
    )
    assert edited.status_code == 200, edited.text

    stored = await db_session.get(Offer, uuid.UUID(offer["id"]))
    assert stored is not None
    assert stored.price_minor == 100000


async def test_missing_price_on_an_unpriced_listing_is_rejected(client, owner, carrier) -> None:
    listing_id = await post_listing(client, owner, price_minor=None)

    response = await client.post(offers_url(listing_id), json={}, headers=carrier)

    assert response.status_code == 422
    assert error_fields(response) == ["price_minor"]


@pytest.mark.parametrize("price", [0, -1])
async def test_non_positive_price_is_rejected(client, owner, carrier, price) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.post(
        offers_url(listing_id), json={"price_minor": price}, headers=carrier
    )

    assert response.status_code == 422
    assert error_fields(response) == ["price_minor"]


async def test_unsupported_currency_is_rejected(client, owner, carrier) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.post(
        offers_url(listing_id), json={"price_minor": 1000, "currency": "USD"}, headers=carrier
    )

    assert response.status_code == 422
    assert error_fields(response) == ["currency"]


async def test_offer_on_own_listing_is_rejected(client, owner) -> None:
    listing_id = await post_listing(client, owner)

    response = await client.post(offers_url(listing_id), json={}, headers=owner)

    assert response.status_code == 422
    assert error_fields(response) == ["listing_id"]


@pytest.mark.parametrize("status", ["BOOKED", "COMPLETED", "CANCELLED"])
async def test_offer_on_a_non_open_listing_is_a_conflict(
    client, db_session, owner, carrier, status
) -> None:
    listing_id = await post_listing(client, owner)
    await force_listing(db_session, listing_id, status=status)

    response = await client.post(offers_url(listing_id), json={}, headers=carrier)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "listing_not_open"


async def test_offer_on_the_last_pickup_day_is_allowed(client, db_session, owner, carrier) -> None:
    listing_id = await post_listing(client, owner)
    await force_listing(db_session, listing_id, pickup_from=TODAY, pickup_to=TODAY)

    response = await client.post(offers_url(listing_id), json={}, headers=carrier)

    assert response.status_code == 201, response.text


async def test_offer_on_an_expired_listing_is_a_conflict(
    client, db_session, owner, carrier
) -> None:
    listing_id = await post_listing(client, owner)
    yesterday = TODAY - timedelta(days=1)
    await force_listing(
        db_session, listing_id, pickup_from=yesterday - timedelta(days=2), pickup_to=yesterday
    )

    response = await client.post(offers_url(listing_id), json={}, headers=carrier)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "listing_expired"


async def test_offer_on_an_unknown_listing_is_not_found(client, carrier) -> None:
    response = await client.post(offers_url(str(uuid.uuid4())), json={}, headers=carrier)

    assert response.status_code == 404


async def test_second_pending_offer_is_a_conflict(client, db_session, owner, carrier) -> None:
    listing_id = await post_listing(client, owner)
    first = await client.post(offers_url(listing_id), json={}, headers=carrier)
    assert first.status_code == 201

    response = await client.post(
        offers_url(listing_id), json={"price_minor": 1000}, headers=carrier
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "pending_offer_exists"
    offers = (await db_session.scalars(select(Offer))).all()
    assert [o.price_minor for o in offers] == [first.json()["price_minor"]]


async def test_different_companies_can_each_make_a_pending_offer(
    client, owner, carrier, make_account
) -> None:
    other = await make_account("Other Ltd", "other@other.example")
    listing_id = await post_listing(client, owner)

    responses = [
        await client.post(offers_url(listing_id), json={}, headers=headers)
        for headers in (carrier, other)
    ]

    assert [r.status_code for r in responses] == [201, 201]


async def test_make_offer_waits_for_a_listing_locked_for_update(
    client, session_factory, owner, carrier
) -> None:
    """The make-offer read takes FOR SHARE, so it queues behind an accept or cancel that holds
    the listing FOR UPDATE, and sees the listing as that transaction left it."""
    listing_id = await post_listing(client, owner)
    key = {"id": uuid.UUID(listing_id)}

    async with session_factory() as locker:
        await locker.execute(text("SELECT 1 FROM listings WHERE id = :id FOR UPDATE"), key)
        offer = asyncio.create_task(client.post(offers_url(listing_id), json={}, headers=carrier))
        await asyncio.sleep(0.5)
        assert not offer.done(), "make-offer did not wait for the FOR UPDATE lock"
        await locker.execute(text("UPDATE listings SET status = 'CANCELLED' WHERE id = :id"), key)
        await locker.commit()

    response = await asyncio.wait_for(offer, timeout=5)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "listing_not_open"
