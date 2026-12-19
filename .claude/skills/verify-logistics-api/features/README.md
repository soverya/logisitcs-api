# Logistics API verification map

This directory is the maintained source for verifying the user-facing behavior of the Logistics API. Read this index before driving the API, then use the matching feature file as the recipe.

## Baseline preconditions

- A run started with `$V up` (`V=.claude/skills/verify-logistics-api/scripts/verify.sh`), with `VERIFY_RUN` exported.
- `$V doctor` passes every check, and shows no warning that the code changed since launch.
- The database is empty at migration head. Nothing is seeded, so each journey registers its own companies.
- Never drive the `docker compose` dev stack (ports 5432/8000). Drive only a run you started.

## Driving conventions

- Every call goes through `$V http <step> ...`, `$V token ...` or `$V sql ...`, so each step leaves evidence.
- Register companies with emails on ordinary domains (`ops@baltichaul.lv`). Reserved TLDs such as `.test`, `.example` and `.local` fail validation.
- Use a fresh email per company per run. Re-registering one returns `409 email_already_registered`.
- Compute pickup dates from today's UTC date. Never hard-code them.
- Assert on status codes, `error.code`, and `error.details[].field`. Message text may change.

## Proof and skip reporting

- A mutation is proven by its response, plus a later `GET` and a `$V sql` view of the row.
- A rejected request is proven by its status and `error.code`, plus a read showing nothing changed.
- Record the feature ID with each step name, as in `03-create-listing`.
- States the API cannot reach yet (`BOOKED`, `COMPLETED`; booking and offer endpoints) are reported as not verifiable. Never set them with SQL.

## Feature entry contract

Each feature file starts with an H1 and one paragraph describing the behavior, then exactly four H2s in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.sh`, `Gotchas`.

## Features

- [Accounts](./accounts.md): register a company, sign in, read the current identity, and auth failures.
- [Create a listing](./create-listing.md): post cargo or capacity with a route, size, price and pickup window. Proven end to end when this skill was generated.
- [Manage a listing](./manage-listing.md): read, edit and cancel your own listing, and visibility to other companies.
- [Search listings](./search-listings.md): filter, sort and page through open listings.

## Not yet on the HTTP surface

`bookings` and `offers` have tables (see `app/bookings/models.py`, `app/offers/models.py`) but no routes yet. When their routers land, add a feature file for each and run `/pstack:maintain-verification-skill`.
