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
- Role-based permissions inside a company.

## Decisions

**1. FastAPI + SQLAlchemy 2.x + Alembic + PostgreSQL.**
FastAPI gives typed request validation and generated OpenAPI docs, which suits a portfolio piece. SQLAlchemy and Alembic give explicit schema migrations. *Alternatives:* Django REST (heavier, hides the layering I want to show), SQLModel (thinner ecosystem).

**2. Layered modules per capability.** `accounts`, `listings`, `bookings` each hold router, service and repository code. Routers only translate HTTP; services hold rules and transitions; repositories hold queries. Listing search lives in `listings` as a query, not a separate service. *Alternative:* a single flat module, which is faster to write but harder to test rule by rule.

**3. Listing status changes only through one function.** A single transition function owns the allowed moves from the listings spec and is the only code that writes `status`. This keeps the lifecycle rules in one testable place.

**4. Double-booking prevented in the database.** Booking performs a conditional update, `status = 'BOOKED' WHERE id = ? AND status = 'OPEN'`, in the same transaction that inserts the booking, and checks the affected row count. A partial unique index allows only one `ACTIVE` booking per listing as a second line of defence. *Alternatives:* `SELECT ... FOR UPDATE` (also correct, more round trips) and application-level locks (break with more than one process).

**5. Money as integer minor units plus ISO 4217 code.** No floats. Stored as `price_minor BIGINT`, `currency CHAR(3)`. A booking copies price and currency from the listing so later edits cannot change a booking.

**6. Auth: email and password, JWT access token, no refresh token.** Passwords hashed with a slow, salted hash (argon2 or bcrypt). Tokens carry user id and company id. *Alternative:* sessions in the database; rejected to keep the service stateless. Refresh tokens are deferred.

**7. Opaque cursor pagination for search.** Order is `(sort key, id)`, and the cursor encodes the last row's sort key and id. This gives the stable pages the spec requires; offset pagination can skip or repeat rows when listings change between requests.

**8. Expiry by query, not by job.** Search and booking treat a listing whose pickup window has ended as not bookable. No scheduler is needed. Stored status stays `OPEN` until the owner cancels it.

**9. Errors.** One JSON error shape with a stable machine-readable code. Hiding other companies' non-open listings is done with 404, not 403, so existence is not leaked.

**10. Testing.** Pytest against a real PostgreSQL started by Docker, because the concurrency guarantee cannot be tested on SQLite. The concurrent-booking scenario is an actual test using parallel requests.

**11. Tooling.** `uv` for dependencies, `ruff` for lint and format, `pytest` for tests. These feed the CI change later.

## Risks / Trade-offs

- [Expired `OPEN` listings accumulate] → Acceptable for v1; a cleanup job can be added later without changing the API.
- [JWT cannot be revoked before expiry] → Short expiry (e.g. 30 minutes); document the limitation.
- [City-name matching is brittle: "Warszawa" vs "Warsaw"] → Document it; normalising locations is a future change.
- [Either party can cancel a booking, which lets a booker cancel late] → Accepted for v1; no penalties or ratings yet.

## Open Questions

- Who may mark completion: v1 says the listing owner. Revisit if both parties should confirm.
- Whether `CAPACITY` listings should later allow partial booking (changes `bookings` and `listings` specs).
- Default currency and the supported currency list (v1 accepts any ISO 4217 code).
