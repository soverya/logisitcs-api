"""The generated OpenAPI document lists every endpoint in the specs and the one error shape."""

from httpx import AsyncClient

# Every operation the marketplace-core specs call for, and the error statuses it can return.
EXPECTED = {
    ("POST", "/api/v1/auth/register"): {"409", "422"},
    ("POST", "/api/v1/auth/token"): {"401", "422"},
    ("GET", "/api/v1/me"): {"401"},
    ("POST", "/api/v1/listings"): {"401", "422"},
    ("GET", "/api/v1/listings"): {"401", "422"},
    ("GET", "/api/v1/listings/mine"): {"401", "422"},
    ("GET", "/api/v1/listings/{listing_id}"): {"401", "404", "422"},
    ("PATCH", "/api/v1/listings/{listing_id}"): {"401", "404", "409", "422"},
    ("POST", "/api/v1/listings/{listing_id}/cancel"): {"401", "404", "409", "422"},
    ("POST", "/api/v1/listings/{listing_id}/offers"): {"401", "404", "409", "422"},
    ("GET", "/api/v1/listings/{listing_id}/offers"): {"401", "404", "422"},
    ("GET", "/api/v1/offers"): {"401", "422"},
    ("GET", "/api/v1/offers/{offer_id}"): {"401", "404", "422"},
    ("POST", "/api/v1/offers/{offer_id}/withdraw"): {"401", "403", "404", "409", "422"},
    ("POST", "/api/v1/offers/{offer_id}/decline"): {"401", "403", "404", "409", "422"},
    ("POST", "/api/v1/offers/{offer_id}/accept"): {"401", "403", "404", "409", "422"},
    ("GET", "/api/v1/bookings"): {"401", "422"},
    ("POST", "/api/v1/bookings/{booking_id}/cancel"): {"401", "404", "409", "422"},
    ("POST", "/api/v1/bookings/{booking_id}/complete"): {"401", "403", "404", "409", "422"},
}


async def test_openapi_lists_every_endpoint_with_the_error_shape(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()

    errors: dict[tuple[str, str], set[str]] = {}
    for path, operations in spec["paths"].items():
        if not path.startswith("/api/v1/"):
            continue
        for method, operation in operations.items():
            responses = operation["responses"]
            codes = {code for code in responses if code.startswith(("4", "5"))}
            for code in codes:
                schema = responses[code]["content"]["application/json"]["schema"]
                assert schema == {"$ref": "#/components/schemas/ErrorResponse"}, (path, code)
            errors[(method.upper(), path)] = codes

    assert errors == EXPECTED
    assert "HTTPValidationError" not in spec["components"]["schemas"]
    error = spec["components"]["schemas"]["ErrorBody"]
    assert set(error["required"]) == {"code", "message", "details"}


async def test_docs_page_is_served(client: AsyncClient) -> None:
    response = await client.get("/docs")

    assert response.status_code == 200
    assert "swagger-ui" in response.text
