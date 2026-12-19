# Tasks

## 1. Project skeleton

- [x] 1.1 Create the Python project with `uv`, the FastAPI app factory, the `core/`, `accounts/`, `listings/` and `bookings/` packages, and an async `GET /health`; verify `uv run pytest` passes an async health-check test
- [x] 1.2 Add `ruff` config and verify `ruff check` and `ruff format --check` pass
- [x] 1.3 Add Dockerfile and `docker-compose.yml` with the API and PostgreSQL; verify `docker compose up` serves `/health` with HTTP 200
- [x] 1.4 Add settings from environment variables (database URL with the `postgresql+asyncpg` scheme, JWT secret) and a `.env.example`; verify the app fails fast with a clear error when required settings are missing
- [x] 1.5 Set up Alembic running migrations through the async engine, plus pytest-asyncio fixtures that apply migrations to a Postgres test database; verify a trivial migration applies and rolls back, and an async query runs in a test
- [x] 1.6 Add the request-scoped `AsyncSession` dependency (`async_sessionmaker`, `expire_on_commit=False`); verify with a test that each request gets its own session and that it is closed afterwards
- [x] 1.7 Add the error shape and handlers (401, 403, 404, 409, 422, including FastAPI validation errors converted to the shape); verify a test per status code checks the code and body shape
- [x] 1.8 Add the injectable clock returning today's UTC date; verify a test overrides it and sees the overridden date
- [x] 1.9 Write README sections for running, testing and the layout; verify the commands run as written

## 2. Accounts

- [x] 2.1 Migration and models for `company` and `user` with UUID primary keys, one user per company, unique email; verify the migration applies and a duplicate email is rejected by the database
- [x] 2.2 Registration endpoint with validation, with password hashing run in a worker thread; verify tests for success, duplicate email, weak password, and that the hash function is not called directly on the event loop
- [x] 2.3 Sign-in endpoint issuing a token with expiry; verify tests for valid, wrong password and unknown email return the same error
- [x] 2.4 Authentication dependency and `GET /me`; verify tests for missing, invalid and expired token, and that `/health`, register and sign-in stay public

## 3. Listings

- [x] 3.1 Migration and models for `listing` (UUID key, kind, load type, route, size fields, `price_minor`, `currency` constrained to `EUR`, `pickup_from` and `pickup_to` dates, status); verify migration and DB check constraints reject non-positive weight and price, a currency other than `EUR`, and `pickup_to` before `pickup_from`
- [x] 3.2 Create-listing endpoint with validation rules from the spec; verify tests for CARGO, CAPACITY, bad size, unsupported currency, same origin and destination, inverted window, and a window ending before today (using the injected clock)
- [x] 3.3 Status transition function in `listings/service.py` with the allowed moves; verify a table-driven test covers every allowed and several illegal transitions
- [x] 3.4 Read, edit and cancel endpoints with company ownership and visibility rules, with edit schemas that exclude `status`; verify tests for 404 on other companies' non-open listings, edit only while `OPEN`, cancel, and that a request cannot set `status`
- [x] 3.5 Migration making listing `price_minor` nullable (check `price_minor IS NULL OR price_minor > 0`); create and edit accept a missing or cleared asking price; verify tests for create without price, clearing the price by edit, and reading a listing with no price

## 4. Listing search

- [x] 4.1 Search endpoint with open and not-expired filtering; verify tests that booked, cancelled and expired listings are excluded, with expiry checked at the boundary day using the injected clock
- [x] 4.2 Route filters (country, city, case-insensitive) and attribute filters (kind, load type, max price, minimum and maximum weight, date overlap); verify one test per filter and for invalid values
- [x] 4.3 Sorting and cursor pagination with `(sort key, id)` ordering, default page size 20 and maximum 100; verify a test with duplicate sort values shows no skipped or repeated rows across pages, and the page-size cap is enforced
- [x] 4.4 Add indexes for the common search path and verify with `EXPLAIN` that the default route search uses an index on seeded data
- [x] 4.5 Maximum-price filter excludes unpriced listings, and price sort puts unpriced listings last in both directions; verify a paging test over mixed priced and unpriced listings shows no skipped or repeated rows

## 5. Offers and bookings

- [x] 5.1 Migration and model for `booking` (status `ACTIVE`, `CANCELLED`, `COMPLETED`) with a partial unique index allowing one `ACTIVE` booking per listing; verify the DB rejects a second active booking
- [x] 5.2 Migration and model for `offer` (status `PENDING`, `ACCEPTED`, `DECLINED`, `WITHDRAWN`, `REJECTED`; `price_minor`; `currency` constrained to `EUR`) with a partial unique index for one `PENDING` offer per company per listing; add a unique, required `offer_id` to `booking` in a new migration; verify the DB rejects a second pending offer from one company and a second booking for one offer
- [x] 5.2a Consolidate shared code before the offer endpoints, with no behavior change: move the duplicated test helpers (`LISTINGS`, `TODAY`, `fixed_today`, `payload`, `post_listing` with one return contract, `fields`, `force`/`force_status`, `_company`, `_listing`) into shared test fixtures so no test module imports another; share `_UUID_DEFAULT`, `_NOW` and one status-check helper from `app/core/db.py` across the models; fix the stale `TODO(task 5.2)` in `listings/service.py`; verify the full suite passes with the same test count, `ruff` is clean, and `alembic check` reports no drift
- [x] 5.3 Make-offer endpoint, reading the listing with `SELECT ... FOR SHARE` (`with_for_update(read=True)`) held until the offer commits (design decision 4); verify tests for success, price defaulting to the asking price, missing price on an unpriced listing (422), own listing (422), non-open listing (409), expired listing at the boundary day (409), and a second pending offer (409)
- [x] 5.4 Withdraw (offerer) and decline (owner) endpoints; verify tests for each, conflict on a non-pending offer, and 404 for third parties
- [x] 5.5 Offer listing endpoints: the owner lists offers on a listing, a company lists its own offers, with a status filter; verify sealed visibility (404 on others' offers) and that listing and search responses carry no offer count
- [ ] 5.6 Accept endpoint in one async transaction (conditional listing update, offer accepted, other pending offers rejected, booking inserted at the offer's price); verify tests for success, rejection of the others, offerer forbidden, expired listing 409 with nothing changed, and non-pending offer 409; also let the booking company read the `BOOKED` listing (see the TODO in `listings/service.py:get_listing`) and add a test for it
- [ ] 5.7 Concurrency test accepting different offers on one listing in parallel with `asyncio.gather`, each with its own session; verify exactly one succeeds, the others get conflict, and the listing has one accepted offer and one active booking; also race make-offer against accept and against cancel-listing, and verify no `PENDING` offer remains on a `BOOKED` or `CANCELLED` listing; verify `.claude/skills/verify-booking-race/scripts/check.sh` passes with its `design` expectation updated to match the code
- [ ] 5.8 Cancelling a listing rejects its pending offers; verify with a test
- [ ] 5.9 Cancel-booking endpoint for both parties returning the listing to `OPEN`; verify tests for booker, owner and third party (404), that rejected offers stay rejected, and that a new offer can then be made
- [ ] 5.10 Complete endpoint for the owner only; verify tests for owner success and booker forbidden
- [ ] 5.11 List-my-bookings endpoint with status filter; verify both parties see the booking and unrelated companies do not

## 6. Integration and docs

- [ ] 6.0 Leftover review: run `vulture` and a duplicate scan over `app` and `tests`, remove code paths and helpers made obsolete by tasks 5.x (for example `force_status` where real accept, cancel and complete now exist), and record confirmed false positives (routes, validators, model fields) in a vulture allowlist; verify the suite and `ruff` pass and `vulture` reports nothing outside the allowlist
- [ ] 6.1 End-to-end test of the full flow (register two companies, post, search, offer, accept, complete); verify it passes against the Docker Postgres
- [ ] 6.2 Confirm the generated OpenAPI document lists all endpoints and error shape; verify by opening `/docs` and checking the endpoints against the specs
- [ ] 6.3 Run `openspec validate marketplace-core --strict`; verify it reports no errors

## Workflow follow-up

- Archive the change once implemented and merged.
- Follow-up changes: `ci-pipeline`, `aws-deploy`.
