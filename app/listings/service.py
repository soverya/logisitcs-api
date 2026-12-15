import uuid
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.listings.models import Listing, ListingStatus
from app.listings.schemas import ListingCreate, ListingFields, ListingOut, ListingUpdate

# The listing lifecycle from the listings spec. Anything not listed is illegal.
_ALLOWED_TRANSITIONS: dict[ListingStatus, frozenset[ListingStatus]] = {
    ListingStatus.OPEN: frozenset({ListingStatus.BOOKED, ListingStatus.CANCELLED}),
    ListingStatus.BOOKED: frozenset({ListingStatus.OPEN, ListingStatus.COMPLETED}),
    ListingStatus.COMPLETED: frozenset(),
    ListingStatus.CANCELLED: frozenset(),
}


def transition_status(listing: Listing, target: ListingStatus) -> None:
    """Move a listing to `target`, or raise Conflict and leave it unchanged.

    This is the only code that writes `listing.status` after creation. It does
    not commit; the calling service owns the transaction.
    """
    current = ListingStatus(listing.status)
    if target not in _ALLOWED_TRANSITIONS[current]:
        raise Conflict(
            f"A listing cannot move from {current.value} to {target.value}.",
            code="illegal_status_transition",
        )
    listing.status = target.value


def _pickup_in_past(field: str) -> ValidationFailed:
    return ValidationFailed(
        "Request validation failed.",
        details=[
            {
                "field": field,
                "location": "body",
                "message": f"{field} must not be before today (UTC)",
            }
        ],
    )


def _columns(data: ListingFields) -> dict[str, Any]:
    """Column values for the fields shared by create and edit."""
    return {
        "kind": data.kind.value,
        "load_type": data.load_type.value,
        "origin_city": data.origin.city,
        "origin_country": data.origin.country,
        "destination_city": data.destination.city,
        "destination_country": data.destination.country,
        "weight_kg": data.weight_kg,
        "volume_m3": data.volume_m3,
        "pallets": data.pallets,
        "loading_meters": data.loading_meters,
        "price_minor": data.price_minor,
        "currency": data.currency,
        "pickup_from": data.pickup_from,
        "pickup_to": data.pickup_to,
    }


async def create_listing(
    session: AsyncSession, *, company_id: uuid.UUID, data: ListingCreate, today: date
) -> Listing:
    if data.pickup_to < today:
        raise _pickup_in_past("pickup_to")
    listing = Listing(company_id=company_id, status=ListingStatus.OPEN.value, **_columns(data))
    session.add(listing)
    await session.commit()
    # Re-read so numeric columns come back as the database stores them (13.6 -> 13.60).
    await session.refresh(listing)
    return listing


async def get_listing(
    session: AsyncSession, *, listing_id: uuid.UUID, company_id: uuid.UUID
) -> Listing:
    """An OPEN listing is visible to everyone; any other listing only to its owner.

    Hidden listings are reported as not found so their existence is not leaked.
    TODO(task 5.2): also show a non-open listing to the company that booked it.
    """
    listing = await session.get(Listing, listing_id)
    if listing is None or (
        listing.status != ListingStatus.OPEN.value and listing.company_id != company_id
    ):
        raise NotFound("Listing not found.")
    return listing


async def _get_owned_listing_for_update(
    session: AsyncSession, *, listing_id: uuid.UUID, company_id: uuid.UUID
) -> Listing:
    """Lock the owner's listing row so a concurrent booking cannot slip in mid-change."""
    listing = (
        await session.execute(
            select(Listing)
            .where(Listing.id == listing_id, Listing.company_id == company_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if listing is None:
        raise NotFound("Listing not found.")
    return listing


async def update_listing(
    session: AsyncSession,
    *,
    listing_id: uuid.UUID,
    company_id: uuid.UUID,
    data: ListingUpdate,
    today: date,
) -> Listing:
    listing = await _get_owned_listing_for_update(
        session, listing_id=listing_id, company_id=company_id
    )
    if listing.status != ListingStatus.OPEN.value:
        raise Conflict(
            "Only an OPEN listing can be edited.",
            code="listing_not_open",
        )

    changes = data.model_dump(exclude_unset=True)
    current = ListingOut.from_model(listing).model_dump(include=set(ListingFields.model_fields))
    try:
        merged = ListingFields.model_validate(current | changes)
    except ValidationError as exc:
        raise ValidationFailed(
            "Request validation failed.",
            details=[
                {
                    "field": ".".join(str(part) for part in err["loc"]),
                    "location": "body",
                    "message": err["msg"],
                }
                for err in exc.errors()
            ],
        ) from None
    # Only reject a past window when the edit touches it, so the price of a listing whose
    # window has since passed can still be corrected.
    if {"pickup_from", "pickup_to"} & changes.keys() and merged.pickup_to < today:
        raise _pickup_in_past("pickup_to")

    for column, value in _columns(merged).items():
        setattr(listing, column, value)
    await session.commit()
    await session.refresh(listing)
    return listing


async def cancel_listing(
    session: AsyncSession, *, listing_id: uuid.UUID, company_id: uuid.UUID
) -> Listing:
    listing = await _get_owned_listing_for_update(
        session, listing_id=listing_id, company_id=company_id
    )
    transition_status(listing, ListingStatus.CANCELLED)
    await session.commit()
    await session.refresh(listing)
    return listing


# Fixed until cursor pagination (task 4.3) makes the page size a request parameter.
_SEARCH_LIMIT = 20


async def search_listings(session: AsyncSession, *, today: date) -> list[Listing]:
    """Listings a company could book now: OPEN, and not past the last pickup day (UTC)."""
    query = (
        select(Listing)
        .where(Listing.status == ListingStatus.OPEN.value, Listing.pickup_to >= today)
        .order_by(Listing.pickup_from, Listing.id)
        .limit(_SEARCH_LIMIT)
    )
    return list((await session.scalars(query)).all())
