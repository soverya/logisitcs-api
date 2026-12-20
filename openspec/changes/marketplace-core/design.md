# Design

## Context

Greenfield repository. Stack and hosting constraints are in `openspec/config.yaml`. Motivation is in proposal.md; behavior is in the specs. This document covers how the service is built.

## Goals / Non-Goals

**Goals:**
- A small, readable codebase a reviewer can understand in one sitting.
- Correctness where it is visible: money, status transitions, concurrent booking.
- Everything runnable locally with one `docker compose up`.

**Non-Goals:**
- Horizontal scaling work, caching, message queues, background workers.
- Geospatial routing. Locations are city plus country code strings.
- Role-based permissions inside a company: all users of a company have equal rights.
- Multiple currencies.

## Decisions

**1. Async FastAPI + SQLAlchemy 2.x + asyncpg + Alembic + PostgreSQL.**
All handlers and services are `async def`. The database layer uses `create_async_engine` with a `postgresql+asyncpg://` URL, `async_sessionmaker` and `AsyncSession`, with `expire_on_commit=False` so attributes stay readable after a commit. Lazy loading does not work under asyncio, so related rows are always loaded explicitly (for example with `selectinload`); the models have few relationships, which keeps this manageable. Alembic runs migrations through the async engine. FastAPI gives typed validation and generated OpenAPI docs. *Alternatives:* sync SQLAlchemy (simpler, but the project is meant to show a production-style async stack), Django REST (heavier), SQLModel (thinner ecosystem).

**2. A package per capability, no repository layer.** `accounts`, `companies`, `listings`, `offers` and `bookings` each contain `router.py`, `service.py`, `models.py` and `schemas.py`. Routers only translate HTTP; services hold rules, transitions and queries, using the `AsyncSession` directly. Search lives in `listings/service.py`. A small `core/` package holds settings, the session dependency, the clock, security helpers and the error handling. Dependencies point one way: `offers` may call `bookings` and `listings`, `bookings` may call `listings`, never the reverse; `listings`, `offers` and `bookings` may read `companies` (for embedded company summaries), and `companies` reads `bookings` only to check that a payment report has a shared booking. One documented exception: reading a listing checks the `booking` table, so the booking company can see a `BOOKED` listing. A listing action that also changes offers is served by `offers`: cancelling a listing rejects its pending offers, so `POST /listings/{id}/cancel` lives in `offers/router.py` and calls `listings` for the status change. *Alternatives:* a router/service/repository layering (three files and two hops per feature for four tables, with no database swap to justify it), a single flat module (about 1,500 lines to navigate), and FastCRUD (its default `commit=True`, single-column cursor and dict results conflict with decisions 3, 4 and 7).

**3. Listing status changes only through one function.** A single transition function in `listings/service.py` owns the allowed moves from the listings spec and is the only code that writes `status`. The conditional update that claims an `OPEN` listing on accept (decision 4) also lives in `listings/service.py` and checks the same allowed moves. Edit endpoints use schemas that do not contain `status`.

**4. Exactly one winner, enforced at accept.** Nothing is booked until the listing owner accepts an offer. Accepting runs inside one `AsyncSession` transaction: a conditional update `status = 'BOOKED' WHERE id = ? AND status = 'OPEN' AND pickup_to >= today`, a conditional update of the offer from `PENDING` to `ACCEPTED`, rejection of the listing's other `PENDING` offers, and the booking insert. If either conditional update changes no row, the request is a conflict and the transaction rolls back. Services commit explicitly; routers never commit. Offers have status `PENDING`, `ACCEPTED`, `DECLINED`, `WITHDRAWN` or `REJECTED`; bookings have `ACTIVE`, `CANCELLED` or `COMPLETED`. Unique indexes are the second line of defence: one `ACTIVE` booking per listing, one booking per offer, and one `PENDING` offer per company per listing. There is deliberately no "one `ACCEPTED` offer per listing" index: `ACCEPTED` is history (the offer formed a deal) and the booking holds the deal's state, so after a cancelled booking the listing can accept a second offer. `REJECTED` is final: a cancelled booking reopens the listing for new offers but does not revive old ones. Making an offer reads the listing with `SELECT ... FOR SHARE` (`with_for_update(read=True)`) and holds that lock until the offer is committed. Without it, an offer that is still being inserted is invisible to a concurrent accept or cancel: their "reject the `PENDING` offers" step misses it, and it stays `PENDING` on a `BOOKED` or `CANCELLED` listing, where it could later be accepted after a booking cancellation. With the share lock, accept and cancel wait for the offer to commit and then reject it; two offers on one listing do not block each other. The TLA+ model in `.claude/skills/verify-booking-race` checks this design with and without the lock. *Alternatives:* `SELECT ... FOR UPDATE` (also correct, more round trips), application-level locks (break with more than one process), and instant booking at a fixed price (rejected: deals are agreed by people, so the owner must choose).

**5. Money as integer minor units, EUR only.** No floats. Stored as `price_minor BIGINT` and `currency CHAR(3)` with a check constraint allowing only `EUR`, so adding currencies later is a constraint change, not a data migration. A listing's asking price is optional, so its `price_minor` is nullable; its currency is always `EUR`. An offer always stores a price: when the offer omits it, the asking price is copied as a number, so later edits to the listing do not change the offer. A booking copies price and currency from the accepted offer.

**6. Auth: email and password, short JWT access token, rotating refresh token.** Passwords are hashed with a slow, salted hash (argon2 or bcrypt). Hashing is CPU-bound, so it runs in a worker thread, not directly in an `async def` handler where it would block every other request. Access tokens are stateless JWTs carrying user id and company id, valid 30 minutes. Sign-in also sets a refresh token in an `httpOnly`, `Secure` cookie scoped to the auth path. The refresh token is random, stored only as a hash in a `refresh_token` table with its user, expiry (30 days) and revocation time. Each refresh revokes the presented token and issues a new one (rotation); presenting an already revoked token revokes every token of that user, because it means the token was copied. Sign-out revokes the presented token and clears the cookie. Password reset stores a hashed single-use token in `password_reset`, valid 1 hour; confirming it sets the new password and revokes all the user's refresh tokens. Reset requests always answer 202, so they do not reveal which emails exist. Mail goes through a small sender interface; development and tests use a sender that logs or records the link. Invites store a hashed single-use token in `invite`, valid 7 days; accepting one creates a user in the inviting company. *Alternative:* sessions in the database for every request; rejected to keep ordinary requests stateless.

**7. Opaque cursor pagination for search and every list.** Search, the owner's own listings, offer lists and booking lists all paginate the same way and return `next_cursor`. Order is `(sort key, id)`; lists other than search sort by `(created_at desc, id desc)`, and the cursor encodes the last row's sort key and id. This gives the stable pages the spec requires; offset pagination can skip or repeat rows when listings change between requests. Default page size 20, maximum 100. Sorting by price uses `coalesce(price_minor, sentinel)` with the sentinel chosen per direction, so listings without an asking price come last in both directions and the cursor key stays an integer; a plain row comparison against `NULL` would silently drop them from later pages.

**8. Dates and expiry by query.** The pickup window is two calendar dates, `pickup_from` and `pickup_to`, both inclusive. A listing is expired when `pickup_to` is before today's date in UTC. Search and booking treat expired listings as not bookable, so no scheduler is needed; stored status stays `OPEN` until the owner cancels it. "Today" comes from an injectable clock in `core/`, so tests control time.

**9. Errors.** One JSON error shape, `{"error": {"code": "...", "message": "...", "details": [...]}}`, with a stable machine-readable `code`. Status mapping: 401 unauthorized, 403 forbidden, 404 not found, 409 conflict, 422 validation error. FastAPI's default validation response is converted to this shape. Hiding other companies' non-open listings is done with 404, not 403, so existence is not leaked.

**10. Primary keys are UUIDs.** The API does not expose sequential counts of companies, listings or bookings. Cursor ordering uses `(sort key, id)`, which works with any orderable key.

**11. Testing.** Pytest with pytest-asyncio against a real PostgreSQL started by Docker, because the concurrency guarantee cannot be tested on SQLite. The concurrent-booking scenario is an actual test: several booking requests issued together with `asyncio.gather`, each using its own session. Making an offer is raced the same way against accept and against cancelling the listing. The TLA+ model check (`.claude/skills/verify-booking-race/scripts/check.sh`) runs on every change to offers, bookings or listing transitions, because tests reach only the interleavings someone wrote down.

**12. Tooling.** `uv` for dependencies, `ruff` for lint and format, `pytest` and `pytest-asyncio` for tests, `asyncpg` as the database driver. These feed the CI change later.

**13. Sealed offers.** An offer is visible only to the listing owner and the company that made it; anyone else asking for it gets 404, as in decision 9. Listing and search responses never include offer counts for companies other than the owner, so carriers cannot see how contested a listing is. *Alternative:* open offers like a live auction (rejected: it exposes each carrier's prices to competitors).

**14. Embedded summaries.** Listings embed `company` `{id, name, country}`; offers embed `listing` (summary: `id`, `kind`, origin, destination, `load_type`, `pickup_from`, `pickup_to`, `status`), `offerer_company` and, once accepted, `booking_id`; bookings embed `listing`, `owner_company` and `booker_company`. Related rows are loaded with `selectinload` or a join in the same query (decision 1), so a page costs a fixed number of queries, not one per row. The summaries are read-only views, defined once in `core/` schemas and reused.

**15. CORS and cookies.** Allowed origins come from a `CORS_ALLOWED_ORIGINS` setting (comma-separated, empty by default, never `*`), with credentials allowed so the refresh cookie is sent. When the frontend is same-site with the API the cookie uses `SameSite=Lax`; a cross-site deploy needs `SameSite=None; Secure`, set by a `REFRESH_COOKIE_SAMESITE` setting.

**16. Polling with `changed_since`.** Offer and booking lists accept `changed_since` (ISO timestamp) and return rows whose `updated_at` is later. `updated_at` is set by the database on every update. Clients pass the server time from the previous response, so client clock skew does not drop changes. Webhooks or server-sent events are deferred.

**17. Country table by query.** The country table is one `GROUP BY` over `OPEN`, not-expired listings, counting per country by kind as origin and as destination. Expiry uses the same clock as search (decision 8). No cache in v1; an index on `(status, pickup_to)` keeps it cheap. Multi-value country filters use `IN` lists.

**18. Payment reports need a shared booking.** A company may report an unpaid invoice from another company only if the two were parties to a booking, and the report names that booking. This keeps reports tied to real deals. Only the reporting company may mark its report paid; reports are not deleted, so the history stays on the profile. Company profiles are visible to every signed-in user; they show name, country, VAT and registration codes, address, phone, member-since date, and counts of open and paid reports.

## Risks / Trade-offs

- [A blocking call inside async code stalls all requests] → Hashing runs in a worker thread (decision 6); no other blocking IO is allowed in handlers, and code review checks for it.
- [Lazy loading raises at runtime under asyncio] → Always load related rows explicitly (decision 1); tests exercise every endpoint that returns related data.
- [Async test setup is fiddlier than sync] → One shared fixture set in task 1.5; verify early with a trivial migration and query.
- [Expired `OPEN` listings accumulate] → Acceptable for v1; a cleanup job can be added later without changing the API.
- [An owner may leave offers pending indefinitely] → Accepted for v1; offerers can withdraw, and offer expiry can be added later.
- [Pending offers on expired listings accumulate] → They cannot be accepted (expiry is checked at accept); same cleanup path as expired listings.
- [An access JWT stays valid until expiry after sign-out] → Short expiry (30 minutes); refresh tokens are revoked at once.
- [A stolen refresh cookie gives a long session] → `httpOnly` cookie, rotation, and reuse detection revoking all the user's tokens (decision 6).
- [Payment reports can be used to damage a competitor] → Only parties to a booking can report (decision 18); reporter identity is shown; disputes and moderation are a future change.
- [Paginated offer and booking lists change the response shape] → The frontend is updated in the same release; `docs/api-contract.md` documents the new shape.
- [City-name matching is brittle: "Warszawa" vs "Warsaw"] → Document it; normalising locations is a future change.
- [Either party can cancel a booking, which lets a booker cancel late] → Accepted for v1; no penalties or ratings yet.
- [Any user of a company can act for it, including inviting others] → Accepted; roles are a future change.

## Open Questions

- Who may mark completion: v1 says the listing owner. Revisit if both parties should confirm.
- Whether `CAPACITY` listings should later allow partial booking (changes `bookings` and `listings` specs).
- How to compare prices once more currencies are allowed (changes the `listing-search` spec).
- **Transport modes (Road / Sea / Air).** Add `mode` to listings as a filter, and decide the sea and air load fields (container type, TEU, chargeable weight) and which existing size fields stay required per mode.
- **Debt collection.** Claims submitted with file uploads and listed with `GET /claims`: decide where files are stored (S3 in production), size and type limits, and who works on a claim.
- **Chat.** Messages scoped to a listing or booking need SSE or WebSockets to be usable; a public room like cargo.lt's needs moderation. Decide scope and transport.
- **Forum, news and legal advice.** Separate content services (posts, comments, categories); lowest priority. Decide whether they belong in this API at all.
- **Push instead of polling.** Whether webhooks or server-sent events should replace `changed_since` polling.
