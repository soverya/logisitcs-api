# Create a listing

A signed-in company posts a listing. It is either cargo that needs transport (`CARGO`) or spare truck space (`CAPACITY`), with a route, load type, size, an optional fixed price in euro cents, and a pickup window. A new listing starts `OPEN` and belongs to the poster's company.

## Sub-features

- `create-ok` stores a valid listing as `OPEN` and returns it with `id`, `company_id`, `created_at`.
- `create-unpriced` accepts a listing without `price_minor`. It is stored as null.
- `create-past` rejects a window whose `pickup_to` is before today (UTC).
- `create-invalid` rejects bad values: same origin and destination (city case ignored), `pickup_to < pickup_from`, non-positive or oversized weight, a currency other than `EUR`, and a country that is not two letters.
- `create-anon` rejects creation without a token.

## How to get to it (user POV)

- `POST /api/v1/listings` with `Authorization: Bearer <token>` and a JSON body: `kind`, `load_type` (`LTL`/`FTL`), `origin{city,country}`, `destination{city,country}`, `weight_kg`, optional `volume_m3`, `pallets`, `loading_meters`, `price_minor`, `currency` (default `EUR`), `pickup_from`, `pickup_to`.

## Driving it with verify.sh

Preconditions:

- A registered company and its token `T`. Run the Register and Sign in steps from [accounts.md](./accounts.md).
- `FROM=$(date -u -v+3d +%F); TO=$(date -u -v+5d +%F)` (on Linux use `date -u -d +3days +%F`).

- **Create.** Run `L=$($V http 03-create-listing POST /api/v1/listings --token "$T" --data "{\"kind\":\"CARGO\",\"load_type\":\"LTL\",\"origin\":{\"city\":\"Warsaw\",\"country\":\"PL\"},\"destination\":{\"city\":\"Riga\",\"country\":\"LV\"},\"weight_kg\":1200,\"price_minor\":125000,\"pickup_from\":\"$FROM\",\"pickup_to\":\"$TO\"}"); ID=$(echo "$L" | jq -r .id)`. Expect `201`, `status == "OPEN"`, and `currency == "EUR"`.
- **Read back.** Run `$V http 04-read-listing GET /api/v1/listings/$ID --token "$T"`. Expect `200` with the same values.
- **Past window.** Post the same body with `pickup_from`/`pickup_to` set to `2026-01-01`/`2026-01-02`, as step `05-past-pickup`. Expect `422`, with `details[0].field == "pickup_to"`.
- **Same endpoints.** Post with destination `{"city":"warsaw","country":"pl"}`, as step `06-same-route`. Expect `422`, with a detail on `destination`.
- **No token.** Post the valid body without `--token`, as step `07-anon`. Expect `401 not_authenticated`.
- **Stored state.** Run `$V sql 08-db-row "select id, status, origin_city, destination_city, price_minor, company_id from listings"`. Expect exactly one row, the listing from Create, `OPEN`, owned by the company from accounts. The rejected requests left no rows.

## Gotchas

- "Today" is the server's UTC date. Near midnight UTC, a window that ends today in local time may already be in the past.
- `price_minor` is in cents: `125000` is EUR 1,250.00.
- Country codes are upper-cased before validation, so `"pl"` is accepted and stored as `PL`.
