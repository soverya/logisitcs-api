from datetime import UTC, date, datetime, timedelta

from httpx import ASGITransport, AsyncClient

from app.core.clock import TodayDep, utc_today
from app.core.settings import Settings
from app.main import create_app


def test_utc_today_is_the_current_utc_date() -> None:
    before = datetime.now(UTC).date()
    today = utc_today()
    after = datetime.now(UTC).date()

    assert before <= today <= after
    assert today - before <= timedelta(days=1)


async def test_clock_can_be_overridden(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/_today")
    async def today_probe(today: TodayDep) -> dict[str, str]:
        return {"today": today.isoformat()}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        app.dependency_overrides[utc_today] = lambda: date(2030, 1, 31)
        overridden = await client.get("/_today")
        app.dependency_overrides.clear()
        real = await client.get("/_today")

    await app.state.engine.dispose()
    assert overridden.json() == {"today": "2030-01-31"}
    assert real.json() != {"today": "2030-01-31"}
