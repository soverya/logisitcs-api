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
- [x] 5.6 Accept endpoint in one async transaction (conditional listing update, offer accepted, other pending offers rejected, booking inserted at the offer's price); verify tests for success, rejection of the others, offerer forbidden, expired listing 409 with nothing changed, and non-pending offer 409; also let the booking company read the `BOOKED` listing (see the TODO in `listings/service.py:get_listing`) and add a test for it
- [x] 5.7 Concurrency test accepting different offers on one listing in parallel with `asyncio.gather`, each with its own session; verify exactly one succeeds, the others get conflict, and the listing has one accepted offer and one active booking; also race make-offer against accept and against cancel-listing, and verify no `PENDING` offer remains on a `BOOKED` or `CANCELLED` listing; verify `.claude/skills/verify-booking-race/scripts/check.sh` passes with its `design` expectation updated to match the code
- [x] 5.8 Cancelling a listing rejects its pending offers; verify with a test
- [x] 5.9 Cancel-booking endpoint for both parties returning the listing to `OPEN`; verify tests for booker, owner and third party (404), that rejected offers stay rejected, and that a new offer can then be made
- [x] 5.10 Complete endpoint for the owner only; verify tests for owner success and booker forbidden
- [x] 5.11 List-my-bookings endpoint with status filter; verify both parties see the booking and unrelated companies do not

## 6. Integration and docs

- [x] 6.0 Leftover review: run `vulture` and a duplicate scan over `app` and `tests`, remove code paths and helpers made obsolete by tasks 5.x (for example `force_status` where real accept, cancel and complete now exist), and record confirmed false positives (routes, validators, model fields) in a vulture allowlist; verify the suite and `ruff` pass and `vulture` reports nothing outside the allowlist
- [x] 6.1 End-to-end test of the full flow (register two companies, post, search, offer, accept, complete); verify it passes against the Docker Postgres
- [x] 6.2 Confirm the generated OpenAPI document lists all endpoints and error shape; verify by opening `/docs` and checking the endpoints against the specs
- [x] 6.3 Run `openspec validate marketplace-core --strict`; verify it reports no errors

## 7. Frontend workaround removers

- [ ] 7.1 Embedded company summary `{id, name, country}` on listings (read, search, own listings), offers (`offerer_company`) and bookings (`owner_company`, `booker_company`), loaded without per-row queries (design decision 14); verify tests for each response and a query-count test that a 20-row page issues a fixed number of queries
- [ ] 7.2 Own-listings endpoint (`GET /api/v1/listings/mine`) with every status including expired `OPEN`, multi-status filter and cursor pagination; verify tests for all statuses, the filter, other companies excluded, and stable pages over duplicate `created_at`
- [ ] 7.3 `booking_id` on offers that are `ACCEPTED`, absent otherwise; verify tests after accept and after the booking is cancelled (still the same booking id)

## 8. Sessions and performance

- [ ] 8.1 Migration and model for `refresh_token` (hashed token, user, expiry, revoked_at); sign-in sets the `httpOnly`, `Secure` cookie; verify the migration applies and a sign-in test sees the cookie attributes and a stored hash, never the raw token
- [ ] 8.2 Refresh endpoint with rotation and reuse detection; verify tests for valid, expired, revoked, missing, and reuse of a replaced token revoking all the user's tokens
- [ ] 8.3 Sign-out endpoint revoking the token and clearing the cookie; verify tests with and without a cookie and that the token no longer refreshes
- [ ] 8.4 Embedded listing summary on offers and bookings (design decision 14); verify tests for both and the query-count test from 7.1
- [ ] 8.5 `GET /api/v1/bookings/{booking_id}`; verify tests for owner, booker, and third party (404)
- [ ] 8.6 Cursor pagination on offers on a listing, my offers and my bookings (design decision 7); verify stable-page tests over duplicate `created_at` and the page-size cap
- [ ] 8.7 `changed_since` filter and `server_time` in offer and booking list responses, and confirm `updated_at` changes on every status update (design decision 16); verify tests that only rows changed after the given time return, including a status change by the other party
- [ ] 8.8 CORS from `CORS_ALLOWED_ORIGINS` with credentials, and `REFRESH_COOKIE_SAMESITE` (design decision 15); verify tests that an allowed origin gets CORS headers, an unknown origin does not, and empty settings send none

## 9. Account features

- [ ] 9.1 Mail sender interface with a logging sender for development and a recording sender for tests; verify a test reads a sent message from the recording sender
- [ ] 9.2 Migration and model for `password_reset`; reset-request and reset-confirm endpoints (design decision 6); verify tests for registered and unknown email giving identical responses, valid token, used token, expired token (injected clock), and refresh tokens revoked after reset
- [ ] 9.3 Migration and model for `invite`; invite, accept-invite and list-company-users endpoints; drop the one-user-per-company constraint; verify tests for invite sent, email already registered, accept, used and expired invite, and that a second user acts for the company (cancels a colleague's listing)
- [ ] 9.4 Migration adding VAT code, registration code, address and phone to `company`; edit-own-profile endpoint (country not editable); verify tests for update, validation errors, and that `/me` returns the new values

## 10. Market overview

- [ ] 10.1 Multi-value `origin_country` and `destination_country` search filters; verify tests for several countries, a single country, and an invalid code in the list, and that pagination still holds
- [ ] 10.2 Country table endpoint (`GET /api/v1/stats/countries`) as one grouped query (design decision 17); verify the example from the spec, exclusion of non-bookable and expired listings at the boundary day, and an `EXPLAIN` on seeded data using an index

## 11. Company profiles and payment reports

- [ ] 11.1 Company search endpoint (name partial, registration code exact, cursor pagination); verify tests for both matches, short query, and stable pages
- [ ] 11.2 Company profile endpoint with member-since and report counts and no user data; verify tests for the fields, no emails, and unknown id (404)
- [ ] 11.3 Migration and model for `payment_report`; create endpoint requiring a shared booking (design decision 18); verify tests for success, no shared booking from either side, self-report, invalid amount and dates
- [ ] 11.4 List reports against a company and mark-paid by the reporter only; verify tests for listing, reporter marks paid, reported company forbidden, already paid (409), and profile counts updating

## 12. Product decisions before specs

- [ ] 12.1 Decide transport modes (`mode` filter; sea and air load fields) per design Open Questions; verify the decision is recorded in `design.md` and the `listings` and `listing-search` specs gain requirements, then add implementation tasks here
- [ ] 12.2 Decide debt collection claims (file storage, limits, who handles them); verify as in 12.1 with a new spec
- [ ] 12.3 Decide chat scope and transport (listing/booking threads, public room moderation, SSE or WebSockets); verify as in 12.1 with a new spec
- [ ] 12.4 Decide whether forum, news and legal advice belong in this API; verify the decision is recorded in `design.md`, and either a spec is added or the items move to out of scope in `proposal.md`

## 13. Integration and docs (second pass)

- [ ] 13.1 Extend the end-to-end test: refresh and sign out, a colleague invited and acting, own listings, embedded summaries, `booking_id`, a payment report; verify it passes against the Docker Postgres
- [ ] 13.2 Update `docs/api-contract.md` (remove the CORS and refresh gaps, document new endpoints and paginated list shapes) and recheck `/docs`; verify every spec requirement maps to a documented endpoint
- [ ] 13.3 Run `.claude/skills/verify-booking-race/scripts/check.sh` and `vulture`; verify both pass
- [ ] 13.4 Run `openspec validate marketplace-core --strict`; verify it reports no errors

## Workflow follow-up

- Archive the change once sections 7 to 13 are implemented and merged.
- Follow-up changes: `ci-pipeline`, `aws-deploy`.
