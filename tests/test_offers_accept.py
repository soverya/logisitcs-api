import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.bookings.models import Booking
from app.offers.models import Offer
from tests.helpers import LISTINGS, OFFERS, TODAY, force_listing, post_listing, post_offer

pytestmark = pytest.mark.usefixtures("fixed_today")


@pytest.fixture
async def listing_id(client, owner) -> str:
    return await post_listing(client, owner, price_minor=100000)


async def statuses(db_session, listing_id: str) -> dict[str, str]:
    db_session.expire_all()
    rows = await db_session.scalars(select(Offer).where(Offer.listing_id == uuid.UUID(listing_id)))
    return {str(offer.id): offer.status for offer in rows}


async def bookings(db_session) -> list[Booking]:
    db_session.expire_all()
    return list((await db_session.scalars(select(Booking))).all())


async def listing_status(client, owner, listing_id: str) -> str:
    return (await client.get(f"{LISTINGS}/{listing_id}", headers=owner)).json()["status"]


async def test_acceptance_books_the_listing_at_the_offer_price(
    client, db_session, owner, carrier, listing_id
) -> None:
    offer_id = await post_offer(client, carrier, listing_id, price_minor=95000)
    carrier_company = (await client.get("/api/v1/me", headers=carrier)).json()["company"]["id"]

    response = await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)

    assert response.status_code == 201, response.text
    booking = response.json()
    assert booking["status"] == "ACTIVE"
    assert booking["offer_id"] == offer_id
    assert booking["listing_id"] == listing_id
    assert booking["booker_company_id"] == carrier_company
    assert (booking["price_minor"], booking["currency"]) == (95000, "EUR")
    assert await listing_status(client, owner, listing_id) == "BOOKED"
    assert (await statuses(db_session, listing_id)) == {offer_id: "ACCEPTED"}


async def test_acceptance_rejects_the_other_pending_offers(
    client, db_session, owner, carrier, rival, make_account, listing_id
) -> None:
    third = await make_account("Third Ltd", "ops@third.example")
    winner = await post_offer(client, carrier, listing_id)
    loser = await post_offer(client, rival, listing_id)
    withdrawn = await post_offer(client, third, listing_id)
    await client.post(f"{OFFERS}/{withdrawn}/withdraw", headers=third)

    response = await client.post(f"{OFFERS}/{winner}/accept", headers=owner)

    assert response.status_code == 201, response.text
    assert await statuses(db_session, listing_id) == {
        winner: "ACCEPTED",
        loser: "REJECTED",
        withdrawn: "WITHDRAWN",
    }


async def test_offering_company_cannot_accept(client, db_session, carrier, listing_id) -> None:
    offer_id = await post_offer(client, carrier, listing_id)

    response = await client.post(f"{OFFERS}/{offer_id}/accept", headers=carrier)

    assert response.status_code == 403
    assert await statuses(db_session, listing_id) == {offer_id: "PENDING"}


async def test_third_party_accept_is_not_found(client, carrier, rival, listing_id) -> None:
    offer_id = await post_offer(client, carrier, listing_id)

    response = await client.post(f"{OFFERS}/{offer_id}/accept", headers=rival)

    assert response.status_code == 404


async def test_expired_listing_is_a_conflict_and_nothing_changes(
    client, db_session, owner, carrier, rival, listing_id
) -> None:
    offer_id = await post_offer(client, carrier, listing_id)
    other_id = await post_offer(client, rival, listing_id)
    yesterday = TODAY - timedelta(days=1)
    await force_listing(
        db_session, listing_id, pickup_from=yesterday - timedelta(days=2), pickup_to=yesterday
    )

    response = await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "listing_expired"
    assert await listing_status(client, owner, listing_id) == "OPEN"
    assert await statuses(db_session, listing_id) == {offer_id: "PENDING", other_id: "PENDING"}
    assert await bookings(db_session) == []


async def test_accept_on_the_last_pickup_day_succeeds(
    client, db_session, owner, carrier, listing_id
) -> None:
    offer_id = await post_offer(client, carrier, listing_id)
    await force_listing(db_session, listing_id, pickup_from=TODAY, pickup_to=TODAY)

    response = await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)

    assert response.status_code == 201, response.text


@pytest.mark.parametrize("action", ["withdraw", "decline"])
async def test_non_pending_offer_is_a_conflict_and_nothing_changes(
    client, db_session, owner, carrier, listing_id, action
) -> None:
    offer_id = await post_offer(client, carrier, listing_id)
    actor = carrier if action == "withdraw" else owner
    await client.post(f"{OFFERS}/{offer_id}/{action}", headers=actor)

    response = await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "offer_not_pending"
    assert await listing_status(client, owner, listing_id) == "OPEN"
    assert await bookings(db_session) == []


async def test_accepting_on_a_booked_listing_is_a_conflict(
    client, db_session, owner, carrier, rival, listing_id
) -> None:
    first = await post_offer(client, carrier, listing_id)
    second = await post_offer(client, rival, listing_id)
    await client.post(f"{OFFERS}/{first}/accept", headers=owner)

    response = await client.post(f"{OFFERS}/{second}/accept", headers=owner)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "listing_not_open"
    assert len(await bookings(db_session)) == 1


# --- reading the booked listing -------------------------------------------------------------


async def test_booking_company_can_read_the_booked_listing(
    client, owner, carrier, listing_id
) -> None:
    offer_id = await post_offer(client, carrier, listing_id)
    await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)

    response = await client.get(f"{LISTINGS}/{listing_id}", headers=carrier)

    assert response.status_code == 200
    assert response.json()["status"] == "BOOKED"


async def test_losing_company_cannot_read_the_booked_listing(
    client, owner, carrier, rival, listing_id
) -> None:
    winner = await post_offer(client, carrier, listing_id)
    await post_offer(client, rival, listing_id)
    await client.post(f"{OFFERS}/{winner}/accept", headers=owner)

    response = await client.get(f"{LISTINGS}/{listing_id}", headers=rival)

    assert response.status_code == 404


async def test_former_booker_cannot_read_a_listing_rebooked_by_another_company(
    client, db_session, owner, carrier, rival, listing_id
) -> None:
    first = await post_offer(client, carrier, listing_id)
    await client.post(f"{OFFERS}/{first}/accept", headers=owner)
    # Cancel the booking directly until the cancel-booking endpoint exists (task 5.9).
    await db_session.execute(update(Booking).values(status="CANCELLED"))
    await force_listing(db_session, listing_id, status="OPEN")
    second = await post_offer(client, rival, listing_id)
    accepted = await client.post(f"{OFFERS}/{second}/accept", headers=owner)
    assert accepted.status_code == 201, accepted.text

    former = await client.get(f"{LISTINGS}/{listing_id}", headers=carrier)
    current = await client.get(f"{LISTINGS}/{listing_id}", headers=rival)

    assert former.status_code == 404
    assert current.status_code == 200
