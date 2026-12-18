from datetime import date

import pytest
from httpx import AsyncClient

from app.core.clock import utc_today

LISTINGS = "/api/v1/listings"
TODAY = date(2026, 12, 15)


@pytest.fixture(autouse=True)
def fixed_today(app) -> None:
    app.dependency_overrides[utc_today] = lambda: TODAY


def payload(**overrides) -> dict:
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


def fields(response) -> list[str]:
    return [d["field"] for d in response.json()["error"]["details"]]


async def test_valid_cargo_listing_is_created_open_and_owned_by_the_callers_company(
    client: AsyncClient, make_account
) -> None:
    headers = await make_account()
    me = (await client.get("/api/v1/me", headers=headers)).json()

    response = await client.post(LISTINGS, json=payload(), headers=headers)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "OPEN"
    assert body["kind"] == "CARGO"
    assert body["company_id"] == me["company"]["id"]
    assert body["origin"] == {"city": "Warsaw", "country": "PL"}
    assert body["destination"] == {"city": "Riga", "country": "LV"}
    assert body["price_minor"] == 125000
    assert body["currency"] == "EUR"


async def test_valid_capacity_listing_with_optional_size_fields(
    client: AsyncClient, make_account
) -> None:
    headers = await make_account()

    response = await client.post(
        LISTINGS,
        json=payload(
            kind="CAPACITY",
            load_type="FTL",
            volume_m3="82.50",
            pallets=33,
            loading_meters="13.6",
        ),
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "CAPACITY"
    assert body["load_type"] == "FTL"
    assert body["status"] == "OPEN"
    assert body["pallets"] == 33
    assert body["volume_m3"] == "82.50"
    assert body["loading_meters"] == "13.60"


async def test_currency_defaults_to_eur(client: AsyncClient, make_account) -> None:
    headers = await make_account()
    body = payload()
    del body["currency"]

    response = await client.post(LISTINGS, json=body, headers=headers)

    assert response.status_code == 201
    assert response.json()["currency"] == "EUR"


async def test_price_and_currency_round_trip_exactly(client: AsyncClient, make_account) -> None:
    headers = await make_account()
    created = (await client.post(LISTINGS, json=payload(price_minor=1), headers=headers)).json()
    assert (created["price_minor"], created["currency"]) == (1, "EUR")


@pytest.mark.parametrize("omit", [True, False], ids=["omitted", "explicit-null"])
async def test_listing_without_asking_price_is_created(
    client: AsyncClient, make_account, omit: bool
) -> None:
    headers = await make_account()
    body = payload(price_minor=None)
    if omit:
        del body["price_minor"]

    response = await client.post(LISTINGS, json=body, headers=headers)

    assert response.status_code == 201, response.text
    created = response.json()
    assert (created["status"], created["price_minor"], created["currency"]) == ("OPEN", None, "EUR")
    reread = (await client.get(f"{LISTINGS}/{created['id']}", headers=headers)).json()
    assert (reread["price_minor"], reread["currency"]) == (None, "EUR")


async def test_country_and_city_are_normalised(client: AsyncClient, make_account) -> None:
    headers = await make_account()

    response = await client.post(
        LISTINGS,
        json=payload(
            origin={"city": "  Warsaw ", "country": "pl"},
            destination={"city": "Riga", "country": " lv"},
        ),
        headers=headers,
    )

    assert response.status_code == 201
    assert response.json()["origin"] == {"city": "Warsaw", "country": "PL"}
    assert response.json()["destination"]["country"] == "LV"


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"weight_kg": 0}, "weight_kg"),
        ({"weight_kg": -10}, "weight_kg"),
        ({"weight_kg": 10**9}, "weight_kg"),
        ({"volume_m3": "0"}, "volume_m3"),
        ({"volume_m3": "-1.5"}, "volume_m3"),
        ({"pallets": 0}, "pallets"),
        ({"loading_meters": "0"}, "loading_meters"),
        ({"price_minor": 0}, "price_minor"),
        ({"price_minor": -5}, "price_minor"),
        ({"currency": "USD"}, "currency"),
        ({"kind": "BOTH"}, "kind"),
        ({"load_type": "FCL"}, "load_type"),
        ({"origin": {"city": "", "country": "PL"}}, "origin.city"),
        ({"origin": {"city": "Warsaw", "country": "POL"}}, "origin.country"),
    ],
)
async def test_invalid_field_is_a_validation_error_naming_the_field(
    client: AsyncClient, make_account, overrides: dict, field: str
) -> None:
    headers = await make_account()

    response = await client.post(LISTINGS, json=payload(**overrides), headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert fields(response) == [field]


async def test_missing_required_fields_are_all_reported(client: AsyncClient, make_account) -> None:
    headers = await make_account()

    response = await client.post(LISTINGS, json={}, headers=headers)

    assert response.status_code == 422
    reported = set(fields(response))
    assert {"kind", "load_type", "origin", "destination", "weight_kg"} <= reported
    assert "price_minor" not in reported  # the asking price is optional


@pytest.mark.parametrize(
    "destination",
    [
        {"city": "Warsaw", "country": "PL"},
        {"city": "WARSAW", "country": "pl"},
    ],
)
async def test_same_origin_and_destination_is_rejected(
    client: AsyncClient, make_account, destination: dict
) -> None:
    headers = await make_account()

    response = await client.post(LISTINGS, json=payload(destination=destination), headers=headers)

    assert response.status_code == 422
    assert fields(response) == ["destination"]


async def test_same_city_name_in_another_country_is_a_different_place(
    client: AsyncClient, make_account
) -> None:
    headers = await make_account()

    response = await client.post(
        LISTINGS,
        json=payload(
            origin={"city": "Valencia", "country": "ES"},
            destination={"city": "Valencia", "country": "VE"},
        ),
        headers=headers,
    )

    assert response.status_code == 201


async def test_inverted_pickup_window_is_rejected(client: AsyncClient, make_account) -> None:
    headers = await make_account()

    response = await client.post(
        LISTINGS,
        json=payload(pickup_from="2026-12-22", pickup_to="2026-12-21"),
        headers=headers,
    )

    assert response.status_code == 422
    assert fields(response) == ["pickup_to"]


async def test_window_ending_before_today_is_rejected(client: AsyncClient, make_account) -> None:
    headers = await make_account()

    response = await client.post(
        LISTINGS,
        json=payload(pickup_from="2026-12-10", pickup_to="2026-12-14"),
        headers=headers,
    )

    assert response.status_code == 422
    assert fields(response) == ["pickup_to"]


async def test_window_ending_today_is_accepted(client: AsyncClient, make_account) -> None:
    headers = await make_account()

    response = await client.post(
        LISTINGS,
        json=payload(pickup_from="2026-12-10", pickup_to=TODAY.isoformat()),
        headers=headers,
    )

    assert response.status_code == 201


async def test_status_in_the_request_cannot_choose_the_initial_status(
    client: AsyncClient, make_account
) -> None:
    headers = await make_account()

    response = await client.post(LISTINGS, json=payload(status="BOOKED"), headers=headers)

    assert response.status_code == 201
    assert response.json()["status"] == "OPEN"


async def test_creating_a_listing_requires_authentication(client: AsyncClient) -> None:
    response = await client.post(LISTINGS, json=payload())

    assert response.status_code == 401
