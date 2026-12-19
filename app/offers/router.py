import uuid

from fastapi import APIRouter, status

from app.accounts.dependencies import CurrentIdentityDep
from app.core.clock import TodayDep
from app.core.session import SessionDep
from app.offers import service
from app.offers.schemas import OfferCreate, OfferOut

router = APIRouter(tags=["offers"])


@router.post("/listings/{listing_id}/offers", status_code=status.HTTP_201_CREATED)
async def make_offer(
    listing_id: uuid.UUID,
    data: OfferCreate,
    identity: CurrentIdentityDep,
    session: SessionDep,
    today: TodayDep,
) -> OfferOut:
    offer = await service.make_offer(
        session, listing_id=listing_id, company_id=identity.company.id, data=data, today=today
    )
    return OfferOut.from_model(offer)


@router.post("/offers/{offer_id}/withdraw")
async def withdraw_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> OfferOut:
    offer = await service.withdraw_offer(session, offer_id=offer_id, company_id=identity.company.id)
    return OfferOut.from_model(offer)


@router.post("/offers/{offer_id}/decline")
async def decline_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> OfferOut:
    offer = await service.decline_offer(session, offer_id=offer_id, company_id=identity.company.id)
    return OfferOut.from_model(offer)
