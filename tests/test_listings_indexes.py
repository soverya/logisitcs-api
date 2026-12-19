"""The common search paths use an index on a realistically sized table."""

from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.accounts.models import Company
from app.listings import service
from app.listings.schemas import ListingSearchParams
from tests.helpers import TODAY

ROWS = 20_000

# 10 origin countries x 10 destination countries; PL -> LV is 1% of rows. One row in seven
# is booked, and pickup dates spread over a year.
SEED = text(
    """
    INSERT INTO listings (
        company_id, kind, load_type, status, origin_city, origin_country,
        destination_city, destination_country, weight_kg, price_minor, currency,
        pickup_from, pickup_to
    )
    SELECT
        :company_id, 'CARGO', 'LTL',
        CASE WHEN g % 7 = 0 THEN 'BOOKED' ELSE 'OPEN' END,
        'Origin', (ARRAY['PL','DE','LT','LV','EE','FI','SE','NO','CZ','SK'])[1 + g % 10],
        'Destination',
        (ARRAY['LV','EE','LT','PL','DE','FI','SE','NO','CZ','SK'])[1 + (g / 10) % 10],
        1000 + g % 500, 10000 + g, 'EUR',
        DATE '2026-12-15' + (g % 365), DATE '2026-12-17' + (g % 365)
    FROM generate_series(1, :rows) AS g
    """
)


@pytest.fixture
async def seeded(engine: AsyncEngine, db_session: AsyncSession) -> None:
    company = Company(name="Seed Freight", country="PL")
    db_session.add(company)
    await db_session.flush()
    await db_session.execute(SEED, {"company_id": company.id, "rows": ROWS})
    await db_session.commit()
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("ANALYZE listings"))


def plan_nodes(node: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = [node]
    for child in node.get("Plans", []):
        nodes += plan_nodes(child)
    return nodes


async def explain_search(
    engine: AsyncEngine, session: AsyncSession, **params: Any
) -> list[dict[str, Any]]:
    """EXPLAIN the statement that `search_listings` really runs, with its real parameters."""
    captured: list[tuple[str, Any]] = []

    def capture(conn, cursor, statement, parameters, *_) -> None:
        captured.append((statement, parameters))

    event.listen(engine.sync_engine, "before_cursor_execute", capture)
    try:
        await service.search_listings(session, today=TODAY, params=ListingSearchParams(**params))
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", capture)

    ((statement, parameters),) = [c for c in captured if "FROM listings" in c[0]]
    async with engine.connect() as conn:
        result = await conn.exec_driver_sql(f"EXPLAIN (FORMAT JSON) {statement}", parameters)
        (plan,) = result.scalar_one()
    return plan_nodes(plan["Plan"])


def index_names(nodes: list[dict[str, Any]]) -> set[str]:
    return {n["Index Name"] for n in nodes if "Index Name" in n}


@pytest.mark.usefixtures("seeded")
async def test_default_route_search_uses_the_route_index(engine, db_session) -> None:
    nodes = await explain_search(engine, db_session, origin_country="PL", destination_country="LV")

    assert "ix_listings_open_route" in index_names(nodes)
    assert not [n for n in nodes if n["Node Type"] == "Seq Scan"]


@pytest.mark.usefixtures("seeded")
async def test_default_search_without_filters_uses_the_pickup_index(engine, db_session) -> None:
    nodes = await explain_search(engine, db_session)

    assert "ix_listings_open_pickup" in index_names(nodes)
    assert not [n for n in nodes if n["Node Type"] == "Seq Scan"]
    assert not [n for n in nodes if n["Node Type"] == "Sort"], "the index should give the order"
