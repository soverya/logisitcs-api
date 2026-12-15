from fastapi import APIRouter, status

from app.accounts.dependencies import CurrentIdentityDep
from app.core.clock import TodayDep
from app.core.session import SessionDep
from app.listings import service
from app.listings.schemas import ListingCreate, ListingOut

router = APIRouter(prefix="/listings", tags=["listings"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_listing(
    data: ListingCreate, identity: CurrentIdentityDep, session: SessionDep, today: TodayDep
) -> ListingOut:
    listing = await service.create_listing(
        session, company_id=identity.company.id, data=data, today=today
    )
    return ListingOut.from_model(listing)
