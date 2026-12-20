# Logistics API: contract for frontend

This document covers every route the API serves, the data each route takes and returns, and the errors to handle. It describes the code on `main` at commit `168da17`.

The live, machine-readable version is the OpenAPI schema at `GET /openapi.json`, with interactive docs at `/docs`. If this file and `/openapi.json` disagree, `/openapi.json` is correct.

## Basics

| | |
|---|---|
| Base URL (local) | `http://localhost:8000` |
| API prefix | `/api/v1` (everything except `/health`) |
| Format | JSON request and response bodies, UTF-8 |
| Auth | `Authorization: Bearer <access_token>` on every route except register, sign-in and health |
| IDs | UUID strings |
| Dates | `pickup_from`, `pickup_to`, `date_from`, `date_to` are `YYYY-MM-DD`. "Today" is the current date in UTC. |
| Timestamps | `created_at`, `expires_at` are ISO 8601 with a timezone |
| Money | Integer **euro cents** in `price_minor` (`125000` = €1,250.00). `currency` is always `"EUR"`. |
| Decimals | `volume_m3` and `loading_meters` are returned as **strings** (`"12.50"`). You can send them as numbers or strings. |
| Country codes | ISO 3166-1 alpha-2. Lower case is accepted and stored as upper case (`"pl"` becomes `"PL"`). |

> **CORS:** the API sends no CORS headers yet. A browser app served from a different origin needs a dev proxy, or CORS has to be added to the API first.

## Domain in one paragraph

A **company** (with one or more **users**) posts **listings**: either cargo that needs transport (`CARGO`) or spare truck space (`CAPACITY`), for a route, with an optional asking price. Other companies make sealed **offers** on an open listing. The listing owner accepts one offer, which creates a **booking** and closes the listing's other offers. Either party can cancel the booking, which reopens the listing. Only the listing owner can mark a booking completed.

### Status lifecycles

**Listing**

```
OPEN ──accept offer──▶ BOOKED ──complete booking──▶ COMPLETED
  │                      │
  │                      └──cancel booking──▶ OPEN
  └──cancel listing──▶ CANCELLED
```

`COMPLETED` and `CANCELLED` are final. The API changes status only through these actions. No request body can set it.

**Offer:** `PENDING` → `ACCEPTED` (owner accepted it) · `DECLINED` (owner refused it) · `WITHDRAWN` (offerer took it back) · `REJECTED` (closed automatically because another offer was accepted or the listing was cancelled). Only `PENDING` offers can change.

An offer stays `REJECTED` even if the booking is later cancelled and the listing reopens. The company has to make a new offer.

**Booking:** `ACTIVE` → `CANCELLED` (either party; listing goes back to `OPEN`) or `COMPLETED` (listing owner only; listing becomes `COMPLETED`).

### Who can see what

The API returns `404` for things your company may not see. It does not return `403` for them, so a `404` can mean "exists but hidden".

- **Listings:** an `OPEN` listing is visible to every company. Any other listing is visible only to its owner and to the company holding (or that completed) its booking.
- **Offers are sealed:** only the company that made an offer and the listing owner can see it. Only the owner can list the offers on a listing.
- **Bookings:** only the booking company and the listing owner can see them.

## Errors

Every error response has this shape:

```json
{
  "error": {
    "code": "listing_not_open",
    "message": "Only an OPEN listing can be edited.",
    "details": []
  }
}
```

- `code` is stable and machine-readable. Branch on it, not on `message`.
- `message` is readable text, but it is not written for end users.
- `details` is filled only for `422`. It has one entry for each invalid field: `{ "field": "origin.country", "location": "body" | "query" | "path", "message": "..." }`. Use `field` to put the error next to the matching form input.

| Status | `code` values | Meaning |
|---|---|---|
| 401 | `not_authenticated`, `invalid_token`, `token_expired`, `invalid_credentials` | No token, a bad or expired token, or a wrong email or password at sign-in. Send the user to sign-in. |
| 403 | `forbidden` | You can see the resource, but your company may not perform this action (for example, the offerer tries to accept its own offer). |
| 404 | `not_found` | Does not exist, or your company may not see it. |
| 409 | `email_already_registered`, `listing_not_open`, `listing_expired`, `pending_offer_exists`, `offer_not_pending`, `booking_not_active`, `illegal_status_transition` | The resource is not in a state that allows this action. Refetch it and show its current state. |
| 422 | `validation_error` | Invalid input. See `details`. |

## Endpoints at a glance

| Method | Path | Auth | Success | Purpose |
|---|---|---|---|---|
| GET | `/health` | no | 200 | Liveness check |
| POST | `/api/v1/auth/register` | no | 201 | Create a company and its first user |
| POST | `/api/v1/auth/token` | no | 200 | Sign in and get an access token |
| GET | `/api/v1/me` | yes | 200 | Current user and company |
| POST | `/api/v1/listings` | yes | 201 | Create a listing |
| GET | `/api/v1/listings` | yes | 200 | Search open listings (paginated) |
| GET | `/api/v1/listings/{listing_id}` | yes | 200 | Read one listing |
| PATCH | `/api/v1/listings/{listing_id}` | yes | 200 | Edit your open listing |
| POST | `/api/v1/listings/{listing_id}/cancel` | yes | 200 | Cancel your open listing |
| POST | `/api/v1/listings/{listing_id}/offers` | yes | 201 | Make an offer on a listing |
| GET | `/api/v1/listings/{listing_id}/offers` | yes | 200 | Offers on your listing |
| GET | `/api/v1/offers` | yes | 200 | Offers your company made |
| GET | `/api/v1/offers/{offer_id}` | yes | 200 | Read one offer |
| POST | `/api/v1/offers/{offer_id}/withdraw` | yes | 200 | Withdraw your offer |
| POST | `/api/v1/offers/{offer_id}/decline` | yes | 200 | Decline an offer on your listing |
| POST | `/api/v1/offers/{offer_id}/accept` | yes | 201 | Accept an offer; creates a booking |
| GET | `/api/v1/bookings` | yes | 200 | Bookings your company is party to |
| POST | `/api/v1/bookings/{booking_id}/cancel` | yes | 200 | Cancel an active booking |
| POST | `/api/v1/bookings/{booking_id}/complete` | yes | 200 | Mark an active booking completed |

Every authenticated route can return `401`. Every route that takes input can return `422`.

---

## Shared types

```ts
type UUID = string;
type DateString = string;      // "2026-12-24"
type Timestamp = string;       // "2026-12-19T10:15:00.123456Z"

interface Company { id: UUID; name: string; country: string }
interface User    { id: UUID; email: string }

interface Location { city: string; country: string }  // city 1–120 chars, country "PL"

type ListingKind   = "CARGO" | "CAPACITY";
type LoadType      = "LTL" | "FTL";
type ListingStatus = "OPEN" | "BOOKED" | "COMPLETED" | "CANCELLED";
type OfferStatus   = "PENDING" | "ACCEPTED" | "DECLINED" | "WITHDRAWN" | "REJECTED";
type BookingStatus = "ACTIVE" | "CANCELLED" | "COMPLETED";

interface Listing {
  id: UUID;
  company_id: UUID;              // owner; compare with /me company.id
  status: ListingStatus;
  created_at: Timestamp;
  kind: ListingKind;
  load_type: LoadType;
  origin: Location;
  destination: Location;
  weight_kg: number;             // integer
  volume_m3: string | null;      // decimal string, e.g. "33.00"
  pallets: number | null;        // integer
  loading_meters: string | null; // decimal string, e.g. "13.60"
  price_minor: number | null;    // euro cents; null = no asking price
  currency: "EUR";
  pickup_from: DateString;
  pickup_to: DateString;
}

interface Offer {
  id: UUID;
  listing_id: UUID;
  offerer_company_id: UUID;
  status: OfferStatus;
  price_minor: number;           // always set
  currency: "EUR";
  created_at: Timestamp;
}

interface Booking {
  id: UUID;
  listing_id: UUID;
  offer_id: UUID;
  booker_company_id: UUID;       // the company whose offer was accepted
  status: BookingStatus;
  price_minor: number;           // the accepted offer's price
  currency: "EUR";
  created_at: Timestamp;
}
```

---

## Health

### `GET /health`

No auth, and no `/api/v1` prefix. Response `200`: `{ "status": "ok" }`.

## Accounts

### `POST /api/v1/auth/register`

Creates a company and its first user. It does **not** sign the user in. Call `/auth/token` next.

Request:

```json
{
  "company_name": "Baltic Haulage",
  "country": "LT",
  "email": "ops@baltichaulage.example",
  "password": "at-least-10-chars"
}
```

| Field | Rules |
|---|---|
| `company_name` | 1–200 chars, trimmed |
| `country` | two-letter country code |
| `email` | valid email; trimmed and lower-cased |
| `password` | 10–128 chars |

Response `201`: `{ "company": Company, "user": User }`

Errors: `409 email_already_registered`, `422`.

### `POST /api/v1/auth/token`

Request: `{ "email": "...", "password": "..." }`

Response `200`:

```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "expires_at": "2026-12-19T10:45:00Z",
  "expires_in": 1800
}
```

The token lasts 30 minutes by default. There is no refresh endpoint: when a request returns `401 token_expired`, sign in again. There is no logout endpoint either: to sign out, delete the token on the client.

Errors: `401 invalid_credentials` (the same error for an unknown email and a wrong password), `422`.

### `GET /api/v1/me`

Response `200`: `{ "company": Company, "user": User }`

Use `company.id` to tell which listings, offers and bookings belong to the current company.

## Listings

### `POST /api/v1/listings`

Request:

```json
{
  "kind": "CARGO",
  "load_type": "FTL",
  "origin": { "city": "Warsaw", "country": "PL" },
  "destination": { "city": "Riga", "country": "LV" },
  "weight_kg": 18000,
  "volume_m3": 80,
  "pallets": 33,
  "loading_meters": 13.6,
  "price_minor": 125000,
  "currency": "EUR",
  "pickup_from": "2026-12-22",
  "pickup_to": "2026-12-24"
}
```

| Field | Required | Rules |
|---|---|---|
| `kind` | yes | `CARGO` or `CAPACITY` |
| `load_type` | yes | `LTL` or `FTL` |
| `origin`, `destination` | yes | `{city, country}`; destination must differ from origin (city compared case-insensitively) |
| `weight_kg` | yes | integer, 1 – 1,000,000 |
| `volume_m3` | no | > 0, up to 8 digits with at most 2 decimal places |
| `pallets` | no | integer, 1 – 10,000 |
| `loading_meters` | no | > 0, up to 5 digits with at most 2 decimal places |
| `price_minor` | no | integer cents, 1 – 10¹²; omit or `null` for no asking price |
| `currency` | no | only `"EUR"` (the default) |
| `pickup_from`, `pickup_to` | yes | `pickup_to` ≥ `pickup_from`, and `pickup_to` must not be before today (UTC) |

Response `201`: `Listing` with `status: "OPEN"`.

### `GET /api/v1/listings`

Searches listings that can be booked now: `OPEN` and with `pickup_to` today or later. Your own company's listings are included. Every query parameter is optional, and an unknown parameter returns `422`. A misspelt filter is reported as an error, not silently ignored.

| Query param | Type | Meaning |
|---|---|---|
| `origin_country`, `destination_country` | country code | exact match |
| `origin_city`, `destination_city` | string | case-insensitive exact match |
| `kind` | `CARGO` \| `CAPACITY` | |
| `load_type` | `LTL` \| `FTL` | |
| `max_price_minor` | integer cents | price ≤ value; **excludes listings without a price** |
| `min_weight_kg`, `max_weight_kg` | integer | inclusive range |
| `date_from`, `date_to` | date | keeps listings whose pickup window overlaps this range (inclusive) |
| `sort` | `pickup_from` (default) \| `price_minor` \| `created_at` | listings without a price always sort last |
| `direction` | `asc` (default) \| `desc` | |
| `limit` | 1–100, default 20 | page size |
| `cursor` | string | `next_cursor` from the previous page |

Response `200`:

```json
{ "items": [Listing, ...], "next_cursor": "eyJzIjoi..." }
```

**Pagination:** `next_cursor` is `null` on the last page. To get the next page, repeat the request with the same filters, `sort` and `direction`, and add `cursor=<next_cursor>`. The cursor is opaque, so do not parse it. A cursor sent with a different `sort` or `direction` returns `422` (field `cursor`). In that case, start again from the first page.

### `GET /api/v1/listings/{listing_id}`

Response `200`: `Listing`. Errors: `404` if the listing does not exist or your company may not see it (see "Who can see what").

### `PATCH /api/v1/listings/{listing_id}`

Edits **your own `OPEN`** listing. Send only the fields you want to change; the fields and rules are the same as for create. An explicit `null` on an optional field clears it (for example, `"price_minor": null` removes the asking price). Unknown fields, including `status`, return `422`.

The rule that the pickup window cannot be in the past applies only if the request changes `pickup_from` or `pickup_to`.

Response `200`: the updated `Listing`.
Errors: `404` (not found, or not yours), `409 listing_not_open`, `422`.

### `POST /api/v1/listings/{listing_id}/cancel`

No body. Cancels **your own `OPEN`** listing. All of its `PENDING` offers become `REJECTED`.

Response `200`: `Listing` with `status: "CANCELLED"`.
Errors: `404` (not found, or not yours), `409 illegal_status_transition` (the listing is not `OPEN`).

To cancel a `BOOKED` listing, cancel its booking first.

## Offers

### `POST /api/v1/listings/{listing_id}/offers`

Request (both fields optional):

```json
{ "price_minor": 118000, "currency": "EUR" }
```

Omit `price_minor` to offer the listing's asking price. If the listing has no asking price, `price_minor` is required. Unknown fields return `422`.

Response `201`: `Offer` with `status: "PENDING"`.

| Error | When |
|---|---|
| `404 not_found` | listing does not exist or is hidden from you |
| `409 listing_not_open` | listing is not `OPEN` |
| `409 listing_expired` | listing's `pickup_to` is before today |
| `409 pending_offer_exists` | your company already has a `PENDING` offer on this listing (withdraw it first) |
| `422` (`field: listing_id`) | it is your own listing |
| `422` (`field: price_minor`) | no price given and the listing has no asking price |

### `GET /api/v1/listings/{listing_id}/offers?status=PENDING`

Lists all offers on **your own** listing, newest first. `status` is an optional filter.
Response `200`: `{ "items": [Offer, ...] }` (not paginated).
Errors: `404` if the listing is not yours.

### `GET /api/v1/offers?status=PENDING`

Lists the offers your company has made, on any listing, newest first. `status` is an optional filter.
Response `200`: `{ "items": [Offer, ...] }` (not paginated).

### `GET /api/v1/offers/{offer_id}`

Response `200`: `Offer`. Visible only to the offerer and the listing owner. Anyone else gets `404`.

### `POST /api/v1/offers/{offer_id}/withdraw`

No body. The offerer withdraws its own `PENDING` offer.
Response `200`: `Offer` with `status: "WITHDRAWN"`.
Errors: `403` (you are the listing owner, not the offerer), `404`, `409 offer_not_pending`.

### `POST /api/v1/offers/{offer_id}/decline`

No body. The listing owner declines a `PENDING` offer.
Response `200`: `Offer` with `status: "DECLINED"`.
Errors: `403` (you are the offerer), `404`, `409 offer_not_pending`.

### `POST /api/v1/offers/{offer_id}/accept`

No body. The listing owner accepts a `PENDING` offer on its `OPEN` listing. All in one step: the offer becomes `ACCEPTED`, every other `PENDING` offer on the listing becomes `REJECTED`, the listing becomes `BOOKED`, and a booking is created.

Response `201`: **`Booking`**, not `Offer`.

| Error | When |
|---|---|
| `403 forbidden` | you are the offerer, not the listing owner |
| `404 not_found` | offer not found or not visible |
| `409 offer_not_pending` | offer is no longer `PENDING` |
| `409 listing_not_open` | listing is not `OPEN`, or another offer was accepted at the same moment |
| `409 listing_expired` | listing's pickup window has passed |

## Bookings

### `GET /api/v1/bookings?status=ACTIVE`

Lists the bookings your company made and the bookings on your company's listings, newest first. `status` is an optional filter.
Response `200`: `{ "items": [Booking, ...] }` (not paginated).

There is no `GET /bookings/{id}`. Read a booking from the list. A booking's listing can be read with `GET /listings/{listing_id}`.

To tell the two sides apart: if `booker_company_id === me.company.id`, you are the carrier/booker. Otherwise you own the listing.

### `POST /api/v1/bookings/{booking_id}/cancel`

No body. Either party cancels an `ACTIVE` booking. The listing goes back to `OPEN` and can take new offers. Offers that were rejected when the booking was made stay `REJECTED`.
Response `200`: `Booking` with `status: "CANCELLED"`.
Errors: `404` (not found or not a party), `409 booking_not_active`.

### `POST /api/v1/bookings/{booking_id}/complete`

No body. Only the listing owner can do this. The booking becomes `COMPLETED`, and so does the listing.
Response `200`: `Booking` with `status: "COMPLETED"`.
Errors: `403` (you are the booker), `404`, `409 booking_not_active`.

---

## Typical frontend flows

1. **Sign up:** `POST /auth/register` → `POST /auth/token` → store the token → `GET /me`.
2. **Shipper posts cargo:** `POST /listings` → poll `GET /listings/{id}/offers?status=PENDING` → `POST /offers/{id}/accept` (returns the booking) → later `POST /bookings/{id}/complete`.
3. **Carrier finds work:** `GET /listings?origin_country=PL&destination_country=LV&kind=CARGO` → `POST /listings/{id}/offers` → watch `GET /offers` for status changes. If an offer becomes `ACCEPTED`, its booking appears in `GET /bookings`.
4. **Either side backs out:** `POST /bookings/{id}/cancel`.

There are no webhooks or websockets. To see changes, poll the list endpoints.

## Not in the API yet

- Refresh tokens, logout, password reset, and inviting more users to a company
- CORS headers
- Pagination on the offers and bookings lists (only listing search is paginated)
- `GET /bookings/{id}`, and a "my listings" filter on search (search returns only `OPEN` listings, including yours)
