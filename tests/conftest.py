import pytest

from app.core.settings import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql+asyncpg://logistics:logistics@localhost:5432/logistics_test",
        jwt_secret="test-secret-test-secret-test-secret-0000",
    )
