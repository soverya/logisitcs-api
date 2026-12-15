import itertools

import pytest

from app.core.errors import Conflict
from app.listings.models import Listing, ListingStatus
from app.listings.service import transition_status

OPEN = ListingStatus.OPEN
BOOKED = ListingStatus.BOOKED
COMPLETED = ListingStatus.COMPLETED
CANCELLED = ListingStatus.CANCELLED

ALLOWED = [
    (OPEN, BOOKED),
    (BOOKED, OPEN),  # booking cancelled
    (BOOKED, COMPLETED),
    (OPEN, CANCELLED),
]

# Every ordered pair of statuses that is not allowed, including no-op "moves".
ILLEGAL = [pair for pair in itertools.product(ListingStatus, ListingStatus) if pair not in ALLOWED]


def listing_with(status: ListingStatus) -> Listing:
    return Listing(status=status.value)


@pytest.mark.parametrize(("current", "target"), ALLOWED)
def test_allowed_transition_changes_the_status(
    current: ListingStatus, target: ListingStatus
) -> None:
    listing = listing_with(current)

    transition_status(listing, target)

    assert listing.status == target.value


@pytest.mark.parametrize(("current", "target"), ILLEGAL)
def test_illegal_transition_is_a_conflict_and_leaves_the_listing_unchanged(
    current: ListingStatus, target: ListingStatus
) -> None:
    listing = listing_with(current)

    with pytest.raises(Conflict) as raised:
        transition_status(listing, target)

    assert raised.value.code == "illegal_status_transition"
    assert listing.status == current.value


def test_the_table_covers_every_pair_of_statuses() -> None:
    assert len(ALLOWED) + len(ILLEGAL) == len(ListingStatus) ** 2
    assert (COMPLETED, OPEN) in ILLEGAL
