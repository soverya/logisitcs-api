"""Helpers shared by the test modules. Test modules import from here, never from each other."""

import uuid
from datetime import date

from httpx import AsyncClient, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import Company
from app.listings.models import Listing

REGISTER = "/api/v1/auth/register"
TOKEN = "/api/v1/auth/token"
LISTINGS = "/api/v1/listings"
OFFERS = "/api/v1/offers"
BOOKINGS = "/api/v1/bookings"
# The account made by the `registered` fixture, and the password of every test account.
EMAIL = "dispatch@acme.example"
PASSWORD = "correct horse battery"
# "Today" for every test that uses the fixed_today fixture (see conftest).
TODAY = date(2026, 12, 15)


# --- HTTP -----------------------------------------------------------------------------------


def listing_payload(**overrides) -> dict:
    """A valid create-listing body: Warsaw -> Riga cargo, picked up a few days after TODAY."""
    return {
        "kind": "CARGO",
        "load_type": "LTL",
        "origin": {"city": "Warsaw", "country": "PL"},
        "destination": {"city": "Riga", "country": "LV"},
        "weight_kg": 1200,
        "price_minor": 125000,
        "currency": "EUR",
        "pickup_from": "2026-12-20",
        "pickup_to": "2026-12-22",
    } | overrides


async def post_listing(client: AsyncClient, headers: dict[str, str], **overrides) -> str:
    """Create a listing through the API and return its id."""
    response = await client.post(LISTINGS, json=listing_payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def offers_url(listing_id: str) -> str:
    return f"{LISTINGS}/{listing_id}/offers"


async def post_offer(client: AsyncClient, headers: dict[str, str], listing_id: str, **body) -> str:
    """Make an offer through the API and return its id."""
    response = await client.post(offers_url(listing_id), json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def move_listing(
    client: AsyncClient,
    owner: dict[str, str],
    booker: dict[str, str],
    listing_id: str,
    status: str,
) -> None:
    """Move an OPEN listing to `status` through the API: cancel it, or accept an offer from
    `booker` (BOOKED) and then complete the booking (COMPLETED)."""
    if status == "CANCELLED":
        cancelled = await client.post(f"{LISTINGS}/{listing_id}/cancel", headers=owner)
        assert cancelled.status_code == 200, cancelled.text
        return
    offer_id = await post_offer(client, booker, listing_id)
    accepted = await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)
    assert accepted.status_code == 201, accepted.text
    if status == "COMPLETED":
        booking_id = accepted.json()["id"]
        completed = await client.post(f"{BOOKINGS}/{booking_id}/complete", headers=owner)
        assert completed.status_code == 200, completed.text
    else:
        assert status == "BOOKED", status


def error_fields(response: Response) -> list[str]:
    """The `field` of every detail in an error response."""
    return [d["field"] for d in response.json()["error"]["details"]]


# --- Database -------------------------------------------------------------------------------


async def force_listing(db_session: AsyncSession, listing_id: str, **values) -> None:
    """Set listing columns directly, for states the API cannot reach in a test: a pickup
    window in the past. Use `move_listing` for status changes."""
    await db_session.execute(
        update(Listing).where(Listing.id == uuid.UUID(listing_id)).values(**values)
    )
    await db_session.commit()


async def add_company(
    session: AsyncSession, name: str = "Acme Freight", country: str = "PL"
) -> Company:
    company = Company(name=name, country=country)
    session.add(company)
    await session.flush()
    return company


def listing_row(company_id: uuid.UUID, **overrides) -> Listing:
    """A valid listing row, not yet added to a session."""
    values = {
        "company_id": company_id,
        "kind": "CARGO",
        "load_type": "LTL",
        "origin_city": "Warsaw",
        "origin_country": "PL",
        "destination_city": "Riga",
        "destination_country": "LV",
        "weight_kg": 1000,
        "price_minor": 125000,
        "currency": "EUR",
        "pickup_from": date(2026, 12, 20),
        "pickup_to": date(2026, 12, 22),
    } | overrides
    return Listing(**values)


async def add_listing(session: AsyncSession, company_id: uuid.UUID, **overrides) -> Listing:
    listing = listing_row(company_id, **overrides)
    session.add(listing)
    await session.flush()
    return listing
