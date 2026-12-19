import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import make_url, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.core.clock import utc_today
from app.core.db import Base
from app.core.settings import Settings
from app.main import create_app
from tests.helpers import EMAIL, PASSWORD, REGISTER, TODAY, TOKEN

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEST_URL = "postgresql+asyncpg://logistics:logistics@localhost:5432/logistics_test"


def alembic_config() -> Config:
    return Config(str(ROOT / "alembic.ini"), toml_file=str(ROOT / "pyproject.toml"))


def run_alembic(connection: Connection, action: str, revision: str) -> None:
    """Run an Alembic command over an existing connection (called through run_sync)."""
    config = alembic_config()
    config.attributes["connection"] = connection
    getattr(command, action)(config, revision)


@pytest.fixture(scope="session")
def test_database_url() -> str:
    return os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL)


@pytest.fixture
def settings(test_database_url: str) -> Settings:
    return Settings(
        database_url=test_database_url,
        jwt_secret="test-secret-test-secret-test-secret-0000",
    )


async def _create_database_if_missing(url: str) -> None:
    target = make_url(url)
    admin = create_async_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": target.database},
            )
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    finally:
        await admin.dispose()


@pytest_asyncio.fixture(scope="session")
async def engine(test_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Test database at the latest migration, rebuilt from scratch once per run."""
    await _create_database_if_missing(test_database_url)
    engine = create_async_engine(test_database_url)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(run_alembic, "upgrade", "head")
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Real commits are allowed; tables are emptied after each test."""
    yield async_sessionmaker(engine, expire_on_commit=False)
    tables = [t.name for t in Base.metadata.sorted_tables]
    if tables:
        names = ", ".join(f'"{name}"' for name in tables)
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture
async def db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def app(
    settings: Settings, session_factory: async_sessionmaker[AsyncSession]
) -> AsyncIterator[FastAPI]:
    """The real app on the test database (tables emptied after each test)."""
    app = create_app(settings)
    yield app
    await app.state.engine.dispose()


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """HTTP client for the real app."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
def fixed_today(app: FastAPI) -> None:
    """Pin the app's "today" to TODAY. Opt in per module with
    `pytestmark = pytest.mark.usefixtures("fixed_today")`."""
    app.dependency_overrides[utc_today] = lambda: TODAY


@pytest_asyncio.fixture
async def registered(client: AsyncClient) -> dict:
    """Register Acme with EMAIL and PASSWORD; return the registration response body."""
    response = await client.post(
        REGISTER,
        json={"company_name": "Acme", "country": "PL", "email": EMAIL, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def make_account(client: AsyncClient):
    """Register a company and return Authorization headers for its only user."""

    async def _make(name: str = "Acme", email: str = EMAIL) -> dict[str, str]:
        registered = await client.post(
            REGISTER,
            json={"company_name": name, "country": "PL", "email": email, "password": PASSWORD},
        )
        assert registered.status_code == 201, registered.text
        token = await client.post(TOKEN, json={"email": email, "password": PASSWORD})
        return {"Authorization": f"Bearer {token.json()['access_token']}"}

    return _make


# Three companies for marketplace tests: a listing owner and two competing carriers.
@pytest_asyncio.fixture
async def owner(make_account) -> dict[str, str]:
    return await make_account("Owner Ltd", "owner@owner.example")


@pytest_asyncio.fixture
async def carrier(make_account) -> dict[str, str]:
    return await make_account("Carrier Ltd", "dispatch@carrier.example")


@pytest_asyncio.fixture
async def rival(make_account) -> dict[str, str]:
    return await make_account("Rival Ltd", "ops@rival.example")
