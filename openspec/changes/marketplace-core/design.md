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

**2. A package per capability, no repository layer.** `accounts`, `listings` and `bookings` each contain `router.py`, `service.py`, `models.py` and `schemas.py`. Routers only translate HTTP; services hold rules, transitions and queries, using the `AsyncSession` directly. Search lives in `listings/service.py`. A small `core/` package holds settings, the session dependency, the clock, security helpers and the error handling. Dependencies point one way: `bookings` may call `listings`, never the reverse. *Alternatives:* a router/service/repository layering (three files and two hops per feature for four tables, with no database swap to justify it), a single flat module (about 1,500 lines to navigate), and FastCRUD (its default `commit=True`, single-column cursor and dict results conflict with decisions 3, 4 and 7).

**3. Listing status changes only through one function.** A single transition function in `listings/service.py` owns the allowed moves from the listings spec and is the only code that writes `status`. Edit endpoints use schemas that do not contain `status`.

**4. Double-booking prevented in the database.** Booking runs inside one `AsyncSession` transaction: a conditional update `status = 'BOOKED' WHERE id = ? AND status = 'OPEN'`, the booking insert, and a check of the affected row count. Services commit explicitly; routers never commit. A booking has status `ACTIVE`, `CANCELLED` or `COMPLETED`, and a partial unique index allows only one `ACTIVE` booking per listing as a second line of defence. *Alternatives:* `SELECT ... FOR UPDATE` (also correct, more round trips) and application-level locks (break with more than one process).

**5. Money as integer minor units, EUR only.** No floats. Stored as `price_minor BIGINT` and `currency CHAR(3)` with a check constraint allowing only `EUR`, so adding currencies later is a constraint change, not a data migration. This keeps price filtering and sorting meaningful. A booking copies price and currency from the listing so later edits cannot change a booking.

**6. Auth: email and password, JWT access token, no refresh token.** Passwords are hashed with a slow, salted hash (argon2 or bcrypt). Hashing is CPU-bound, so it runs in a worker thread, not directly in an `async def` handler where it would block every other request. Tokens carry user id and company id. A company has exactly one user in v1. *Alternative:* sessions in the database; rejected to keep the service stateless. Refresh tokens are deferred.

**7. Opaque cursor pagination for search.** Order is `(sort key, id)`, and the cursor encodes the last row's sort key and id. This gives the stable pages the spec requires; offset pagination can skip or repeat rows when listings change between requests. Default page size 20, maximum 100.

**8. Dates and expiry by query.** The pickup window is two calendar dates, `pickup_from` and `pickup_to`, both inclusive. A listing is expired when `pickup_to` is before today's date in UTC. Search and booking treat expired listings as not bookable, so no scheduler is needed; stored status stays `OPEN` until the owner cancels it. "Today" comes from an injectable clock in `core/`, so tests control time.

**9. Errors.** One JSON error shape, `{"error": {"code": "...", "message": "...", "details": [...]}}`, with a stable machine-readable `code`. Status mapping: 401 unauthorized, 403 forbidden, 404 not found, 409 conflict, 422 validation error. FastAPI's default validation response is converted to this shape. Hiding other companies' non-open listings is done with 404, not 403, so existence is not leaked.

**10. Primary keys are UUIDs.** The API does not expose sequential counts of companies, listings or bookings. Cursor ordering uses `(sort key, id)`, which works with any orderable key.

**11. Testing.** Pytest with pytest-asyncio against a real PostgreSQL started by Docker, because the concurrency guarantee cannot be tested on SQLite. The concurrent-booking scenario is an actual test: several booking requests issued together with `asyncio.gather`, each using its own session.

**12. Tooling.** `uv` for dependencies, `ruff` for lint and format, `pytest` and `pytest-asyncio` for tests, `asyncpg` as the database driver. These feed the CI change later.

## Risks / Trade-offs

- [A blocking call inside async code stalls all requests] → Hashing runs in a worker thread (decision 6); no other blocking IO is allowed in handlers, and code review checks for it.
- [Lazy loading raises at runtime under asyncio] → Always load related rows explicitly (decision 1); tests exercise every endpoint that returns related data.
- [Async test setup is fiddlier than sync] → One shared fixture set in task 1.5; verify early with a trivial migration and query.
- [Expired `OPEN` listings accumulate] → Acceptable for v1; a cleanup job can be added later without changing the API.
- [JWT cannot be revoked before expiry] → Short expiry (e.g. 30 minutes); document the limitation.
- [City-name matching is brittle: "Warszawa" vs "Warsaw"] → Document it; normalising locations is a future change.
- [Either party can cancel a booking, which lets a booker cancel late] → Accepted for v1; no penalties or ratings yet.
- [One user per company limits realistic use] → Accepted for v1; inviting more users is a future change.

## Open Questions

- Who may mark completion: v1 says the listing owner. Revisit if both parties should confirm.
- Whether `CAPACITY` listings should later allow partial booking (changes `bookings` and `listings` specs).
- How to compare prices once more currencies are allowed (changes the `listing-search` spec).
