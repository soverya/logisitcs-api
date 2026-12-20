import uuid
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import ColumnElement, func, literal, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings.models import Booking, BookingStatus
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.listings.cursor import Cursor, InvalidCursor, decode_cursor, encode_cursor
from app.listings.models import Listing, ListingStatus
from app.listings.schemas import (
    MAX_PRICE_MINOR,
    ListingCreate,
    ListingFields,
    ListingSearchParams,
    ListingUpdate,
    OwnListingsParams,
    SortDirection,
    SortField,
    listing_fields,
)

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


async def move_listing(
    session: AsyncSession, *, listing_id: uuid.UUID, target: ListingStatus
) -> None:
    """Lock the listing row (SELECT ... FOR UPDATE) and move it to `target`, or raise Conflict.
    For callers that already checked who may act on the listing. It does not commit."""
    listing = (
        await session.execute(
            select(Listing)
            .where(Listing.id == listing_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    transition_status(listing, target)


async def claim_for_booking(session: AsyncSession, *, listing_id: uuid.UUID, today: date) -> None:
    """Move a listing from OPEN to BOOKED if it is still bookable, or raise Conflict.

    One conditional UPDATE (design decision 4): its row lock makes concurrent accepts queue,
    and each re-checks `status = 'OPEN'` after the one before it commits, so only one wins.
    It also waits for make-offer's FOR SHARE lock, so an offer being made is committed and
    visible before the caller rejects the remaining PENDING offers. It does not commit.
    """
    claimed = await session.scalar(
        update(Listing)
        .where(
            Listing.id == listing_id,
            Listing.status == ListingStatus.OPEN.value,
            Listing.pickup_to >= today,
        )
        .values(status=ListingStatus.BOOKED.value)
        .returning(Listing.id)
    )
    if claimed is not None:
        return
    status = await session.scalar(select(Listing.status).where(Listing.id == listing_id))
    if status != ListingStatus.OPEN.value:
        raise Conflict("Only an OPEN listing can be booked.", code="listing_not_open")
    raise Conflict("The listing's pickup window has passed.", code="listing_expired")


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
    """An OPEN listing is visible to everyone; any other listing only to its owner and to
    the company holding (or that completed) the booking on it.

    Hidden listings are reported as not found so their existence is not leaked. Checking the
    booking table here is the one allowed dependency from listings on bookings (design
    decision 2).
    """
    listing = await session.get(Listing, listing_id)
    if listing is None:
        raise NotFound("Listing not found.")
    if listing.status == ListingStatus.OPEN.value or listing.company_id == company_id:
        return listing
    booked_by_caller = await session.scalar(
        select(Booking.id)
        .where(
            Booking.listing_id == listing_id,
            Booking.booker_company_id == company_id,
            # A cancelled booking ends the company's part in the deal; a later booking by
            # another company must stay hidden from it.
            Booking.status != BookingStatus.CANCELLED.value,
        )
        .limit(1)
    )
    if booked_by_caller is None:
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
    current = ListingFields(**listing_fields(listing)).model_dump()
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
    """Lock the owner's listing and move it to CANCELLED. It does not commit: the caller
    rejects the listing's PENDING offers in the same transaction (offers.service)."""
    listing = await _get_owned_listing_for_update(
        session, listing_id=listing_id, company_id=company_id
    )
    transition_status(listing, ListingStatus.CANCELLED)
    return listing


def _invalid_cursor() -> ValidationFailed:
    return ValidationFailed(
        "Request validation failed.",
        details=[
            {
                "field": "cursor",
                "location": "query",
                "message": "Invalid cursor for this sort order; start again from the first page.",
            }
        ],
    )


def _unpriced_key(direction: SortDirection) -> int:
    """The price a listing without an asking price sorts as, so it comes last either way:
    above every allowed price when ascending, below every allowed price (all are > 0) when
    descending. A real value instead of NULL keeps the (key, id) cursor comparison exact;
    a comparison with NULL is never true and would silently drop rows."""
    return MAX_PRICE_MINOR + 1 if direction is SortDirection.ASC else 0


def _sort_expression(params: ListingSearchParams) -> ColumnElement[Any]:
    column = getattr(Listing, params.sort.value)
    if params.sort is SortField.PRICE_MINOR:
        return func.coalesce(column, _unpriced_key(params.direction))
    return column


async def search_listings(
    session: AsyncSession, *, today: date, params: ListingSearchParams
) -> tuple[list[Listing], str | None]:
    """One page of listings a company could book now: OPEN, and not past the last pickup
    day (UTC), narrowed by the filters in `params`.

    Pages are ordered by (sort key, id) in the chosen direction and the cursor holds the last
    row's key and id, so listings that share a sort value are never skipped or repeated.
    Returns the page and the cursor for the next one, or None on the last page.
    """
    query = select(Listing).where(
        Listing.status == ListingStatus.OPEN.value, Listing.pickup_to >= today
    )
    # Country codes are stored upper-case and normalised by the schema; cities compare
    # case-insensitively.
    if params.origin_country is not None:
        query = query.where(Listing.origin_country == params.origin_country)
    if params.destination_country is not None:
        query = query.where(Listing.destination_country == params.destination_country)
    if params.origin_city is not None:
        query = query.where(func.lower(Listing.origin_city) == params.origin_city.lower())
    if params.destination_city is not None:
        query = query.where(func.lower(Listing.destination_city) == params.destination_city.lower())
    if params.kind is not None:
        query = query.where(Listing.kind == params.kind.value)
    if params.load_type is not None:
        query = query.where(Listing.load_type == params.load_type.value)
    if params.max_price_minor is not None:
        # NULL <= x is not true, so listings without an asking price are left out.
        query = query.where(Listing.price_minor <= params.max_price_minor)
    if params.min_weight_kg is not None:
        query = query.where(Listing.weight_kg >= params.min_weight_kg)
    if params.max_weight_kg is not None:
        query = query.where(Listing.weight_kg <= params.max_weight_kg)
    # Two inclusive date ranges overlap when each starts on or before the other ends.
    if params.date_to is not None:
        query = query.where(Listing.pickup_from <= params.date_to)
    if params.date_from is not None:
        query = query.where(Listing.pickup_to >= params.date_from)

    sort_column = _sort_expression(params)
    descending = params.direction is SortDirection.DESC
    if params.cursor is not None:
        try:
            after = decode_cursor(params.cursor)
        except InvalidCursor:
            raise _invalid_cursor() from None
        if (after.sort, after.direction) != (params.sort, params.direction):
            raise _invalid_cursor()
        position = tuple_(sort_column, Listing.id)
        after_key = tuple_(literal(after.key, sort_column.type), literal(after.id, Listing.id.type))
        query = query.where(position < after_key if descending else position > after_key)
    order = (sort_column.desc(), Listing.id.desc()) if descending else (sort_column, Listing.id)
    # One extra row tells us whether another page exists.
    rows = list((await session.scalars(query.order_by(*order).limit(params.limit + 1))).all())
    page = rows[: params.limit]
    next_cursor = None
    if len(rows) > params.limit:
        last = page[-1]
        key = getattr(last, params.sort.value)
        if key is None:  # only an unpriced listing in a price sort; use what the DB sorted on
            key = _unpriced_key(params.direction)
        next_cursor = encode_cursor(
            Cursor(
                sort=params.sort,
                direction=params.direction,
                key=key,
                id=last.id,
            )
        )
    return page, next_cursor


async def list_own_listings(
    session: AsyncSession, *, company_id: uuid.UUID, params: OwnListingsParams
) -> tuple[list[Listing], str | None]:
    """One page of the company's own listings in every status (including OPEN listings past
    their pickup window), newest first. Ordered by (created_at, id) descending with the same
    opaque cursor as search (design decision 7)."""
    query = select(Listing).where(Listing.company_id == company_id)
    if params.status:
        query = query.where(Listing.status.in_([status.value for status in params.status]))
    if params.cursor is not None:
        try:
            after = decode_cursor(params.cursor)
        except InvalidCursor:
            raise _invalid_cursor() from None
        if (after.sort, after.direction) != (SortField.CREATED_AT, SortDirection.DESC):
            raise _invalid_cursor()
        after_key = tuple_(
            literal(after.key, Listing.created_at.type), literal(after.id, Listing.id.type)
        )
        query = query.where(tuple_(Listing.created_at, Listing.id) < after_key)
    query = query.order_by(Listing.created_at.desc(), Listing.id.desc()).limit(params.limit + 1)
    rows = list((await session.scalars(query)).all())
    page = rows[: params.limit]
    next_cursor = None
    if len(rows) > params.limit:
        last = page[-1]
        next_cursor = encode_cursor(
            Cursor(
                sort=SortField.CREATED_AT,
                direction=SortDirection.DESC,
                key=last.created_at,
                id=last.id,
            )
        )
    return page, next_cursor
