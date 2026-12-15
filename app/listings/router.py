import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.accounts.dependencies import CurrentIdentityDep
from app.core.clock import TodayDep
from app.core.session import SessionDep
from app.listings import service
from app.listings.schemas import (
    ListingCreate,
    ListingOut,
    ListingPage,
    ListingSearchParams,
    ListingUpdate,
)

router = APIRouter(prefix="/listings", tags=["listings"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_listing(
    data: ListingCreate, identity: CurrentIdentityDep, session: SessionDep, today: TodayDep
) -> ListingOut:
    listing = await service.create_listing(
        session, company_id=identity.company.id, data=data, today=today
    )
    return ListingOut.from_model(listing)


@router.get("")
async def search_listings(
    params: Annotated[ListingSearchParams, Query()],
    identity: CurrentIdentityDep,
    session: SessionDep,
    today: TodayDep,
) -> ListingPage:
    listings, next_cursor = await service.search_listings(session, today=today, params=params)
    return ListingPage(
        items=[ListingOut.from_model(listing) for listing in listings], next_cursor=next_cursor
    )


@router.get("/{listing_id}")
async def read_listing(
    listing_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> ListingOut:
    listing = await service.get_listing(
        session, listing_id=listing_id, company_id=identity.company.id
    )
    return ListingOut.from_model(listing)


@router.patch("/{listing_id}")
async def edit_listing(
    listing_id: uuid.UUID,
    data: ListingUpdate,
    identity: CurrentIdentityDep,
    session: SessionDep,
    today: TodayDep,
) -> ListingOut:
    listing = await service.update_listing(
        session, listing_id=listing_id, company_id=identity.company.id, data=data, today=today
    )
    return ListingOut.from_model(listing)


@router.post("/{listing_id}/cancel")
async def cancel_listing(
    listing_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> ListingOut:
    listing = await service.cancel_listing(
        session, listing_id=listing_id, company_id=identity.company.id
    )
    return ListingOut.from_model(listing)
