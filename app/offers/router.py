import uuid

from fastapi import APIRouter, status

from app.accounts.dependencies import CurrentIdentityDep
from app.bookings.schemas import BookingOut
from app.bookings.views import booking_view
from app.core.clock import TodayDep
from app.core.errors import error_responses
from app.core.session import SessionDep
from app.listings.schemas import ListingOut
from app.listings.views import listing_view
from app.offers import service
from app.offers.models import OfferStatus
from app.offers.schemas import OfferCreate, OfferList, OfferOut
from app.offers.views import offer_list, offer_view

router = APIRouter(tags=["offers"], responses=error_responses(401, 422))


@router.post(
    "/listings/{listing_id}/offers",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 409),
)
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
    return await offer_view(session, offer)


@router.post("/offers/{offer_id}/withdraw", responses=error_responses(403, 404, 409))
async def withdraw_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> OfferOut:
    offer = await service.withdraw_offer(session, offer_id=offer_id, company_id=identity.company.id)
    return await offer_view(session, offer)


@router.post("/offers/{offer_id}/decline", responses=error_responses(403, 404, 409))
async def decline_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> OfferOut:
    offer = await service.decline_offer(session, offer_id=offer_id, company_id=identity.company.id)
    return await offer_view(session, offer)


@router.get("/listings/{listing_id}/offers", responses=error_responses(404))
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
    return await offer_list(session, offers)


@router.get("/offers")
async def list_my_offers(
    identity: CurrentIdentityDep, session: SessionDep, status: OfferStatus | None = None
) -> OfferList:
    """Offers your company has made, newest first."""
    offers = await service.list_company_offers(
        session, company_id=identity.company.id, status=status
    )
    return await offer_list(session, offers)


@router.get("/offers/{offer_id}", responses=error_responses(404))
async def read_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> OfferOut:
    offer = await service.get_offer(session, offer_id=offer_id, company_id=identity.company.id)
    return await offer_view(session, offer)


@router.post(
    "/offers/{offer_id}/accept",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(403, 404, 409),
)
async def accept_offer(
    offer_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep, today: TodayDep
) -> BookingOut:
    """Accept a PENDING offer on your OPEN listing; returns the booking it creates."""
    booking = await service.accept_offer(
        session, offer_id=offer_id, company_id=identity.company.id, today=today
    )
    return await booking_view(session, booking)


@router.post(
    "/listings/{listing_id}/cancel", tags=["listings"], responses=error_responses(404, 409)
)
async def cancel_listing(
    listing_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> ListingOut:
    """Cancel your OPEN listing; its PENDING offers become REJECTED."""
    listing = await service.cancel_listing(
        session, listing_id=listing_id, company_id=identity.company.id
    )
    return await listing_view(session, listing)
