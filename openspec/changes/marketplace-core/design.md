# Design

## Context

Greenfield repository. Stack and hosting constraints are in `openspec/config.yaml`. Motivation is in proposal.md; behavior is in the four specs. This document covers how the service is built.

## Goals / Non-Goals

**Goals:**
- A small, readable codebase a reviewer can understand in one sitting.
- Correctness where it is visible: money, status transitions, concurrent booking.
- Everything runnable locally with one `docker compose up`.

**Non-Goals:**
- Horizontal scaling work, caching, message queues, background workers.
- Geospatial routing. Locations are city plus country code strings.
- Role-based permissions inside a company, or more than one user per company.
- Multiple currencies.

## Decisions

**1. Async FastAPI + SQLAlchemy 2.x + asyncpg + Alembic + PostgreSQL.**
All handlers and services are `async def`. The database layer uses `create_async_engine` with a `postgresql+asyncpg://` URL, `async_sessionmaker` and `AsyncSession`, with `expire_on_commit=False` so attributes stay readable after a commit. Lazy loading does not work under asyncio, so related rows are always loaded explicitly (for example with `selectinload`); the models have few relationships, which keeps this manageable. Alembic runs migrations through the async engine. FastAPI gives typed validation and generated OpenAPI docs. *Alternatives:* sync SQLAlchemy (simpler, but the project is meant to show a production-style async stack), Django REST (heavier), SQLModel (thinner ecosystem).

**2. A package per capability, no repository layer.** `accounts`, `listings`, `offers` and `bookings` each contain `router.py`, `service.py`, `models.py` and `schemas.py`. Routers only translate HTTP; services hold rules, transitions and queries, using the `AsyncSession` directly. Search lives in `listings/service.py`. A small `core/` package holds settings, the session dependency, the clock, security helpers and the error handling. Dependencies point one way: `offers` may call `bookings` and `listings`, `bookings` may call `listings`, never the reverse. One documented exception: reading a listing checks the `booking` table, so the booking company can see a `BOOKED` listing. A listing action that also changes offers is served by `offers`: cancelling a listing rejects its pending offers, so `POST /listings/{id}/cancel` lives in `offers/router.py` and calls `listings` for the status change. *Alternatives:* a router/service/repository layering (three files and two hops per feature for four tables, with no database swap to justify it), a single flat module (about 1,500 lines to navigate), and FastCRUD (its default `commit=True`, single-column cursor and dict results conflict with decisions 3, 4 and 7).

**3. Listing status changes only through one function.** A single transition function in `listings/service.py` owns the allowed moves from the listings spec and is the only code that writes `status`. The conditional update that claims an `OPEN` listing on accept (decision 4) also lives in `listings/service.py` and checks the same allowed moves. Edit endpoints use schemas that do not contain `status`.

**4. Exactly one winner, enforced at accept.** Nothing is booked until the listing owner accepts an offer. Accepting runs inside one `AsyncSession` transaction: a conditional update `status = 'BOOKED' WHERE id = ? AND status = 'OPEN' AND pickup_to >= today`, a conditional update of the offer from `PENDING` to `ACCEPTED`, rejection of the listing's other `PENDING` offers, and the booking insert. If either conditional update changes no row, the request is a conflict and the transaction rolls back. Services commit explicitly; routers never commit. Offers have status `PENDING`, `ACCEPTED`, `DECLINED`, `WITHDRAWN` or `REJECTED`; bookings have `ACTIVE`, `CANCELLED` or `COMPLETED`. Unique indexes are the second line of defence: one `ACTIVE` booking per listing, one booking per offer, and one `PENDING` offer per company per listing. There is deliberately no "one `ACCEPTED` offer per listing" index: `ACCEPTED` is history (the offer formed a deal) and the booking holds the deal's state, so after a cancelled booking the listing can accept a second offer. `REJECTED` is final: a cancelled booking reopens the listing for new offers but does not revive old ones. Making an offer reads the listing with `SELECT ... FOR SHARE` (`with_for_update(read=True)`) and holds that lock until the offer is committed. Without it, an offer that is still being inserted is invisible to a concurrent accept or cancel: their "reject the `PENDING` offers" step misses it, and it stays `PENDING` on a `BOOKED` or `CANCELLED` listing, where it could later be accepted after a booking cancellation. With the share lock, accept and cancel wait for the offer to commit and then reject it; two offers on one listing do not block each other. The TLA+ model in `.claude/skills/verify-booking-race` checks this design with and without the lock. *Alternatives:* `SELECT ... FOR UPDATE` (also correct, more round trips), application-level locks (break with more than one process), and instant booking at a fixed price (rejected: deals are agreed by people, so the owner must choose).

**5. Money as integer minor units, EUR only.** No floats. Stored as `price_minor BIGINT` and `currency CHAR(3)` with a check constraint allowing only `EUR`, so adding currencies later is a constraint change, not a data migration. A listing's asking price is optional, so its `price_minor` is nullable; its currency is always `EUR`. An offer always stores a price: when the offer omits it, the asking price is copied as a number, so later edits to the listing do not change the offer. A booking copies price and currency from the accepted offer.

**6. Auth: email and password, JWT access token, no refresh token.** Passwords are hashed with a slow, salted hash (argon2 or bcrypt). Hashing is CPU-bound, so it runs in a worker thread, not directly in an `async def` handler where it would block every other request. Tokens carry user id and company id. A company has exactly one user in v1. *Alternative:* sessions in the database; rejected to keep the service stateless. Refresh tokens are deferred.

**7. Opaque cursor pagination for search.** Order is `(sort key, id)`, and the cursor encodes the last row's sort key and id. This gives the stable pages the spec requires; offset pagination can skip or repeat rows when listings change between requests. Default page size 20, maximum 100. Sorting by price uses `coalesce(price_minor, sentinel)` with the sentinel chosen per direction, so listings without an asking price come last in both directions and the cursor key stays an integer; a plain row comparison against `NULL` would silently drop them from later pages.

**8. Dates and expiry by query.** The pickup window is two calendar dates, `pickup_from` and `pickup_to`, both inclusive. A listing is expired when `pickup_to` is before today's date in UTC. Search and booking treat expired listings as not bookable, so no scheduler is needed; stored status stays `OPEN` until the owner cancels it. "Today" comes from an injectable clock in `core/`, so tests control time.

**9. Errors.** One JSON error shape, `{"error": {"code": "...", "message": "...", "details": [...]}}`, with a stable machine-readable `code`. Status mapping: 401 unauthorized, 403 forbidden, 404 not found, 409 conflict, 422 validation error. FastAPI's default validation response is converted to this shape. Hiding other companies' non-open listings is done with 404, not 403, so existence is not leaked.

**10. Primary keys are UUIDs.** The API does not expose sequential counts of companies, listings or bookings. Cursor ordering uses `(sort key, id)`, which works with any orderable key.

**11. Testing.** Pytest with pytest-asyncio against a real PostgreSQL started by Docker, because the concurrency guarantee cannot be tested on SQLite. The concurrent-booking scenario is an actual test: several booking requests issued together with `asyncio.gather`, each using its own session. Making an offer is raced the same way against accept and against cancelling the listing. The TLA+ model check (`.claude/skills/verify-booking-race/scripts/check.sh`) runs on every change to offers, bookings or listing transitions, because tests reach only the interleavings someone wrote down.

**12. Tooling.** `uv` for dependencies, `ruff` for lint and format, `pytest` and `pytest-asyncio` for tests, `asyncpg` as the database driver. These feed the CI change later.

**13. Sealed offers.** An offer is visible only to the listing owner and the company that made it; anyone else asking for it gets 404, as in decision 9. Listing and search responses never include offer counts for companies other than the owner, so carriers cannot see how contested a listing is. *Alternative:* open offers like a live auction (rejected: it exposes each carrier's prices to competitors).

## Risks / Trade-offs

- [A blocking call inside async code stalls all requests] → Hashing runs in a worker thread (decision 6); no other blocking IO is allowed in handlers, and code review checks for it.
- [Lazy loading raises at runtime under asyncio] → Always load related rows explicitly (decision 1); tests exercise every endpoint that returns related data.
- [Async test setup is fiddlier than sync] → One shared fixture set in task 1.5; verify early with a trivial migration and query.
- [Expired `OPEN` listings accumulate] → Acceptable for v1; a cleanup job can be added later without changing the API.
- [An owner may leave offers pending indefinitely] → Accepted for v1; offerers can withdraw, and offer expiry can be added later.
- [Pending offers on expired listings accumulate] → They cannot be accepted (expiry is checked at accept); same cleanup path as expired listings.
- [JWT cannot be revoked before expiry] → Short expiry (e.g. 30 minutes); document the limitation.
- [City-name matching is brittle: "Warszawa" vs "Warsaw"] → Document it; normalising locations is a future change.
- [Either party can cancel a booking, which lets a booker cancel late] → Accepted for v1; no penalties or ratings yet.
- [One user per company limits realistic use] → Accepted for v1; inviting more users is a future change.

## Open Questions

- Who may mark completion: v1 says the listing owner. Revisit if both parties should confirm.
- Whether `CAPACITY` listings should later allow partial booking (changes `bookings` and `listings` specs).
- How to compare prices once more currencies are allowed (changes the `listing-search` spec).
