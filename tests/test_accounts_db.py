import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.accounts.models import Company, User


async def _company(
    session: AsyncSession, name: str = "Acme Freight", country: str = "PL"
) -> Company:
    company = Company(name=name, country=country)
    session.add(company)
    await session.flush()
    return company


async def test_company_and_user_get_uuid_keys(db_session: AsyncSession) -> None:
    company = await _company(db_session)
    user = User(company_id=company.id, email="a@example.com", password_hash="x")
    db_session.add(user)
    await db_session.flush()

    assert company.id.version == 4
    assert user.id.version == 4
    await db_session.rollback()


async def test_duplicate_email_is_rejected_by_the_database(db_session: AsyncSession) -> None:
    first = await _company(db_session, "First")
    second = await _company(db_session, "Second")
    db_session.add(User(company_id=first.id, email="same@example.com", password_hash="x"))
    await db_session.flush()

    db_session.add(User(company_id=second.id, email="same@example.com", password_hash="x"))
    with pytest.raises(IntegrityError, match="uq_users_email"):
        await db_session.flush()
    await db_session.rollback()


async def test_company_can_have_only_one_user(db_session: AsyncSession) -> None:
    company = await _company(db_session)
    db_session.add(User(company_id=company.id, email="one@example.com", password_hash="x"))
    await db_session.flush()

    db_session.add(User(company_id=company.id, email="two@example.com", password_hash="x"))
    with pytest.raises(IntegrityError, match="uq_users_company_id"):
        await db_session.flush()
    await db_session.rollback()


async def test_email_must_be_stored_lowercase(db_session: AsyncSession) -> None:
    company = await _company(db_session)
    db_session.add(User(company_id=company.id, email="Mixed@Example.com", password_hash="x"))

    with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.parametrize("country", ["pl", "P", "P1", ""])
async def test_country_must_be_two_uppercase_letters(
    db_session: AsyncSession, country: str
) -> None:
    db_session.add(Company(name="Acme", country=country))

    with pytest.raises(IntegrityError, match="ck_companies_country_iso_alpha2"):
        await db_session.flush()
    await db_session.rollback()


async def test_country_longer_than_two_letters_is_rejected(db_session: AsyncSession) -> None:
    db_session.add(Company(name="Acme", country="POL"))

    with pytest.raises(DataError):
        await db_session.flush()
    await db_session.rollback()


async def test_user_requires_an_existing_company(db_session: AsyncSession) -> None:
    db_session.add(User(company_id=uuid.uuid4(), email="x@example.com", password_hash="x"))

    with pytest.raises(IntegrityError, match="fk_users_company_id_companies"):
        await db_session.flush()
    await db_session.rollback()


async def test_attributes_stay_readable_after_commit(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        company = Company(name="Committed Ltd", country="LV")
        session.add(company)
        await session.commit()

        # expire_on_commit=False: no lazy refresh (which would fail under asyncio).
        assert company.name == "Committed Ltd"
        assert company.created_at is not None

    async with session_factory() as session:
        assert (await session.scalars(select(Company))).one().name == "Committed Ltd"
