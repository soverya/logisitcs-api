import uuid
from datetime import datetime

from pydantic import BaseModel

from app.bookings.models import Booking, BookingStatus


class BookingOut(BaseModel):
    id: uuid.UUID
    listing_id: uuid.UUID
    offer_id: uuid.UUID
    booker_company_id: uuid.UUID
    status: BookingStatus
    price_minor: int
    currency: str
    created_at: datetime

    @classmethod
    def from_model(cls, booking: Booking) -> "BookingOut":
        return cls(
            id=booking.id,
            listing_id=booking.listing_id,
            offer_id=booking.offer_id,
            booker_company_id=booking.booker_company_id,
            status=BookingStatus(booking.status),
            price_minor=booking.price_minor,
            currency=booking.currency,
            created_at=booking.created_at,
        )


class BookingList(BaseModel):
    items: list[BookingOut]
