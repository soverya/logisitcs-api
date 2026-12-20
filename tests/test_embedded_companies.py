"""Task 7.1: listings, offers and bookings embed the companies involved (design decision 14),
and a page costs the same number of queries however many rows it has."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings.models import Booking
from app.offers.models import Offer
from tests.helpers import (
    BOOKINGS,
    LISTINGS,
    OFFERS,
    add_company,
    add_listing,
    listing_payload,
    offers_url,
    post_listing,
    post_offer,
)

pytestmark = pytest.mark.usefixtures("fixed_today")

OWNER = {"name": "Owner Ltd", "country": "PL"}
CARRIER = {"name": "Carrier Ltd", "country": "PL"}


def summary(body: dict) -> dict:
    """A company summary without its id, for comparing with OWNER and CARRIER."""
    return {"name": body["name"], "country": body["country"]}


async def company_id(client: AsyncClient, headers: dict[str, str]) -> uuid.UUID:
    me = await client.get("/api/v1/me", headers=headers)
    return uuid.UUID(me.json()["company"]["id"])


async def test_listing_responses_embed_owner_company(client, owner, carrier):
    created = await client.post(LISTINGS, json=listing_payload(), headers=owner)
    listing = created.json()
    assert summary(listing["company"]) == OWNER
    assert listing["company"]["id"] == listing["company_id"]

    read = await client.get(f"{LISTINGS}/{listing['id']}", headers=carrier)
    assert summary(read.json()["company"]) == OWNER

    edited = await client.patch(
        f"{LISTINGS}/{listing['id']}", json={"price_minor": 90000}, headers=owner
    )
    assert summary(edited.json()["company"]) == OWNER

    found = await client.get(LISTINGS, headers=carrier)
    assert [summary(item["company"]) for item in found.json()["items"]] == [OWNER]

    cancelled = await client.post(f"{LISTINGS}/{listing['id']}/cancel", headers=owner)
    assert summary(cancelled.json()["company"]) == OWNER


async def test_offer_responses_embed_offerer_company(client, owner, carrier):
    listing_id = await post_listing(client, owner)
    made = await client.post(offers_url(listing_id), json={}, headers=carrier)
    offer = made.json()
    assert summary(offer["offerer_company"]) == CARRIER
    assert offer["offerer_company"]["id"] == offer["offerer_company_id"]

    for headers, url in [
        (carrier, f"{OFFERS}/{offer['id']}"),
        (owner, f"{OFFERS}/{offer['id']}"),
    ]:
        response = await client.get(url, headers=headers)
        assert summary(response.json()["offerer_company"]) == CARRIER
    for headers, url in [(carrier, OFFERS), (owner, offers_url(listing_id))]:
        response = await client.get(url, headers=headers)
        assert [summary(o["offerer_company"]) for o in response.json()["items"]] == [CARRIER]

    withdrawn = await client.post(f"{OFFERS}/{offer['id']}/withdraw", headers=carrier)
    assert summary(withdrawn.json()["offerer_company"]) == CARRIER


async def test_booking_responses_embed_both_companies(client, owner, carrier):
    listing_id = await post_listing(client, owner)
    offer_id = await post_offer(client, carrier, listing_id)
    accepted = await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)
    booking = accepted.json()
    assert summary(booking["owner_company"]) == OWNER
    assert summary(booking["booker_company"]) == CARRIER
    assert booking["booker_company"]["id"] == booking["booker_company_id"]

    for headers in (owner, carrier):
        listed = await client.get(BOOKINGS, headers=headers)
        [item] = listed.json()["items"]
        assert summary(item["owner_company"]) == OWNER
        assert summary(item["booker_company"]) == CARRIER

    completed = await client.post(f"{BOOKINGS}/{booking['id']}/complete", headers=owner)
    assert summary(completed.json()["owner_company"]) == OWNER
    assert summary(completed.json()["booker_company"]) == CARRIER


# --- Query counts ---------------------------------------------------------------------------


@contextmanager
def count_queries(app: FastAPI) -> Iterator[list[str]]:
    statements: list[str] = []

    def record(**event_args):
        statements.append(event_args["statement"])

    engine = app.state.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record, named=True)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def queries_for(app: FastAPI, client: AsyncClient, url: str, headers) -> int:
    with count_queries(app) as statements:
        response = await client.get(url, headers=headers)
    assert response.status_code == 200, response.text
    return len(statements)


async def _add_deals(
    db_session: AsyncSession, *, owner_id: uuid.UUID, carrier_id: uuid.UUID, count: int
) -> None:
    """`count` listings, each by its own company, each with an accepted offer and an active
    booking by the carrier, plus a pending offer by the owner on each listing."""
    for n in range(count):
        other = await add_company(db_session, name=f"Company {n}", country="LT")
        listing = await add_listing(db_session, other.id, status="BOOKED")
        offer = Offer(
            listing_id=listing.id,
            offerer_company_id=carrier_id,
            status="ACCEPTED",
            price_minor=100000,
            currency="EUR",
        )
        mine = Offer(
            listing_id=listing.id,
            offerer_company_id=owner_id,
            status="REJECTED",
            price_minor=90000,
            currency="EUR",
        )
        db_session.add_all([offer, mine])
        await db_session.flush()
        db_session.add(
            Booking(
                listing_id=listing.id,
                booker_company_id=carrier_id,
                offer_id=offer.id,
                status="ACTIVE",
                price_minor=100000,
                currency="EUR",
            )
        )
    await db_session.commit()


async def test_page_query_count_does_not_grow_with_rows(app, client, db_session, owner, carrier):
    owner_id = await company_id(client, owner)
    carrier_id = await company_id(client, carrier)

    async def counts() -> dict[str, int]:
        return {
            "search": await queries_for(app, client, LISTINGS, carrier),
            "my offers": await queries_for(app, client, OFFERS, carrier),
            "my bookings": await queries_for(app, client, BOOKINGS, carrier),
        }

    # One row of each first, then twenty.
    await add_listing(db_session, owner_id)
    await _add_deals(db_session, owner_id=owner_id, carrier_id=carrier_id, count=1)
    one = await counts()

    for _ in range(19):
        await add_listing(db_session, owner_id)
    await _add_deals(db_session, owner_id=owner_id, carrier_id=carrier_id, count=19)
    twenty = await counts()

    pages = {
        name: len((await client.get(url, headers=carrier)).json()["items"])
        for name, url in [("search", LISTINGS), ("my offers", OFFERS), ("my bookings", BOOKINGS)]
    }
    assert pages == {"search": 20, "my offers": 20, "my bookings": 20}
    assert twenty == one


async def test_offers_on_a_listing_query_count_does_not_grow(app, client, db_session, owner):
    """The owner's view of a listing's offers, each offer from a different company."""
    owner_id = await company_id(client, owner)
    listing = await add_listing(db_session, owner_id)
    await db_session.commit()

    async def add_offers(count: int, start: int) -> None:
        for n in range(start, start + count):
            other = await add_company(db_session, name=f"Bidder {n}")
            db_session.add(
                Offer(
                    listing_id=listing.id,
                    offerer_company_id=other.id,
                    status="PENDING",
                    price_minor=100000 + n,
                    currency="EUR",
                )
            )
        await db_session.commit()

    url = offers_url(str(listing.id))
    await add_offers(1, 0)
    one = await queries_for(app, client, url, owner)
    await add_offers(19, 1)
    twenty = await queries_for(app, client, url, owner)
    assert twenty == one
