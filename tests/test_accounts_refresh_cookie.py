from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import RefreshToken
from app.core.security import hash_refresh_token
from app.core.settings import Settings
from tests.helpers import EMAIL, PASSWORD, TOKEN


def _refresh_cookie(response: Response) -> tuple[str, dict[str, str]]:
    headers = [h for h in response.headers.get_list("set-cookie") if h.startswith("refresh_token=")]
    assert len(headers) == 1
    morsel = SimpleCookie(headers[0])["refresh_token"]
    attributes = {key: morsel[key] for key in ("path", "max-age", "samesite")}
    flags = headers[0].lower()
    attributes["httponly"] = str("httponly" in flags)
    attributes["secure"] = str("secure" in flags)
    return morsel.value, attributes


async def _sign_in(client: AsyncClient) -> Response:
    response = await client.post(TOKEN, json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    return response


async def test_sign_in_sets_an_http_only_secure_refresh_cookie(
    client: AsyncClient, registered: dict, settings: Settings
) -> None:
    response = await _sign_in(client)

    token, attributes = _refresh_cookie(response)
    assert len(token) >= 43
    assert attributes == {
        "path": "/api/v1/auth",
        "max-age": str(settings.refresh_token_days * 86400),
        "samesite": "lax",
        "httponly": "True",
        "secure": "True",
    }
    assert token not in response.text


async def test_only_the_hash_of_the_refresh_token_is_stored(
    client: AsyncClient, registered: dict, db_session: AsyncSession, settings: Settings
) -> None:
    before = datetime.now(UTC)
    token, _ = _refresh_cookie(await _sign_in(client))

    rows = (await db_session.scalars(select(RefreshToken))).all()
    assert len(rows) == 1
    row = rows[0]
    assert str(row.user_id) == registered["user"]["id"]
    assert row.token_hash == hash_refresh_token(token)
    assert token not in {row.token_hash, str(row.id)}
    assert row.revoked_at is None
    expected = before + timedelta(days=settings.refresh_token_days)
    assert expected <= row.expires_at <= expected + timedelta(minutes=1)


async def test_each_sign_in_issues_a_new_refresh_token(
    client: AsyncClient, registered: dict, db_session: AsyncSession
) -> None:
    first, _ = _refresh_cookie(await _sign_in(client))
    second, _ = _refresh_cookie(await _sign_in(client))

    assert first != second
    hashes = set(await db_session.scalars(select(RefreshToken.token_hash)))
    assert hashes == {hash_refresh_token(first), hash_refresh_token(second)}


async def test_failed_sign_in_sets_no_cookie_and_stores_nothing(
    client: AsyncClient, registered: dict, db_session: AsyncSession
) -> None:
    response = await client.post(TOKEN, json={"email": EMAIL, "password": "wrong password!"})

    assert response.status_code == 401
    assert "set-cookie" not in response.headers
    assert (await db_session.scalars(select(RefreshToken))).all() == []


async def test_refresh_token_hash_is_unique(
    client: AsyncClient, registered: dict, db_session: AsyncSession
) -> None:
    token, _ = _refresh_cookie(await _sign_in(client))
    row = await db_session.scalar(select(RefreshToken))
    assert row is not None

    db_session.add(
        RefreshToken(
            user_id=row.user_id,
            token_hash=hash_refresh_token(token),
            expires_at=row.expires_at,
        )
    )
    with pytest.raises(IntegrityError, match="uq_refresh_tokens_token_hash"):
        await db_session.flush()
    await db_session.rollback()
