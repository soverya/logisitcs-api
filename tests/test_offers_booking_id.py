"""Task 7.3: an ACCEPTED offer carries the id of the booking it formed; other offers carry
none (specs/offers, "Accepted offer links its booking")."""

import pytest

from tests.helpers import BOOKINGS, OFFERS, offers_url, post_listing, post_offer

pytestmark = pytest.mark.usefixtures("fixed_today")


async def read_offer(client, headers, offer_id: str) -> dict:
    response = await client.get(f"{OFFERS}/{offer_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_pending_offer_has_no_booking_id(client, owner, carrier):
    listing_id = await post_listing(client, owner)
    made = await client.post(offers_url(listing_id), json={}, headers=carrier)

    assert made.json()["booking_id"] is None
    assert (await read_offer(client, carrier, made.json()["id"]))["booking_id"] is None


async def test_accepted_offer_links_its_booking_everywhere(client, owner, carrier, rival):
    listing_id = await post_listing(client, owner)
    offer_id = await post_offer(client, carrier, listing_id)
    losing_id = await post_offer(client, rival, listing_id)
    booking = (await client.post(f"{OFFERS}/{offer_id}/accept", headers=owner)).json()

    assert (await read_offer(client, carrier, offer_id))["booking_id"] == booking["id"]
    assert (await read_offer(client, owner, offer_id))["booking_id"] == booking["id"]
    mine = (await client.get(OFFERS, headers=carrier)).json()["items"]
    assert [(o["id"], o["booking_id"]) for o in mine] == [(offer_id, booking["id"])]
    on_listing = (await client.get(offers_url(listing_id), headers=owner)).json()["items"]
    assert {o["id"]: o["booking_id"] for o in on_listing} == {
        offer_id: booking["id"],
        losing_id: None,
    }


async def test_booking_id_stays_after_the_booking_is_cancelled(client, owner, carrier, rival):
    listing_id = await post_listing(client, owner)
    first_offer = await post_offer(client, carrier, listing_id)
    first = (await client.post(f"{OFFERS}/{first_offer}/accept", headers=owner)).json()
    cancelled = await client.post(f"{BOOKINGS}/{first['id']}/cancel", headers=carrier)
    assert cancelled.status_code == 200, cancelled.text

    # The reopened listing books again with another offer; each offer keeps its own booking.
    second_offer = await post_offer(client, rival, listing_id)
    second = (await client.post(f"{OFFERS}/{second_offer}/accept", headers=owner)).json()

    assert (await read_offer(client, carrier, first_offer))["booking_id"] == first["id"]
    assert (await read_offer(client, rival, second_offer))["booking_id"] == second["id"]
