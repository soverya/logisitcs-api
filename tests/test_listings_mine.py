"""Task 7.2: a company lists its own listings in every status, with a status filter and
stable cursor pages (specs/listings, "Own listings in any status")."""

from datetime import UTC, date, datetime

import pytest

from tests.helpers import (
    LISTINGS,
    error_fields,
    force_listing,
    move_listing,
    post_listing,
)

pytestmark = pytest.mark.usefixtures("fixed_today")

MINE = f"{LISTINGS}/mine"


async def make_every_status(client, db_session, owner, carrier) -> dict[str, str]:
    """One listing of each status for `owner`, plus an OPEN one whose window has passed."""
    ids = {}
    for status in ("OPEN", "BOOKED", "COMPLETED", "CANCELLED"):
        ids[status] = await post_listing(client, owner)
        if status != "OPEN":
            await move_listing(client, owner, carrier, ids[status], status)
    ids["EXPIRED"] = await post_listing(client, owner)
    await force_listing(
        db_session, ids["EXPIRED"], pickup_from=date(2026, 12, 1), pickup_to=date(2026, 12, 2)
    )
    return ids


async def test_lists_every_status_and_no_other_company(client, db_session, owner, carrier):
    ids = await make_every_status(client, db_session, owner, carrier)
    await post_listing(client, carrier)

    response = await client.get(MINE, headers=owner)

    assert response.status_code == 200, response.text
    body = response.json()
    assert {item["id"] for item in body["items"]} == set(ids.values())
    assert body["next_cursor"] is None
    # Newest first.
    created = [item["created_at"] for item in body["items"]]
    assert created == sorted(created, reverse=True)


async def test_filter_by_one_or_several_statuses(client, db_session, owner, carrier):
    ids = await make_every_status(client, db_session, owner, carrier)

    booked = await client.get(MINE, params={"status": "BOOKED"}, headers=owner)
    assert [item["id"] for item in booked.json()["items"]] == [ids["BOOKED"]]

    for params in ({"status": "BOOKED,COMPLETED"}, [("status", "BOOKED"), ("status", "COMPLETED")]):
        both = await client.get(MINE, params=params, headers=owner)
        assert {item["id"] for item in both.json()["items"]} == {ids["BOOKED"], ids["COMPLETED"]}

    open_ = await client.get(MINE, params={"status": "OPEN"}, headers=owner)
    assert {item["id"] for item in open_.json()["items"]} == {ids["OPEN"], ids["EXPIRED"]}


async def test_unknown_status_or_parameter_is_rejected(client, owner):
    bad_status = await client.get(MINE, params={"status": "OPEN,SOLD"}, headers=owner)
    assert bad_status.status_code == 422
    assert error_fields(bad_status) == ["status.1"]

    unknown = await client.get(MINE, params={"kind": "CARGO"}, headers=owner)
    assert unknown.status_code == 422


async def test_stable_pages_over_identical_created_at(client, db_session, owner):
    ids = [await post_listing(client, owner) for _ in range(7)]
    same_moment = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
    for listing_id in ids:
        await force_listing(db_session, listing_id, created_at=same_moment)

    seen, cursor = [], None
    while True:
        params = {"limit": 3} | ({"cursor": cursor} if cursor else {})
        page = await client.get(MINE, params=params, headers=owner)
        assert page.status_code == 200, page.text
        body = page.json()
        assert len(body["items"]) <= 3
        seen += [item["id"] for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert len(seen) == len(set(seen)) == 7
    assert set(seen) == set(ids)


async def test_page_size_cap_and_foreign_cursor(client, owner):
    too_big = await client.get(MINE, params={"limit": 101}, headers=owner)
    assert too_big.status_code == 422
    assert error_fields(too_big) == ["limit"]

    for _ in range(2):
        await post_listing(client, owner)
    search = await client.get(LISTINGS, params={"limit": 1}, headers=owner)
    search_cursor = search.json()["next_cursor"]
    mixed = await client.get(MINE, params={"cursor": search_cursor}, headers=owner)
    assert mixed.status_code == 422
    assert error_fields(mixed) == ["cursor"]


async def test_requires_sign_in(client):
    assert (await client.get(MINE)).status_code == 401
