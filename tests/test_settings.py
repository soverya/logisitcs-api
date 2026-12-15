import pytest

from app.core.settings import SettingsError, load_settings
from app.main import create_app

GOOD_URL = "postgresql+asyncpg://u:p@localhost:5432/db"
GOOD_SECRET = "x" * 32


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir("/")  # no .env file is picked up
    for name in ("DATABASE_URL", "JWT_SECRET", "ACCESS_TOKEN_MINUTES"):
        monkeypatch.delenv(name, raising=False)


def test_missing_settings_fail_fast_with_names(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(SettingsError) as exc:
        create_app()

    message = str(exc.value)
    assert "DATABASE_URL" in message
    assert "JWT_SECRET" in message


def test_database_url_must_use_asyncpg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("JWT_SECRET", GOOD_SECRET)

    with pytest.raises(SettingsError, match="postgresql\\+asyncpg"):
        load_settings()


def test_short_jwt_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", GOOD_URL)
    monkeypatch.setenv("JWT_SECRET", "short")

    with pytest.raises(SettingsError, match="JWT_SECRET"):
        load_settings()


def test_valid_settings_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", GOOD_URL)
    monkeypatch.setenv("JWT_SECRET", GOOD_SECRET)

    settings = load_settings()

    assert settings.database_url == GOOD_URL
    assert settings.access_token_minutes == 30
