import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed
from app.listings.models import Listing, ListingStatus
from app.listings.schemas import ListingCreate


async def create_listing(
    session: AsyncSession, *, company_id: uuid.UUID, data: ListingCreate, today: date
) -> Listing:
    if data.pickup_to < today:
        raise ValidationFailed(
            "Request validation failed.",
            details=[
                {
                    "field": "pickup_to",
                    "location": "body",
                    "message": "pickup_to must not be before today (UTC)",
                }
            ],
        )
    listing = Listing(
        company_id=company_id,
        kind=data.kind.value,
        load_type=data.load_type.value,
        status=ListingStatus.OPEN.value,
        origin_city=data.origin.city,
        origin_country=data.origin.country,
        destination_city=data.destination.city,
        destination_country=data.destination.country,
        weight_kg=data.weight_kg,
        volume_m3=data.volume_m3,
        pallets=data.pallets,
        loading_meters=data.loading_meters,
        price_minor=data.price_minor,
        currency=data.currency,
        pickup_from=data.pickup_from,
        pickup_to=data.pickup_to,
    )
    session.add(listing)
    await session.commit()
    # Re-read so numeric columns come back as the database stores them (13.6 -> 13.60).
    await session.refresh(listing)
    return listing
