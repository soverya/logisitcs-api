# Proposal

## Why

Small freight companies fill trucks and place loads through phone calls and chat groups. There is no simple way to see "who has space Warsaw → Riga next Tuesday" or "who needs a truck for 6 pallets". This change defines the core of a marketplace API where both sides post and book freight at a fixed price.

## What Changes

- Companies register and their users authenticate.
- A company posts a **listing** of one of two kinds: `CARGO` (needs transport) or `CAPACITY` (spare truck space). A listing has a route, load type (LTL or FTL), size, fixed price in EUR, and a pickup window of two calendar dates.
- Any signed-in user can search and filter open listings by route, kind, load type, weight range, price and date.
- A company other than the poster **books** an open listing at its listed price. Concurrent bookings of the same listing resolve to exactly one winner.
- Listing owners and bookers can cancel; the listing owner marks a booked listing completed.

**Out of scope for this change:** offers and negotiation, partial booking of a capacity listing, payments, other currencies than EUR, documents (bills of lading), ratings, notifications, more than one user per company or user roles inside a company, email verification, password reset, sign-in rate limiting, map and geocoding, and CI/CD and AWS deployment (separate changes).

## Capabilities

### New Capabilities
- `accounts`: company registration, user sign-in, and company-scoped identity.
- `listings`: creating, viewing, editing and cancelling CARGO and CAPACITY listings with route, size and fixed price.
- `listing-search`: filtering, sorting and paginating open listings.
- `bookings`: booking an open listing, cancelling a booking, and completing a booked listing, with exactly-one-winner guarantees.

### Modified Capabilities
<!-- None: greenfield project, no existing specs. -->

## Impact

- New Python (FastAPI) service, PostgreSQL schema, Docker setup.
- New public HTTP API under `/api/v1`.
- No existing code or specs are affected.
