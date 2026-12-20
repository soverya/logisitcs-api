# Proposal

## Why

Small freight companies fill trucks and place loads through phone calls and chat groups. There is no simple way to see "who has space Warsaw → Riga next Tuesday" or "who needs a truck for 6 pallets". This change defines the core of a marketplace API where both sides post freight and agree on a price through offers.

A browser frontend now uses this API. It works around missing pieces (no way to list one's own non-open listings, company ids instead of names, one extra request per row to show a route, sessions that end every 30 minutes) and cannot show the cargo.lt-style market overview it is styled on. This change also closes those gaps.

## What Changes

- Companies register and their users authenticate.
- A company posts a **listing** of one of two kinds: `CARGO` (needs transport) or `CAPACITY` (spare truck space). A listing has a route, load type (LTL or FTL), size, an optional asking price in EUR, and a pickup window of two calendar dates.
- Any signed-in user can search and filter open listings by route, kind, load type, weight range, price and date.
- Another company **makes an offer** on an open listing, at the asking price or its own price. Offers are sealed: only the listing owner and the offering company see them.
- The listing owner **accepts one offer**, which books the listing; the other pending offers are rejected. Concurrent acceptances resolve to exactly one booking.
- Listing owners and bookers can cancel a booking; the listing owner marks a booked listing completed.

Frontend gaps, in delivery order:

1. **Workaround removers.** Owners list their own listings in any status. Listings, offers and bookings embed the companies involved (`id`, `name`, `country`). An accepted offer carries its `booking_id`.
2. **Sessions and performance.** Sign-in also issues a refresh token in an httpOnly cookie; sessions refresh and sign out. Offers and bookings embed a listing summary. A booking can be read by id. Offer and booking lists use cursor pagination and accept a `changed_since` filter for polling. CORS is allowed for configured origins.
3. **Account features.** Password reset by email. A company invites colleagues, so a company can have several users with equal rights. A company edits its profile (name, VAT and registration codes, address, phone).
4. **Market overview.** A country table counts open cargo and capacity per country, as origin and as destination. Country filters in search accept several values.
5. **Trust features.** Company search and public company profiles. A company that had a booking with another company can report an unpaid invoice from it; reports show on that company's profile.
6. **Decided later in this change.** Road, sea and air modes; debt collection claims; chat; forum, news and legal advice. Each needs a product decision (see design.md, Open Questions) before it gets specs.

**Out of scope for this change:** counter-offers and negotiation threads, partial booking of a capacity listing, payments, other currencies than EUR, documents (bills of lading), ratings, push notifications, user roles inside a company, email verification, sign-in rate limiting, map and geocoding, webhooks, and CI/CD and AWS deployment (separate changes).

## Capabilities

### New Capabilities
- `accounts`: company registration, sign-in, session refresh and sign-out, password reset, inviting colleagues, and the company's own profile.
- `listings`: creating, viewing, editing and cancelling CARGO and CAPACITY listings with route, size and an optional asking price; the owner's own listings in any status.
- `listing-search`: filtering, sorting and paginating open listings, and the per-country table of open listings.
- `offers`: making, withdrawing, declining and accepting sealed offers on a listing, with exactly-one-accepted-offer guarantees.
- `bookings`: the deal created by an accepted offer, reading it, its cancellation by either party, and completion by the listing owner.
- `companies`: company search, public company profiles and unpaid-invoice (payment) reports.

### Modified Capabilities
<!-- None: greenfield project, no existing specs. -->

## Impact

- New Python (FastAPI) service, PostgreSQL schema, Docker setup.
- New public HTTP API under `/api/v1`.
- Later additions: tables `refresh_token`, `password_reset`, `invite` and `payment_report`; profile columns on `company`; a mail sender (logs links in development); a CORS origin setting. Response shapes of listings, offers and bookings gain embedded objects; list responses for offers and bookings become paginated, which changes their shape for existing clients.
- `docs/api-contract.md` must be updated to match.
