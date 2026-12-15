# Tasks

## 1. Project skeleton

- [ ] 1.1 Create the Python project with `uv`, FastAPI app factory and `GET /health`; verify `uv run pytest` passes a health-check test
- [ ] 1.2 Add `ruff` config and verify `ruff check` and `ruff format --check` pass
- [ ] 1.3 Add Dockerfile and `docker-compose.yml` with the API and PostgreSQL; verify `docker compose up` serves `/health` with HTTP 200
- [ ] 1.4 Add settings from environment variables and a `.env.example`; verify the app fails fast with a clear error when required settings are missing
- [ ] 1.5 Set up Alembic and a test fixture that runs migrations against a Postgres test database; verify a trivial migration applies and rolls back
- [ ] 1.6 Write README sections for running, testing and the layout; verify the commands run as written

## 2. Accounts

- [ ] 2.1 Migration and models for `company` and `user`; verify the migration applies and email is unique
- [ ] 2.2 Registration endpoint with validation and password hashing; verify tests for success, duplicate email, weak password
- [ ] 2.3 Sign-in endpoint issuing a token with expiry; verify tests for valid, wrong password and unknown email return the same error
- [ ] 2.4 Authentication dependency and `GET /me`; verify tests for missing, invalid and expired token, and that `/health`, register and sign-in stay public

## 3. Listings

- [ ] 3.1 Migration and models for `listing` (kind, load type, route, size fields, `price_minor`, `currency`, pickup window, status); verify migration and DB check constraints reject non-positive weight and price
- [ ] 3.2 Create-listing endpoint with validation rules from the spec; verify tests for CARGO, CAPACITY, bad size, same origin and destination, past or inverted window
- [ ] 3.3 Status transition function with the allowed moves; verify a table-driven test covers every allowed and several illegal transitions
- [ ] 3.4 Read, edit and cancel endpoints with company ownership and visibility rules; verify tests for 404 on other companies' non-open listings, edit only while `OPEN`, and cancel

## 4. Listing search

- [ ] 4.1 Search endpoint with open and not-expired filtering; verify tests that booked, cancelled and expired listings are excluded
- [ ] 4.2 Route filters (country, city, case-insensitive) and attribute filters (kind, load type, max price, min weight, date overlap); verify one test per filter and for invalid values
- [ ] 4.3 Sorting and cursor pagination with `(sort key, id)` ordering; verify a test with duplicate sort values shows no skipped or repeated rows across pages, and the page-size cap is enforced
- [ ] 4.4 Add indexes for the common search path and verify with `EXPLAIN` that the default route search uses an index on seeded data

## 5. Bookings

- [ ] 5.1 Migration and model for `booking` with partial unique index allowing one `ACTIVE` booking per listing; verify the DB rejects a second active booking
- [ ] 5.2 Book endpoint using the conditional update inside one transaction; verify tests for success, own listing, non-open listing, and price copied to the booking
- [ ] 5.3 Concurrency test with parallel booking requests for one listing; verify exactly one succeeds, the others get conflict, and one active booking exists
- [ ] 5.4 Cancel-booking endpoint for both parties returning the listing to `OPEN`; verify tests for booker, owner and third party (404)
- [ ] 5.5 Complete endpoint for the owner only; verify tests for owner success and booker forbidden
- [ ] 5.6 List-my-bookings endpoint with status filter; verify both parties see the booking and unrelated companies do not

## 6. Integration and docs

- [ ] 6.1 End-to-end test of the full flow (register two companies, post, search, book, complete); verify it passes against the Docker Postgres
- [ ] 6.2 Confirm the generated OpenAPI document lists all endpoints and error shape; verify by opening `/docs` and checking the endpoints against the specs
- [ ] 6.3 Run `openspec validate marketplace-core --strict`; verify it reports no errors

## Workflow follow-up

- Archive the change once implemented and merged.
- Follow-up changes: `ci-pipeline`, `aws-deploy`.
