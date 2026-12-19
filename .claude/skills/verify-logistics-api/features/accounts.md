# Accounts

A company registers with one user, signs in with that user's email and password to get a bearer token, and uses the token to see who it is. Every other endpoint requires the token.

## Sub-features

- `acct-register` creates a company and its first user. Country codes and emails are normalized.
- `acct-duplicate` rejects a second registration with the same email (any letter case).
- `acct-signin` exchanges an email and password for `access_token`, `expires_at` and `expires_in`.
- `acct-signin-bad` rejects a wrong password or an unknown email with the same error.
- `acct-me` returns the token's company and user.
- `acct-unauth` rejects a missing or garbled token.

## How to get to it (user POV)

- `POST /api/v1/auth/register` with `company_name`, `country`, `email`, `password` (10–128 chars).
- `POST /api/v1/auth/token` with `email`, `password`.
- `GET /api/v1/me` with `Authorization: Bearer <token>`.

## Driving it with verify.sh

Preconditions:

- `$V doctor` passes. No company is registered with `ops@baltichaul.lv` in this run.

- **Register.** Run `$V http 01-register POST /api/v1/auth/register --data '{"company_name":"Baltic Haul","country":"lv","email":"Ops@BalticHaul.lv","password":"verify-pass-123"}'`. Expect `201`, with `company.country == "LV"` and `user.email == "ops@baltichaul.lv"`.
- **Duplicate.** Run the same request as step `02-register-again`, with the email as `OPS@baltichaul.lv`. Expect `409` and `error.code == "email_already_registered"`.
- **Sign in.** Run `T=$($V token 03-sign-in ops@baltichaul.lv verify-pass-123)`. A token prints. The evidence shows `200`, with `token_type: "bearer"` and `expires_in` > 0.
- **Bad password.** Run `$V http 04-sign-in-bad POST /api/v1/auth/token --data '{"email":"ops@baltichaul.lv","password":"wrong-pass-123"}'`. Expect `401` and `error.code == "invalid_credentials"`. An unknown email gives the same code.
- **Who am I.** Run `$V http 05-me GET /api/v1/me --token "$T"`. Expect `200`, with the company and user ids from step 01.
- **No token.** Run `$V http 06-me-anon GET /api/v1/me`. Expect `401 not_authenticated`. With `--token garbage`, expect `401 invalid_token`.
- **Stored state.** Run `$V sql 07-accounts "select c.name, c.country, u.email from companies c join users u on u.company_id = c.id"`. Expect exactly one row. The password must not appear in plain text in any column.

## Gotchas

- `.test`, `.example` and other reserved domains fail email validation with `422`, before any account logic runs.
- `token_expired` needs a token older than `ACCESS_TOKEN_MINUTES` (30 by default). It cannot be proven quickly over HTTP, so report it as skipped.
- The `users` table may have more columns than the query uses. Check the real schema with `$V sql x "select column_name from information_schema.columns where table_name='users'"`.
