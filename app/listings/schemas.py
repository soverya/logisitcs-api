import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)

from app.core.summaries import CompanySummary
from app.listings.models import Listing, ListingKind, ListingStatus, LoadType

CountryCode = Annotated[
    str,
    # Upper-casing must happen before the pattern check, which pydantic applies first.
    BeforeValidator(lambda v: v.strip().upper() if isinstance(v, str) else v),
    StringConstraints(pattern=r"^[A-Z]{2}$"),
]
CityName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]

# Upper bounds keep values inside the column types, so oversized input is a
# validation error instead of a database error.
MAX_WEIGHT_KG = 1_000_000
MAX_PALLETS = 10_000
MAX_PRICE_MINOR = 10**12


class Location(BaseModel):
    city: CityName
    country: CountryCode


class ListingFields(BaseModel):
    """Fields shared by create and response. Edit schemas never include `status`."""

    kind: ListingKind
    load_type: LoadType
    origin: Location
    destination: Location
    weight_kg: int = Field(gt=0, le=MAX_WEIGHT_KG)
    volume_m3: Decimal | None = Field(default=None, gt=0, max_digits=8, decimal_places=2)
    pallets: int | None = Field(default=None, gt=0, le=MAX_PALLETS)
    loading_meters: Decimal | None = Field(default=None, gt=0, max_digits=5, decimal_places=2)
    price_minor: int | None = Field(
        default=None,
        gt=0,
        le=MAX_PRICE_MINOR,
        description="Asking price in euro cents. Null means no asking price.",
    )
    currency: Literal["EUR"] = "EUR"
    pickup_from: date
    pickup_to: date

    @field_validator("destination")
    @classmethod
    def _route_endpoints_differ(cls, destination: Location, info: ValidationInfo) -> Location:
        origin = info.data.get("origin")
        if (
            origin is not None
            and origin.country == destination.country
            and origin.city.casefold() == destination.city.casefold()
        ):
            raise ValueError("Destination must differ from origin")
        return destination

    @field_validator("pickup_to")
    @classmethod
    def _window_is_ordered(cls, pickup_to: date, info: ValidationInfo) -> date:
        pickup_from = info.data.get("pickup_from")
        if pickup_from is not None and pickup_to < pickup_from:
            raise ValueError("pickup_to must not be before pickup_from")
        return pickup_to


class ListingCreate(ListingFields):
    pass


class ListingUpdate(BaseModel):
    """Partial edit. Fields that are present replace the stored value, including an explicit
    null on an optional field. There is no `status` field and unknown fields are rejected, so
    a request cannot change the status. Value rules are checked against the resulting listing
    with `ListingFields`, so they stay in one place."""

    model_config = ConfigDict(extra="forbid")

    kind: ListingKind | None = None
    load_type: LoadType | None = None
    origin: Location | None = None
    destination: Location | None = None
    weight_kg: int | None = None
    volume_m3: Decimal | None = None
    pallets: int | None = None
    loading_meters: Decimal | None = None
    price_minor: int | None = None
    currency: str | None = None
    pickup_from: date | None = None
    pickup_to: date | None = None


def listing_fields(listing: Listing) -> dict[str, Any]:
    """The stored listing as `ListingFields` values."""
    return {
        "kind": ListingKind(listing.kind),
        "load_type": LoadType(listing.load_type),
        "origin": Location(city=listing.origin_city, country=listing.origin_country),
        "destination": Location(city=listing.destination_city, country=listing.destination_country),
        "weight_kg": listing.weight_kg,
        "volume_m3": listing.volume_m3,
        "pallets": listing.pallets,
        "loading_meters": listing.loading_meters,
        "price_minor": listing.price_minor,
        "currency": listing.currency,
        "pickup_from": listing.pickup_from,
        "pickup_to": listing.pickup_to,
    }


class ListingOut(ListingFields):
    id: uuid.UUID
    company_id: uuid.UUID
    company: CompanySummary = Field(description="The company that owns the listing.")
    status: ListingStatus
    created_at: datetime

    @classmethod
    def from_model(cls, listing: Listing, company: CompanySummary) -> "ListingOut":
        return cls(
            id=listing.id,
            company_id=listing.company_id,
            company=company,
            status=ListingStatus(listing.status),
            created_at=listing.created_at,
            **listing_fields(listing),
        )


class SortField(enum.StrEnum):
    """Values are Listing attribute names."""

    PICKUP_FROM = "pickup_from"
    PRICE_MINOR = "price_minor"
    CREATED_AT = "created_at"


class SortDirection(enum.StrEnum):
    ASC = "asc"
    DESC = "desc"


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class ListingSearchParams(BaseModel):
    """Search filters, read from the query string. Unknown parameters are rejected so a
    misspelt filter is an error instead of silently returning unfiltered results."""

    model_config = ConfigDict(extra="forbid")

    origin_country: CountryCode | None = None
    origin_city: CityName | None = None
    destination_country: CountryCode | None = None
    destination_city: CityName | None = None
    kind: ListingKind | None = None
    load_type: LoadType | None = None
    max_price_minor: int | None = Field(default=None, gt=0, le=MAX_PRICE_MINOR)
    min_weight_kg: int | None = Field(default=None, gt=0, le=MAX_WEIGHT_KG)
    max_weight_kg: int | None = Field(default=None, gt=0, le=MAX_WEIGHT_KG)
    # Keep listings whose pickup window overlaps [date_from, date_to], inclusive.
    date_from: date | None = None
    date_to: date | None = None
    sort: SortField = SortField.PICKUP_FROM
    direction: SortDirection = SortDirection.ASC
    limit: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)
    cursor: str | None = Field(default=None, max_length=512)

    @field_validator("max_weight_kg")
    @classmethod
    def _weight_range_is_ordered(cls, high: int | None, info: ValidationInfo) -> int | None:
        low = info.data.get("min_weight_kg")
        if high is not None and low is not None and high < low:
            raise ValueError("max_weight_kg must not be below min_weight_kg")
        return high

    @field_validator("date_to")
    @classmethod
    def _date_range_is_ordered(cls, date_to: date | None, info: ValidationInfo) -> date | None:
        date_from = info.data.get("date_from")
        if date_to is not None and date_from is not None and date_to < date_from:
            raise ValueError("date_to must not be before date_from")
        return date_to


def split_commas(value: Any) -> Any:
    """Accept a list filter as `a,b`, as repeated parameters, or both."""
    if isinstance(value, str):
        value = [value]
    if isinstance(value, list):
        return [part.strip() for item in value for part in str(item).split(",") if part.strip()]
    return value


class OwnListingsParams(BaseModel):
    """Filters for the owner's own listings, read from the query string."""

    model_config = ConfigDict(extra="forbid")

    status: Annotated[list[ListingStatus] | None, BeforeValidator(split_commas)] = Field(
        default=None, description="One or more statuses, e.g. `OPEN,BOOKED`. Omit for all."
    )
    limit: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)
    cursor: str | None = Field(default=None, max_length=512)


class ListingPage(BaseModel):
    items: list[ListingOut]
    next_cursor: str | None = Field(
        description="Pass as `cursor` (with the same sort and filters) for the next page. "
        "Null on the last page."
    )
