import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import AsyncClient

from app.core import security
from app.core.settings import Settings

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


async def test_valid_credentials_return_a_token_with_expiry(
    client: AsyncClient, registered: dict, settings: Settings
) -> None:
    before = datetime.now(UTC)
    response = await client.post(TOKEN, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == settings.access_token_minutes * 60
    expires_at = datetime.fromisoformat(body["expires_at"])
    assert before + timedelta(minutes=29) < expires_at < datetime.now(UTC) + timedelta(minutes=31)

    claims = jwt.decode(
        body["access_token"],
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
    )
    assert claims["sub"] == registered["user"]["id"]
    assert claims["cid"] == registered["company"]["id"]
    assert claims["exp"] == int(expires_at.timestamp())


async def test_email_is_matched_case_insensitively(client: AsyncClient, registered: dict) -> None:
    response = await client.post(
        TOKEN, json={"email": "Dispatch@ACME.example", "password": PASSWORD}
    )

    assert response.status_code == 200


async def test_wrong_password_and_unknown_email_get_the_same_error(
    client: AsyncClient, registered: dict
) -> None:
    wrong_password = await client.post(TOKEN, json={"email": EMAIL, "password": "wrong password!"})
    unknown_email = await client.post(
        TOKEN, json={"email": "nobody@acme.example", "password": PASSWORD}
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"
    assert wrong_password.headers["www-authenticate"] == "Bearer"


async def test_unknown_email_still_costs_a_password_verification(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    real = security._verify_sync

    def spy(password_hash: str, password: str) -> bool:
        seen.append(password_hash)
        return real(password_hash, password)

    monkeypatch.setattr(security, "_verify_sync", spy)

    response = await client.post(TOKEN, json={"email": "nobody@acme.example", "password": PASSWORD})

    assert response.status_code == 401
    assert seen == [security.DUMMY_PASSWORD_HASH]


async def test_malformed_sign_in_is_a_validation_error(client: AsyncClient) -> None:
    response = await client.post(TOKEN, json={"email": "not-an-email", "password": "x"})

    assert response.status_code == 422
    assert [d["field"] for d in response.json()["error"]["details"]] == ["email"]


def test_token_signed_with_another_secret_is_rejected() -> None:
    token, _ = security.create_access_token(
        user_id=uuid.uuid4(), company_id=uuid.uuid4(), secret="a" * 32, ttl=timedelta(minutes=5)
    )

    with pytest.raises(jwt.InvalidSignatureError):
        security.decode_access_token(token, secret="b" * 32)
