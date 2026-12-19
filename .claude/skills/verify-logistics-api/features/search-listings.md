# Search listings

A signed-in company searches the marketplace for listings it could book now: `OPEN` listings whose last pickup day is today or later. It can narrow by route, kind, load type, price, weight and pickup dates, sort, and page through the results with a cursor.

## Sub-features

- `search-visible` returns only `OPEN` listings with `pickup_to` ≥ today. Cancelled listings never appear.
- `search-filter` filters on `origin_country`, `origin_city`, `destination_country`, `destination_city` (cities ignore case), `kind`, `load_type`, `max_price_minor` (which leaves out unpriced listings), `min_weight_kg`/`max_weight_kg`, and `date_from`/`date_to` (window overlap, inclusive).
- `search-sort` sorts by `pickup_from` (default), `price_minor` or `created_at`, with `direction` `asc` (default) or `desc`. Unpriced listings sort last in both directions.
- `search-page` pages with `limit` (1–100, default 20) and `next_cursor`, with no skipped or repeated rows.
- `search-invalid` rejects unknown parameters, reversed ranges, and a cursor reused under a different sort, all with `422`.

## How to get to it (user POV)

- `GET /api/v1/listings?<filters>&sort=&direction=&limit=&cursor=` with a bearer token. The response is `{"items":[...],"next_cursor": string|null}`.

## Driving it with verify.sh

Preconditions:

- Company A with token `TA`. Post five listings with [create-listing.md](./create-listing.md):
  - L1: Warsaw→Riga, CARGO, LTL, 1200 kg, price 125000
  - L2: Warsaw→Riga, CARGO, FTL, 20000 kg, price 300000
  - L3: Berlin→Vilnius, CAPACITY, LTL, 500 kg, no price
  - L4: Warsaw→Tallinn, CARGO, LTL, 800 kg, price 90000
  - L5: Warsaw→Riga, CARGO, LTL, 1000 kg, price 110000, cancelled through `/cancel`
- Pickup windows: a few days out, staggered so `pickup_from` differs.

- **Visible only.** Run `$V http 30-all GET "/api/v1/listings" --token "$TA"`. Expect 4 items, with no L5.
- **Route filter.** Run `$V http 31-route GET "/api/v1/listings?origin_city=warsaw&destination_country=lv" --token "$TA"`. Expect L1 and L2.
- **Price cap.** Run `$V http 32-price GET "/api/v1/listings?max_price_minor=130000" --token "$TA"`. Expect L1 and L4. L3, which has no price, is excluded.
- **Price sort.** Run `$V http 33-sort GET "/api/v1/listings?sort=price_minor&direction=desc" --token "$TA"`. Expect the order L2, L1, L4, L3. With `direction=asc`: L4, L1, L2, L3.
- **Paging.** Run `$V http 34-page1 GET "/api/v1/listings?limit=2" --token "$TA"`. Expect 2 items and a non-null `next_cursor`. Fetch `?limit=2&cursor=<next_cursor>` as `35-page2` (URL-encode the cursor with `jq -rn --arg c "$C" '$c|@uri'`). Expect the other 2 items, with no overlap, and `next_cursor == null`.
- **Cursor misuse.** Reuse the page-1 cursor with `sort=price_minor`, as `36-bad-cursor`. Expect `422` with a detail on `cursor`.
- **Unknown filter.** Run `$V http 37-typo GET "/api/v1/listings?orign_city=Warsaw" --token "$TA"`. Expect `422`.
- **Stored state.** Run `$V sql 38-rows "select origin_city, destination_city, status, price_minor, pickup_from from listings order by pickup_from"`. Expect all 5 rows, with L5 `CANCELLED`.

## Gotchas

- Search requires a token even though it shows other companies' listings.
- A listing whose window has ended drops out of search, but its owner can still read it. To test this you need a listing created before its window passed. You cannot create one with a past window, so report it as not verifiable in a single run.
- `limit` above 100 is a `422`, not a clamp.
