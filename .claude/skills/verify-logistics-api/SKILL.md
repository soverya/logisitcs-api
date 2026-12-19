---
name: verify-logistics-api
description: Drive the Logistics API (FastAPI freight marketplace) over real HTTP against a throwaway PostgreSQL, the way a client company would, and capture request/response and database evidence. Use to prove a change to accounts, listings, search, or later bookings/offers works in the running app, not just in pytest.
---

# Verify the Logistics API

The user-facing surface is the HTTP JSON API under `/api/v1` (plus `/health` and the OpenAPI docs at `/docs`). There is no UI. A "user" is a client company's integration: it registers, signs in for a bearer token, and calls endpoints. You prove behavior by calling those endpoints and checking both the response and the stored row.

Everything goes through one helper: `.claude/skills/verify-logistics-api/scripts/verify.sh` (run from anywhere in the repo; below, `V` is that path). Recipes for each feature are in [features/README.md](features/README.md). Read the matching feature file before driving.

## Launch

```bash
V=.claude/skills/verify-logistics-api/scripts/verify.sh
$V up                     # prints RUN_ID, API_URL, EVIDENCE, and an export line
export VERIFY_RUN=<RUN_ID>  # pin later commands to this run
```

`up` does, in order:

1. Start `postgres:17` in a container named `logistics-verify-<RUN_ID>`, with an empty tmpfs data dir and a random loopback host port.
2. Wait until a TCP query to the `logistics` database succeeds. `pg_isready` passes too early, while init scripts still run.
3. Run `uv sync --frozen`, then `alembic upgrade head`. The log goes to `EVIDENCE/00-migrate.log`.
4. Start `.venv/bin/uvicorn --factory app.main:create_app` on a free loopback port. `DATABASE_URL` and `JWT_SECRET` are passed in the environment, which overrides any `.env`.
5. Wait for `GET /health` to return `{"status":"ok"}`.

Ready means `up` printed `export VERIFY_RUN=...`, and the database is at migration head with no data. It is not seeded, so each journey creates its own companies and listings.

Takes ~10–20 s. Needs Docker running and `uv`. It never touches the dev stack from `docker compose` (ports 5432/8000, volume `pgdata`).

## Doctor

```bash
$V doctor
```

Read-only. Run it before driving and whenever anything looks off. It checks that the API PID is alive and owns the port, `/health` is ok, the OpenAPI title is `Logistics API`, the DB container is running, and `alembic_version` equals `alembic heads`. It warns if `app/` or `migrations/` changed since launch. The API runs without reload, so after a code change run `down` and then `up`.

## Drive

```bash
$V http <step> <METHOD> <PATH> [--token T] [--data JSON]   # prints body; "HTTP <code>" on stderr
$V token <step> <email> <password>                        # prints only the access token
$V sql <step> "SELECT ..."                                # read-only transaction against the run's DB
```

- `<step>` names the evidence file. Use a numbered prefix per journey, such as `03-create-listing`.
- Paths are the real routes: `/api/v1/auth/register`, `/api/v1/auth/token`, `/api/v1/me`, `/api/v1/listings`, `/api/v1/listings/{id}`, `/api/v1/listings/{id}/cancel`, `/health`.
- Errors always have the shape `{"error":{"code","message","details":[{"field","location","message"}]}}`. Assert on `error.code` and `details[].field`, not on message text.
- Dates are checked against today in UTC. Compute them, as in `FROM=$(date -u -v+3d +%F)` (macOS) or `date -u -d +3days +%F` (GNU). Never hard-code future dates.
- `sql` refuses anything that does not start with `SELECT`/`WITH`, and runs inside `BEGIN READ ONLY … ROLLBACK`. Tables: `companies`, `users`, `listings`, `bookings`, `offers`, `alembic_version`.
- Several runs can be up at once. Each has its own ports and container. Set `VERIFY_RUN` explicitly when more than one is up (`$V list`).

## Evidence

Everything goes to `.verify/evidence/<RUN_ID>/` (gitignored):

- `<step>.http.txt`: the request line, body, and status, and the pretty-printed response. The request's bearer token is written as `<token>`. A sign-in response still contains its token, which is valid only for this run's throwaway secret.
- `<step>.sql.txt`: the query and its rows.
- `00-migrate.log`, plus `api.log` (server log, copied at `down`).

Proof standards:

- Use the real client path: register → sign in → call the endpoint with the token. Never insert rows with SQL or call service functions to set up state. If a state cannot be reached over HTTP yet (e.g. `BOOKED`), say so and report the journey as not verifiable. Do not fake it.
- Capture the action and the resulting state. A 2xx response alone is not proof. Follow it with a read: `GET` the resource, and `sql` the row for any mutation.
- Check the rules from the outside too: a forbidden or invalid request returns the documented `error.code`, and the row is unchanged afterward.
- Report which feature IDs and entry points you covered (see the feature files), and list any you skipped, with the reason.

## Cleanup

```bash
$V down     # stops this run's uvicorn (by its recorded PID) and removes its DB container
$V list     # any run still listed as "up" was not cleaned up
```

`down` kills only the recorded PID, and only while it is still this run's uvicorn. It never kills by name, and it never stops the `docker compose` stack. The database is a tmpfs, so all run data goes with the container. The evidence in `.verify/evidence/<RUN_ID>/` is kept. Run `down` after a failed attempt too. Delete old evidence directories by hand when you no longer need them.
