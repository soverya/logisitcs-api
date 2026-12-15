import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import User
from app.core import security
from app.core.settings import Settings

ME = "/api/v1/me"
REGISTER = "/api/v1/auth/register"
TOKEN = "/api/v1/auth/token"
EMAIL = "dispatch@acme.example"
PASSWORD = "correct horse battery"


@pytest.fixture
async def registered(client: AsyncClient) -> dict:
    response = await client.post(
        REGISTER,
        json={"company_name": "Acme", "country": "PL", "email": EMAIL, "password": PASSWORD},
    )
    assert response.status_code == 201
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def sign_in(client: AsyncClient) -> str:
    response = await client.post(TOKEN, json={"email": EMAIL, "password": PASSWORD})
    return response.json()["access_token"]


def make_token(settings: Settings, registered: dict, **overrides) -> str:
    kwargs = {
        "user_id": uuid.UUID(registered["user"]["id"]),
        "company_id": uuid.UUID(registered["company"]["id"]),
        "secret": settings.jwt_secret.get_secret_value(),
        "ttl": timedelta(minutes=5),
    } | overrides
    return security.create_access_token(**kwargs)[0]


async def test_me_returns_user_and_company(client: AsyncClient, registered: dict) -> None:
    token = await sign_in(client)

    response = await client.get(ME, headers=bearer(token))

    assert response.status_code == 200
    assert response.json() == {"company": registered["company"], "user": registered["user"]}
    assert "password" not in response.text


async def test_missing_token_is_unauthorized(client: AsyncClient) -> None:
    response = await client.get(ME)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("header", ["Basic abc", "Bearer", "garbage"])
async def test_malformed_authorization_header_is_unauthorized(
    client: AsyncClient, header: str
) -> None:
    response = await client.get(ME, headers={"Authorization": header})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


async def test_garbage_token_is_unauthorized(client: AsyncClient) -> None:
    response = await client.get(ME, headers=bearer("not.a.jwt"))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_expired_token_is_unauthorized(
    client: AsyncClient, registered: dict, settings: Settings
) -> None:
    token = make_token(settings, registered, now=datetime.now(UTC) - timedelta(hours=1))

    response = await client.get(ME, headers=bearer(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_expired"


async def test_token_signed_with_another_secret_is_unauthorized(
    client: AsyncClient, registered: dict, settings: Settings
) -> None:
    token = make_token(settings, registered, secret="x" * 32)

    response = await client.get(ME, headers=bearer(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_token_for_a_deleted_user_is_unauthorized(
    client: AsyncClient, registered: dict, db_session: AsyncSession
) -> None:
    token = await sign_in(client)
    await db_session.execute(delete(User))
    await db_session.commit()

    response = await client.get(ME, headers=bearer(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_token_with_mismatched_company_is_unauthorized(
    client: AsyncClient, registered: dict, settings: Settings
) -> None:
    token = make_token(settings, registered, company_id=uuid.uuid4())

    response = await client.get(ME, headers=bearer(token))

    assert response.status_code == 401


async def test_health_register_and_sign_in_stay_public(client: AsyncClient) -> None:
    assert (await client.get("/health")).status_code == 200
    registered = await client.post(
        REGISTER,
        json={"company_name": "Acme", "country": "PL", "email": EMAIL, "password": PASSWORD},
    )
    assert registered.status_code == 201
    assert (
        await client.post(TOKEN, json={"email": EMAIL, "password": PASSWORD})
    ).status_code == 200


async def test_openapi_declares_bearer_scheme_on_me_only(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()

    assert "security" in spec["paths"][ME]["get"]
    for path in ("/api/v1/auth/register", "/api/v1/auth/token", "/health"):
        for operation in spec["paths"][path].values():
            assert "security" not in operation
