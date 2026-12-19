"""The whole marketplace flow through the public HTTP API, as two client companies use it.

Runs on the real clock (no fixed_today), so the pickup window is relative to today.
"""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient

from tests.helpers import BOOKINGS, LISTINGS, OFFERS, PASSWORD, REGISTER, TOKEN, offers_url


async def sign_up(client: AsyncClient, company: str, email: str) -> tuple[dict[str, str], str]:
    """Register a company, sign its user in, and return auth headers and the company id."""
    registered = await client.post(
        REGISTER,
        json={"company_name": company, "country": "PL", "email": email, "password": PASSWORD},
    )
    assert registered.status_code == 201, registered.text
    signed_in = await client.post(TOKEN, json={"email": email, "password": PASSWORD})
    assert signed_in.status_code == 200, signed_in.text
    headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
    me = await client.get("/api/v1/me", headers=headers)
    assert me.json()["company"]["id"] == registered.json()["company"]["id"]
    return headers, registered.json()["company"]["id"]


async def test_post_search_offer_accept_complete(client: AsyncClient) -> None:
    shipper, shipper_id = await sign_up(client, "Vistula Shipping", "ops@vistula.example")
    carrier, carrier_id = await sign_up(client, "Baltic Haulage", "dispatch@baltic.example")

    # The shipper posts cargo that needs a truck from Warsaw to Riga.
    today = datetime.now(UTC).date()
    posted = await client.post(
        LISTINGS,
        json={
            "kind": "CARGO",
            "load_type": "LTL",
            "origin": {"city": "Warsaw", "country": "PL"},
            "destination": {"city": "Riga", "country": "LV"},
            "weight_kg": 1200,
            "pallets": 6,
            "price_minor": 100000,
            "currency": "EUR",
            "pickup_from": str(today + timedelta(days=3)),
            "pickup_to": str(today + timedelta(days=5)),
        },
        headers=shipper,
    )
    assert posted.status_code == 201, posted.text
    listing = posted.json()
    assert (listing["status"], listing["company_id"]) == ("OPEN", shipper_id)

    # The carrier finds it by route.
    search = {"origin_city": "warsaw", "destination_country": "LV", "kind": "CARGO"}
    found = await client.get(LISTINGS, params=search, headers=carrier)
    assert found.status_code == 200, found.text
    assert [item["id"] for item in found.json()["items"]] == [listing["id"]]

    # The carrier offers below the asking price; the shipper sees the offer.
    offered = await client.post(
        offers_url(listing["id"]), json={"price_minor": 95000}, headers=carrier
    )
    assert offered.status_code == 201, offered.text
    offer = offered.json()
    assert (offer["status"], offer["offerer_company_id"]) == ("PENDING", carrier_id)
    on_listing = await client.get(offers_url(listing["id"]), headers=shipper)
    assert [o["id"] for o in on_listing.json()["items"]] == [offer["id"]]

    # The shipper accepts: the listing is booked at the offered price.
    accepted = await client.post(f"{OFFERS}/{offer['id']}/accept", headers=shipper)
    assert accepted.status_code == 201, accepted.text
    booking = accepted.json()
    assert booking["status"] == "ACTIVE"
    assert (booking["listing_id"], booking["offer_id"]) == (listing["id"], offer["id"])
    assert booking["booker_company_id"] == carrier_id
    assert (booking["price_minor"], booking["currency"]) == (95000, "EUR")

    offer_now = await client.get(f"{OFFERS}/{offer['id']}", headers=carrier)
    assert offer_now.json()["status"] == "ACCEPTED"
    listing_now = await client.get(f"{LISTINGS}/{listing['id']}", headers=carrier)
    assert listing_now.json()["status"] == "BOOKED"
    gone = await client.get(LISTINGS, params=search, headers=carrier)
    assert gone.json()["items"] == []
    for party in (shipper, carrier):
        mine = await client.get(BOOKINGS, params={"status": "ACTIVE"}, headers=party)
        assert [b["id"] for b in mine.json()["items"]] == [booking["id"]]

    # The shipper marks the delivery completed.
    completed = await client.post(f"{BOOKINGS}/{booking['id']}/complete", headers=shipper)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "COMPLETED"
    final = await client.get(f"{LISTINGS}/{listing['id']}", headers=shipper)
    assert final.json()["status"] == "COMPLETED"
    for party in (shipper, carrier):
        done = await client.get(BOOKINGS, params={"status": "COMPLETED"}, headers=party)
        assert [b["id"] for b in done.json()["items"]] == [booking["id"]]
