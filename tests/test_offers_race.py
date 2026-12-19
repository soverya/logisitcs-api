"""Concurrent requests against the real app and PostgreSQL (design decisions 4 and 11).

Each request runs in its own session, as in production. Which request wins a race is up to
the scheduler, so these tests assert what must hold whatever the order. Several independent
listings race at once to try more interleavings per run.
"""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select

from app.bookings.models import Booking, BookingStatus
from app.offers.models import Offer, OfferStatus
from tests.helpers import LISTINGS, OFFERS, offers_url, post_listing, post_offer

pytestmark = pytest.mark.usefixtures("fixed_today")

ROUNDS = 5


async def _pending_offers(db_session, listing_id: str) -> int:
    return await db_session.scalar(
        select(func.count()).where(
            Offer.listing_id == uuid.UUID(listing_id), Offer.status == OfferStatus.PENDING.value
        )
    )


async def test_concurrent_accepts_book_the_listing_once(
    client, db_session, make_account, owner, carrier, rival
) -> None:
    third = await make_account("Third Ltd", "ops@third.example")
    listing_id = await post_listing(client, owner)
    offer_ids = [await post_offer(client, h, listing_id) for h in (carrier, rival, third)]

    responses = await asyncio.gather(
        *(client.post(f"{OFFERS}/{offer_id}/accept", headers=owner) for offer_id in offer_ids)
    )

    codes = sorted(r.status_code for r in responses)
    assert codes == [201, 409, 409], [r.text for r in responses]
    assert {r.json()["error"]["code"] for r in responses if r.status_code == 409} <= {
        "listing_not_open",
        "offer_not_pending",
    }
    winner = next(r.json() for r in responses if r.status_code == 201)
    statuses = dict(
        (
            await db_session.execute(
                select(Offer.id, Offer.status).where(Offer.listing_id == uuid.UUID(listing_id))
            )
        ).all()
    )
    assert statuses == {
        uuid.UUID(offer_id): "ACCEPTED" if offer_id == winner["offer_id"] else "REJECTED"
        for offer_id in offer_ids
    }
    active = await db_session.scalars(
        select(Booking.offer_id).where(
            Booking.listing_id == uuid.UUID(listing_id),
            Booking.status == BookingStatus.ACTIVE.value,
        )
    )
    assert [str(offer_id) for offer_id in active] == [winner["offer_id"]]
    listing = await client.get(f"{LISTINGS}/{listing_id}", headers=owner)
    assert listing.json()["status"] == "BOOKED"


async def test_offer_made_during_an_accept_does_not_stay_pending(
    client, db_session, owner, carrier, rival
) -> None:
    listing_ids = [await post_listing(client, owner) for _ in range(ROUNDS)]
    offer_ids = [await post_offer(client, carrier, listing_id) for listing_id in listing_ids]

    responses = await asyncio.gather(
        *(
            request
            for listing_id, offer_id in zip(listing_ids, offer_ids, strict=True)
            for request in (
                client.post(f"{OFFERS}/{offer_id}/accept", headers=owner),
                client.post(offers_url(listing_id), json={}, headers=rival),
            )
        )
    )

    accepts, offers = responses[0::2], responses[1::2]
    assert [r.status_code for r in accepts] == [201] * ROUNDS, [r.text for r in accepts]
    for response in offers:
        assert response.status_code in (201, 409), response.text
        if response.status_code == 409:
            assert response.json()["error"]["code"] == "listing_not_open"
    for listing_id in listing_ids:
        assert await _pending_offers(db_session, listing_id) == 0


async def test_offer_made_during_a_cancel_does_not_stay_pending(
    client, db_session, owner, carrier
) -> None:
    listing_ids = [await post_listing(client, owner) for _ in range(ROUNDS)]

    responses = await asyncio.gather(
        *(
            request
            for listing_id in listing_ids
            for request in (
                client.post(f"{LISTINGS}/{listing_id}/cancel", headers=owner),
                client.post(offers_url(listing_id), json={}, headers=carrier),
            )
        )
    )

    cancels, offers = responses[0::2], responses[1::2]
    assert [r.status_code for r in cancels] == [200] * ROUNDS, [r.text for r in cancels]
    for response in offers:
        assert response.status_code in (201, 409), response.text
        if response.status_code == 409:
            assert response.json()["error"]["code"] == "listing_not_open"
    for listing_id in listing_ids:
        assert await _pending_offers(db_session, listing_id) == 0
