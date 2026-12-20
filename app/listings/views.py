"""Response bodies for listings, with the owner's company embedded (design decision 14)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.service import company_summaries
from app.listings.models import Listing
from app.listings.schemas import ListingOut


async def listing_views(session: AsyncSession, listings: list[Listing]) -> list[ListingOut]:
    companies = await company_summaries(session, (listing.company_id for listing in listings))
    return [ListingOut.from_model(listing, companies[listing.company_id]) for listing in listings]


async def listing_view(session: AsyncSession, listing: Listing) -> ListingOut:
    return (await listing_views(session, [listing]))[0]
