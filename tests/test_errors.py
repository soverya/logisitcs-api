from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, Field

from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized, ValidationFailed
from app.core.settings import Settings
from app.main import create_app


class Payload(BaseModel):
    name: str
    weight: int = Field(gt=0)


@pytest_asyncio.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)

    @app.get("/_err/401")
    async def err_401() -> None:
        raise Unauthorized("Sign in first.")

    @app.get("/_err/403")
    async def err_403() -> None:
        raise Forbidden("Not allowed.", code="not_owner")

    @app.get("/_err/404")
    async def err_404() -> None:
        raise NotFound("No such listing.")

    @app.get("/_err/409")
    async def err_409() -> None:
        raise Conflict("Listing is not open.", code="listing_not_open")

    @app.get("/_err/422")
    async def err_422() -> None:
        raise ValidationFailed(
            "Origin equals destination.", details=[{"field": "destination", "message": "same"}]
        )

    @app.post("/_validate")
    async def validate(payload: Payload) -> Payload:
        return payload

    yield app
    await app.state.engine.dispose()


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.mark.parametrize(
    ("status", "code", "message"),
    [
        (401, "unauthorized", "Sign in first."),
        (403, "not_owner", "Not allowed."),
        (404, "not_found", "No such listing."),
        (409, "listing_not_open", "Listing is not open."),
        (422, "validation_error", "Origin equals destination."),
    ],
)
async def test_domain_errors_use_the_error_shape(
    client: AsyncClient, status: int, code: str, message: str
) -> None:
    response = await client.get(f"/_err/{status}")

    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code
    assert error["message"] == message
    assert isinstance(error["details"], list)
    assert set(response.json()) == {"error"}


async def test_unauthorized_advertises_bearer_scheme(client: AsyncClient) -> None:
    response = await client.get("/_err/401")

    assert response.headers["www-authenticate"] == "Bearer"


async def test_error_details_are_returned(client: AsyncClient) -> None:
    response = await client.get("/_err/422")

    assert response.json()["error"]["details"] == [{"field": "destination", "message": "same"}]


async def test_fastapi_validation_errors_are_converted(client: AsyncClient) -> None:
    response = await client.post("/_validate", json={"weight": 0})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    fields = {(d["location"], d["field"]) for d in error["details"]}
    assert fields == {("body", "name"), ("body", "weight")}
    assert all(d["message"] for d in error["details"])
    assert "detail" not in response.json()


async def test_unknown_route_uses_the_error_shape(client: AsyncClient) -> None:
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_wrong_method_uses_the_error_shape(client: AsyncClient) -> None:
    response = await client.post("/health")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
