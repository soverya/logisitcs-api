# Logistics API

A B2B freight marketplace API. Companies post **listings** — cargo that needs transport, or spare truck capacity — for a route such as Warsaw → Riga, with load type (LTL/FTL), size and an optional asking price in EUR. Other companies make sealed **offers**, at the asking price or their own. The listing owner accepts one, which creates a **booking**; either party can cancel it, and the owner marks it completed.

Stack: Python 3.13, FastAPI (async), SQLAlchemy 2 + asyncpg, Alembic, PostgreSQL, Docker. Dependencies are managed with [uv](https://docs.astral.sh/uv/).

The scope and design live in [openspec/changes/marketplace-core](openspec/changes/marketplace-core): `proposal.md` (why), `specs/` (behavior), `design.md` (decisions), `tasks.md` (progress).

## Run

Start the API and PostgreSQL in Docker:

```bash
docker compose up --build
curl http://localhost:8000/health   # {"status":"ok"}
```

Interactive API docs are at <http://localhost:8000/docs>.

The compose stack does not run migrations yet. To apply them, or to run the API from your machine with reload:

```bash
cp .env.example .env                # then edit the secret if you like
docker compose up -d db --wait      # PostgreSQL only
uv sync
uv run alembic upgrade head
uv run uvicorn --factory app.main:create_app --reload
```

Configuration comes from environment variables (or `.env`): `DATABASE_URL` must use the `postgresql+asyncpg://` scheme and `JWT_SECRET` must be at least 32 characters. The app refuses to start otherwise. See [.env.example](.env.example).

## Test

Tests run against a real PostgreSQL, because the concurrent-booking guarantee cannot be tested on SQLite. Start the database, then:

```bash
docker compose up -d db --wait
uv run pytest
uv run ruff check
uv run ruff format --check
uv run vulture                      # dead code; false positives live in vulture_allowlist.py
```

The tests use a separate `logistics_test` database (override with `TEST_DATABASE_URL`). It is created if missing and rebuilt from the migrations at the start of every run.

## Migrations

```bash
uv run alembic upgrade head                      # apply
uv run alembic downgrade -1                      # roll back one step
uv run alembic revision --autogenerate -m "msg"  # new migration from the models
```

## Layout

```
app/
  main.py        app factory: create_app()
  core/          settings, database session, clock, error handling, health check
  accounts/      companies and users, sign-in
  listings/      listings and search
  offers/        offers: make, withdraw, decline, accept; cancelling a listing
  bookings/      bookings: list, cancel, complete
migrations/      Alembic environment (async) and versions
tests/           pytest, async, against PostgreSQL
openspec/        specs, design and task list for each change
```

Each capability package holds `router.py` (HTTP only), `service.py` (rules and queries), `models.py` and `schemas.py`. Dependencies point one way: `offers` may use `bookings` and `listings`, and `bookings` may use `listings`, never the reverse. The one exception: reading a listing checks the `booking` table, so the booking company can see a `BOOKED` listing (design decision 2).
