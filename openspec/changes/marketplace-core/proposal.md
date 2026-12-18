# Proposal

## Why

Small freight companies fill trucks and place loads through phone calls and chat groups. There is no simple way to see "who has space Warsaw → Riga next Tuesday" or "who needs a truck for 6 pallets". This change defines the core of a marketplace API where both sides post freight and agree on a price through offers.

## What Changes

- Companies register and their users authenticate.
- A company posts a **listing** of one of two kinds: `CARGO` (needs transport) or `CAPACITY` (spare truck space). A listing has a route, load type (LTL or FTL), size, an optional asking price in EUR, and a pickup window of two calendar dates.
- Any signed-in user can search and filter open listings by route, kind, load type, weight range, price and date.
- Another company **makes an offer** on an open listing, at the asking price or its own price. Offers are sealed: only the listing owner and the offering company see them.
- The listing owner **accepts one offer**, which books the listing; the other pending offers are rejected. Concurrent acceptances resolve to exactly one booking.
- Listing owners and bookers can cancel a booking; the listing owner marks a booked listing completed.

**Out of scope for this change:** counter-offers and negotiation threads, partial booking of a capacity listing, payments, other currencies than EUR, documents (bills of lading), ratings, notifications, more than one user per company or user roles inside a company, email verification, password reset, sign-in rate limiting, map and geocoding, and CI/CD and AWS deployment (separate changes).

## Capabilities

### New Capabilities
- `accounts`: company registration, user sign-in, and company-scoped identity.
- `listings`: creating, viewing, editing and cancelling CARGO and CAPACITY listings with route, size and an optional asking price.
- `listing-search`: filtering, sorting and paginating open listings.
- `offers`: making, withdrawing, declining and accepting sealed offers on a listing, with exactly-one-accepted-offer guarantees.
- `bookings`: the deal created by an accepted offer, its cancellation by either party, and completion by the listing owner.

### Modified Capabilities
<!-- None: greenfield project, no existing specs. -->

## Impact

- New Python (FastAPI) service, PostgreSQL schema, Docker setup.
- New public HTTP API under `/api/v1`.
- No existing code or specs are affected.
