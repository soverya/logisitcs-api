# Manage a listing

The owner reads, edits and cancels its own listing. Other companies can see an `OPEN` listing, but cannot change it. A listing that is not `OPEN` is hidden from them as if it did not exist.

## Sub-features

- `manage-read-own` lets the owner read its listing in any status.
- `manage-read-other` lets another company read an `OPEN` listing, but gives `404` once it is not `OPEN`.
- `manage-edit` makes a partial `PATCH`. Present fields replace stored ones, and an explicit `null` clears an optional field.
- `manage-edit-guard` rejects unknown fields (including `status`) with `422`, and returns `404` to a non-owner.
- `manage-edit-closed` rejects an edit to a non-`OPEN` listing with `409 listing_not_open`.
- `manage-cancel` moves `OPEN` → `CANCELLED`.
- `manage-cancel-twice` rejects cancelling a `CANCELLED` listing with `409 illegal_status_transition`.

## How to get to it (user POV)

- `GET /api/v1/listings/{id}`
- `PATCH /api/v1/listings/{id}` with any subset of the create fields.
- `POST /api/v1/listings/{id}/cancel`

## Driving it with verify.sh

Preconditions:

- Company A with token `TA` owns an `OPEN` listing `ID`. Follow [create-listing.md](./create-listing.md) through Create.
- Company B is registered with another email, with token `TB`.

- **Other reads open.** Run `$V http 10-b-reads GET /api/v1/listings/$ID --token "$TB"`. Expect `200`.
- **Edit.** Run `$V http 11-edit PATCH /api/v1/listings/$ID --token "$TA" --data '{"price_minor":99000,"pallets":4}'`. Expect `200`, `price_minor == 99000`, `pallets == 4`, and every other field unchanged.
- **Clear optional.** Run `$V http 12-clear PATCH /api/v1/listings/$ID --token "$TA" --data '{"pallets":null}'`. Expect `200` and `pallets == null`.
- **Status not editable.** Run `$V http 13-edit-status PATCH /api/v1/listings/$ID --token "$TA" --data '{"status":"BOOKED"}'`. Expect `422`, with a detail on `status`.
- **Non-owner edit.** Run `$V http 14-b-edits PATCH /api/v1/listings/$ID --token "$TB" --data '{"price_minor":1}'`. Expect `404 not_found`.
- **Cancel.** Run `$V http 15-cancel POST /api/v1/listings/$ID/cancel --token "$TA"`. Expect `200` and `status == "CANCELLED"`.
- **After cancel.** Run step `16-cancel-again`, which cancels again: expect `409 illegal_status_transition`. Run `17-edit-closed`, which PATCHes the price: expect `409 listing_not_open`. Run `18-b-reads-closed`, a GET with `TB`: expect `404`. Run `19-a-reads-closed`, a GET with `TA`: expect `200` and `CANCELLED`.
- **Stored state.** Run `$V sql 20-db-row "select status, price_minor, pallets from listings where id = '$ID'"`. Expect `CANCELLED | 99000 | null`.

## Gotchas

- Hidden listings return `404`, not `403`, by design. Do not report that as a bug.
- `BOOKED` and `COMPLETED` cannot be reached over HTTP until the bookings endpoints exist. Report the paths that need them as not verifiable.
- An edit that does not touch the pickup dates is allowed even after the window has passed. Only date edits are checked against today.
