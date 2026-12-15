from httpx import ASGITransport, AsyncClient

from app.core.settings import Settings
from app.main import create_app


async def test_health_returns_ok(settings: Settings) -> None:
    transport = ASGITransport(app=create_app(settings))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
