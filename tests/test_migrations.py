import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.conftest import alembic_config, run_alembic


async def test_async_query_runs(engine: AsyncEngine, db_session: AsyncSession) -> None:
    assert await db_session.scalar(text("SELECT 1")) == 1


HEAD = ScriptDirectory.from_config(alembic_config()).get_current_head()


async def _versions(engine: AsyncEngine) -> list[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT version_num FROM alembic_version"))
        return [row[0] for row in rows]


async def test_migration_applies_and_rolls_back(engine: AsyncEngine) -> None:
    assert await _versions(engine) == [HEAD]

    try:
        async with engine.begin() as conn:
            await conn.run_sync(run_alembic, "downgrade", "base")
        assert await _versions(engine) == []
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(run_alembic, "upgrade", "head")

    assert await _versions(engine) == [HEAD]


@pytest.mark.parametrize("action", ["upgrade", "downgrade"])
async def test_unknown_revision_fails(engine: AsyncEngine, action: str) -> None:
    with pytest.raises(Exception, match="nonexistent"):
        async with engine.begin() as conn:
            await conn.run_sync(run_alembic, action, "nonexistent")
