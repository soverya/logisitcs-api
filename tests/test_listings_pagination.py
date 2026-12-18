import pytest
from httpx import AsyncClient

from app.core.clock import utc_today
from tests.test_listings_search import LISTINGS, TODAY, post_listing


@pytest.fixture(autouse=True)
def fixed_today(app) -> None:
    app.dependency_overrides[utc_today] = lambda: TODAY


@pytest.fixture
async def headers(make_account) -> dict[str, str]:
    return await make_account("Searcher Ltd", "searcher@searcher.example")


@pytest.fixture
async def poster(make_account) -> dict[str, str]:
    return await make_account("Poster Ltd", "poster@poster.example")


async def get_page(client: AsyncClient, headers, **params) -> dict:
    response = await client.get(LISTINGS, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def collect_all(client: AsyncClient, headers, **params) -> tuple[list[str], int]:
    """Follow next_cursor to the end. Returns every id in order and the number of pages.

    A `cursor` in params is where to start; without one it starts at the first page.
    """
    ids: list[str] = []
    pages = 0
    cursor = params.pop("cursor", None)
    while True:
        page = await get_page(client, headers, **params, **({"cursor": cursor} if cursor else {}))
        pages += 1
        ids += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            return ids, pages
        assert pages < 50, "pagination does not terminate"


async def test_default_order_is_earliest_first_pickup_and_default_page_size_is_20(
    client, headers, poster
) -> None:
    for day in range(25, 0, -1):  # created latest-first so insertion order is not the answer
        await post_listing(
            client,
            poster,
            pickup_from=f"2027-01-{day:02d}",
            pickup_to="2027-02-01",
        )

    page = await get_page(client, headers)

    assert len(page["items"]) == 20
    assert [item["pickup_from"] for item in page["items"]] == [
        f"2027-01-{day:02d}" for day in range(1, 21)
    ]
    assert page["next_cursor"] is not None

    second = await get_page(client, headers, cursor=page["next_cursor"])
    assert [item["pickup_from"] for item in second["items"]] == [
        f"2027-01-{day:02d}" for day in range(21, 26)
    ]
    assert second["next_cursor"] is None


async def test_a_page_that_ends_exactly_at_the_last_listing_has_no_next_cursor(
    client, headers, poster
) -> None:
    for _ in range(6):
        await post_listing(client, poster)

    ids, pages = await collect_all(client, headers, limit=3)

    assert len(ids) == 6
    assert pages == 2


async def test_an_empty_search_has_no_items_and_no_cursor(client, headers) -> None:
    assert await get_page(client, headers) == {"items": [], "next_cursor": None}


@pytest.mark.parametrize(
    ("sort", "direction", "key", "reverse"),
    [
        ("price_minor", "asc", "price_minor", False),
        ("price_minor", "desc", "price_minor", True),
        ("pickup_from", "desc", "pickup_from", True),
        ("created_at", "asc", "created_at", False),
        ("created_at", "desc", "created_at", True),
    ],
)
async def test_sorting_and_direction(
    client, headers, poster, sort, direction, key, reverse
) -> None:
    for price, day in [(300, 22), (100, 24), (500, 21), (200, 23), (400, 25)]:
        await post_listing(
            client, poster, price_minor=price, pickup_from=f"2027-01-{day}", pickup_to="2027-02-01"
        )

    everything = (await get_page(client, headers, sort=sort, direction=direction))["items"]
    paged, pages = await collect_all(client, headers, sort=sort, direction=direction, limit=2)

    values = [item[key] for item in everything]
    assert len(values) == 5
    assert values == sorted(values, reverse=reverse)
    assert paged == [item["id"] for item in everything]
    assert pages == 3


@pytest.mark.parametrize(
    ("sort", "direction"),
    [
        ("pickup_from", "asc"),
        ("pickup_from", "desc"),
        ("price_minor", "asc"),
        ("price_minor", "desc"),
    ],
)
async def test_duplicate_sort_values_do_not_skip_or_repeat_rows_across_pages(
    client, headers, poster, sort, direction
) -> None:
    created = [await post_listing(client, poster, price_minor=1000) for _ in range(8)]
    created += [await post_listing(client, poster, price_minor=2000) for _ in range(3)]

    ids, pages = await collect_all(client, headers, sort=sort, direction=direction, limit=3)

    assert pages == 4
    assert len(ids) == len(set(ids)), "a listing appeared on two pages"
    assert set(ids) == set(created), "a listing was skipped"
    # Ties are broken by id, in the same direction as the sort, on every request.
    again, _ = await collect_all(client, headers, sort=sort, direction=direction, limit=3)
    assert again == ids
    if sort == "pickup_from":  # every listing shares one pickup_from, so id alone orders them
        assert ids == sorted(ids, reverse=direction == "desc")


@pytest.mark.parametrize("direction", ["asc", "desc"])
async def test_unpriced_listings_sort_last(client, headers, poster, direction) -> None:
    for price in [300, None, 100, None, 200]:
        await post_listing(client, poster, price_minor=price)

    items = (await get_page(client, headers, sort="price_minor", direction=direction))["items"]

    priced = [100, 200, 300] if direction == "asc" else [300, 200, 100]
    assert [item["price_minor"] for item in items] == [*priced, None, None]


@pytest.mark.parametrize("direction", ["asc", "desc"])
async def test_paging_over_mixed_priced_and_unpriced_listings(
    client, headers, poster, direction
) -> None:
    # limit=2 puts page boundaries inside the priced group, across the priced/unpriced
    # border, and inside the unpriced group.
    created = [
        await post_listing(client, poster, price_minor=price)
        for price in [500, None, 100, None, 500, None, 300]
    ]

    by_price = {"sort": "price_minor", "direction": direction}
    everything = (await get_page(client, headers, **by_price))["items"]
    ids, pages = await collect_all(client, headers, **by_price, limit=2)

    assert pages == 4
    assert len(ids) == len(set(ids)), "a listing appeared on two pages"
    assert set(ids) == set(created), "a listing was skipped"
    assert ids == [item["id"] for item in everything]


async def test_filters_apply_on_every_page(client, headers, poster) -> None:
    wanted = [await post_listing(client, poster, kind="CAPACITY") for _ in range(5)]
    for _ in range(4):
        await post_listing(client, poster, kind="CARGO")

    ids, _ = await collect_all(client, headers, kind="CAPACITY", limit=2)

    assert set(ids) == set(wanted)


async def test_page_size_above_the_maximum_is_rejected(client, headers) -> None:
    response = await client.get(LISTINGS, params={"limit": 101}, headers=headers)

    assert response.status_code == 422
    assert "limit" in [d["field"] for d in response.json()["error"]["details"]]


async def test_page_size_of_exactly_the_maximum_is_accepted(client, headers) -> None:
    response = await client.get(LISTINGS, params={"limit": 100}, headers=headers)
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"limit": 0}, "limit"),
        ({"limit": -5}, "limit"),
        ({"sort": "weight"}, "sort"),
        ({"direction": "sideways"}, "direction"),
        ({"cursor": "not-a-cursor"}, "cursor"),
        ({"cursor": "e30"}, "cursor"),  # valid base64 of "{}", missing the cursor fields
    ],
)
async def test_invalid_paging_parameters_are_validation_errors(
    client, headers, params, field
) -> None:
    response = await client.get(LISTINGS, params=params, headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert field in [d["field"] for d in response.json()["error"]["details"]]


async def test_a_cursor_cannot_be_used_with_a_different_sort(client, headers, poster) -> None:
    for _ in range(3):
        await post_listing(client, poster)
    page = await get_page(client, headers, sort="price_minor", limit=1)

    for other in [{"sort": "pickup_from"}, {"sort": "price_minor", "direction": "desc"}]:
        response = await client.get(
            LISTINGS, params={"cursor": page["next_cursor"], "limit": 1, **other}, headers=headers
        )
        assert response.status_code == 422
        assert "cursor" in [d["field"] for d in response.json()["error"]["details"]]


async def test_a_listing_leaving_the_results_between_pages_does_not_disturb_the_rest(
    client, headers, poster
) -> None:
    ids = [
        await post_listing(client, poster, pickup_from=f"2027-01-{d:02d}", pickup_to="2027-02-01")
        for d in range(1, 7)
    ]
    first = await get_page(client, headers, limit=2)
    assert [i["id"] for i in first["items"]] == ids[:2]

    # The listing at the cursor position is cancelled before the next page is requested.
    cancelled = await client.post(f"{LISTINGS}/{ids[1]}/cancel", headers=poster)
    assert cancelled.status_code == 200

    rest, _ = await collect_all(client, headers, cursor=first["next_cursor"], limit=2)
    assert rest == ids[2:]
