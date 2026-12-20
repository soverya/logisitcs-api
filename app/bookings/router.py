import uuid

from fastapi import APIRouter

from app.accounts.dependencies import CurrentIdentityDep
from app.bookings import service
from app.bookings.models import BookingStatus
from app.bookings.schemas import BookingList, BookingOut
from app.bookings.views import booking_view, booking_views
from app.core.errors import error_responses
from app.core.session import SessionDep

router = APIRouter(prefix="/bookings", tags=["bookings"], responses=error_responses(401, 422))


@router.get("")
async def list_my_bookings(
    identity: CurrentIdentityDep, session: SessionDep, status: BookingStatus | None = None
) -> BookingList:
    """Bookings your company made or that are on your company's listings, newest first."""
    bookings = await service.list_company_bookings(
        session, company_id=identity.company.id, status=status
    )
    return BookingList(items=await booking_views(session, bookings))


@router.post("/{booking_id}/cancel", responses=error_responses(404, 409))
async def cancel_booking(
    booking_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> BookingOut:
    """Cancel an ACTIVE booking you are party to; the listing returns to OPEN."""
    booking = await service.cancel_booking(
        session, booking_id=booking_id, company_id=identity.company.id
    )
    return await booking_view(session, booking)


@router.post("/{booking_id}/complete", responses=error_responses(403, 404, 409))
async def complete_booking(
    booking_id: uuid.UUID, identity: CurrentIdentityDep, session: SessionDep
) -> BookingOut:
    """Mark an ACTIVE booking on your listing completed."""
    booking = await service.complete_booking(
        session, booking_id=booking_id, company_id=identity.company.id
    )
    return await booking_view(session, booking)
