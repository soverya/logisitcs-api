import uuid

from fastapi import APIRouter, status

from app.accounts.dependencies import CurrentIdentityDep
from app.bookings.schemas import BookingOut
from app.core.clock import TodayDep
from app.core.session import SessionDep
from app.listings.schemas import ListingOut
from app.offers import service
from app.offers.models import OfferStatus
from app.offers.schemas import OfferCreate, OfferList, OfferOut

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


@router.get("/listings/{listing_id}/offers")
async def list_listing_offers(
    listing_id: uuid.UUID,
    identity: CurrentIdentityDep,
    session: SessionDep,
    status: OfferStatus | None = None,
) -> OfferList:
    """Offers on one of your company's listings, newest first."""
    offers = await service.list_listing_offers(
        session, listing_id=listing_id, company_id=identity.company.id, status=status
    )
    return OfferList.from_models(offers)


@router.get("/offers")
async def list_my_offers(
    identity: CurrentIdentityDep, session: SessionDep, status: OfferStatus | None = None
) -> OfferList:
    """Offers your company has made, newest first."""
    offers = await service.list_company_offers(
        session, company_id=identity.company.id, status=status
    )
    return OfferList.from_models(offers)


@router.get("/offers/{offer_id}")
async def read_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> OfferOut:
    offer = await service.get_offer(session, offer_id=offer_id, company_id=identity.company.id)
    return OfferOut.from_model(offer)


@router.post("/offers/{offer_id}/accept", status_code=status.HTTP_201_CREATED)
async def accept_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep, today: TodayDep
) -> BookingOut:
    """Accept a PENDING offer on your OPEN listing; returns the booking it creates."""
    booking = await service.accept_offer(
        session, offer_id=offer_id, company_id=identity.company.id, today=today
    )
    return BookingOut.from_model(booking)


@router.post("/listings/{listing_id}/cancel", tags=["listings"])
async def cancel_listing(
    listing_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> ListingOut:
    """Cancel your OPEN listing; its PENDING offers become REJECTED."""
    listing = await service.cancel_listing(
        session, listing_id=listing_id, company_id=identity.company.id
    )
    return ListingOut.from_model(listing)
