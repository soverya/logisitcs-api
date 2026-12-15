from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.session import SessionDep
from app.core.settings import Settings
from app.main import create_app


async def test_each_request_gets_its_own_session_and_closes_it(
    engine: AsyncEngine, settings: Settings
) -> None:
    app = create_app(settings)
    seen: list[AsyncSession] = []

    @app.get("/_probe")
    async def probe(session: SessionDep) -> dict[str, int]:
        seen.append(session)
        value = await session.scalar(text("SELECT 1"))  # checks a connection out of the pool
        assert session.in_transaction()
        return {"value": value}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await client.get("/_probe")
            second = await client.get("/_probe")

        assert first.json() == second.json() == {"value": 1}
        assert len(seen) == 2
        assert seen[0] is not seen[1]
        for session in seen:
            assert not session.in_transaction()  # closed: nothing left open
        assert app.state.engine.pool.checkedout() == 0  # connections returned to the pool
    finally:
        await app.state.engine.dispose()

