import asyncio
import threading

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.accounts.models import Company, User
from app.core import security

URL = "/api/v1/auth/register"


def payload(**overrides: str) -> dict[str, str]:
    body = {
        "company_name": "Acme Freight",
        "country": "PL",
        "email": "dispatch@acme.example",
        "password": "correct horse battery",
    }
    return {**body, **overrides}


async def count(session_factory: async_sessionmaker[AsyncSession], model: type) -> int:
    async with session_factory() as session:
        return await session.scalar(select(func.count()).select_from(model))


async def test_registration_creates_company_and_user(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    response = await client.post(URL, json=payload())

    assert response.status_code == 201
    body = response.json()
    assert body["company"]["name"] == "Acme Freight"
    assert body["company"]["country"] == "PL"
    assert body["user"]["email"] == "dispatch@acme.example"
    assert set(body["company"]) == {"id", "name", "country"}
    assert set(body["user"]) == {"id", "email"}
    assert "password" not in response.text
    assert "argon2" not in response.text

    async with session_factory() as session:
        user = (await session.scalars(select(User))).one()
        assert str(user.company_id) == body["company"]["id"]
        assert user.password_hash.startswith("$argon2id$")
        assert "correct horse battery" not in user.password_hash


async def test_email_and_country_are_normalised(client: AsyncClient) -> None:
    response = await client.post(
        URL, json=payload(email="  Dispatch@Acme.Example ", country="pl", company_name="  Acme  ")
    )

    assert response.status_code == 201
    assert response.json()["user"]["email"] == "dispatch@acme.example"
    assert response.json()["company"]["country"] == "PL"
    assert response.json()["company"]["name"] == "Acme"


async def test_duplicate_email_is_a_conflict_and_creates_nothing(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    assert (await client.post(URL, json=payload())).status_code == 201

    response = await client.post(
        URL, json=payload(company_name="Other", email="DISPATCH@acme.example")
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"
    assert await count(session_factory, Company) == 1
    assert await count(session_factory, User) == 1


async def test_simultaneous_registrations_with_one_email_have_one_winner(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    responses = await asyncio.gather(
        *(client.post(URL, json=payload(company_name=f"Co {n}")) for n in range(4))
    )

    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409]
    assert await count(session_factory, Company) == 1
    assert await count(session_factory, User) == 1


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"password": "123456789"}, "password"),  # 9 characters
        ({"email": "not-an-email"}, "email"),
        ({"country": "POL"}, "country"),
        ({"company_name": "   "}, "company_name"),
        ({"password": "x" * 129}, "password"),
    ],
)
async def test_invalid_input_is_rejected_naming_the_field(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    overrides: dict[str, str],
    field: str,
) -> None:
    response = await client.post(URL, json=payload(**overrides))

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert [d["field"] for d in error["details"]] == [field]
    assert await count(session_factory, Company) == 0


async def test_all_invalid_fields_are_named_together(client: AsyncClient) -> None:
    response = await client.post(URL, json=payload(email="nope", password="short"))

    fields = {d["field"] for d in response.json()["error"]["details"]}
    assert fields == {"email", "password"}


async def test_missing_fields_are_rejected(client: AsyncClient) -> None:
    response = await client.post(URL, json={})

    assert response.status_code == 422
    fields = {d["field"] for d in response.json()["error"]["details"]}
    assert fields == {"company_name", "country", "email", "password"}


async def test_password_is_hashed_in_a_worker_thread_not_on_the_event_loop(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_hash = security._hash_sync
    calls: list[tuple[bool, bool]] = []

    def spy(password: str) -> str:
        try:
            asyncio.get_running_loop()
            on_loop = True
        except RuntimeError:  # no running loop in this thread: not the event loop thread
            on_loop = False
        calls.append((threading.current_thread() is threading.main_thread(), on_loop))
        return real_hash(password)

    monkeypatch.setattr(security, "_hash_sync", spy)

    response = await client.post(URL, json=payload())

    assert response.status_code == 201
    assert calls == [(False, False)]
