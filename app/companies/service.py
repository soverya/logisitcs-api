import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import Company
from app.core.summaries import CompanySummary


async def company_summaries(
    session: AsyncSession, company_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, CompanySummary]:
    """Summaries for every id, in one query however many rows a page has."""
    ids = set(company_ids)
    if not ids:
        return {}
    rows = await session.execute(
        select(Company.id, Company.name, Company.country).where(Company.id.in_(ids))
    )
    return {row.id: CompanySummary(id=row.id, name=row.name, country=row.country) for row in rows}
