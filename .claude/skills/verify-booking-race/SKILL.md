---
name: verify-booking-race
description: Model-check (TLA+/TLC) the listing / offer / booking lifecycle in logistics-api under concurrent requests. It covers exactly one winning offer, one ACTIVE booking per listing, no PENDING offer on a listing that is not OPEN, and REJECTED being final. Use before and after any change to listing status transitions, cancel_listing, or the offer and booking endpoints, and whenever a change touches locking or the bookings/offers unique indexes.
---

# Verify the booking race

Tests check the interleavings someone wrote down. This check explores every interleaving of a fixed set of concurrent requests on one listing, and checks the promises below in every reachable committed state.

## The promise and the harm

- **Promise:** a listing ends up with at most one deal, and the offer list tells the truth. At most one `ACTIVE` booking per listing. The listing is `BOOKED` exactly when it has an `ACTIVE` booking. An offer is `PENDING` only while its listing is `OPEN`. `REJECTED` never changes back.
- **Harm if broken:** two carriers both believe they won the same load. Or an offer stays `PENDING` on a cancelled or booked listing, and can later be accepted against the owner's intent (spec: "REJECTED is final … does not revive old ones").

## Run it

```bash
.claude/skills/verify-booking-race/scripts/check.sh            # design (the code), ~10 s
.claude/skills/verify-booking-race/scripts/check.sh mutants    # deliberate breaks; each must be caught
OFFERS=3 .claude/skills/verify-booking-race/scripts/check.sh design   # wider bound, ~6 min
```

Needs Docker and `uv`. TLC v1.8.0 (`tools/tla2tools.jar`, sha256-pinned, downloaded on first run, gitignored) runs inside `eclipse-temurin:21-jre` pinned by digest. No local Java is needed. Exit `0` means every result matched the expectation recorded in `expect()` in `scripts/check.sh`. Full TLC output, with counterexample traces, goes to `.verify/booking-race/<config>.out`.

Each run first regenerates `FromCode.tla` from the real code with `scripts/extract_from_code.py`. It contains `AllowedTransitions` from `app/listings/service.py::_ALLOWED_TRANSITIONS`, and `OneActiveBookingIndex` from `app/bookings/models.py`. So a change to either one is checked automatically.

**Read every result with the pstack `/statechart` skill** (`/pstack:statechart`). For a violation, it tells the shortest counterexample path in plain words. For a pass, it charts how the system moves between states.

## Configurations

| Config | What it assumes | Expected |
|---|---|---|
| `design` | The code and design.md decision 4: make-offer reads the listing with `SELECT … FOR SHARE` (`with_for_update(read=True)`) and holds it until commit | pass |
| `mutant-make-offer-no-lock` | `design`, but make-offer reads the listing with a plain `SELECT` (finding F1) | any violation |
| `mutant-no-reject-on-cancel` | `design`, but cancelling a listing does not reject PENDING offers (drops task 5.8) | any violation |
| `mutant-accept-no-listing-lock` | `design`, but accept writes `BOOKED` without the conditional, row-locking `UPDATE … WHERE status='OPEN'` | any violation |

## Finding F1 (fixed): an offer could stay PENDING on a closed listing

Fixed in task 5.3 (`0eb127d`); `mutant-make-offer-no-lock` keeps it as a regression check. When make-offer reads the listing without a lock, these steps are possible:

1. Company B's make-offer reads the listing: `OPEN`. It inserts its offer (not committed yet).
2. The owner cancels the listing. `cancel_listing` locks the row, moves it to `CANCELLED`, and rejects the `PENDING` offers it can see. B's uncommitted offer is not visible, so it is not rejected.
3. B's make-offer commits. Then the cancel commits.
4. Result: B's offer is `PENDING` on a `CANCELLED` listing. The same race against accept leaves a `PENDING` offer on a `BOOKED` listing. After that booking is cancelled, the stale offer can be accepted, even though accept was supposed to reject it.

Fix (proven by `design`): make-offer reads the listing with `FOR SHARE` and keeps the lock until the offer insert commits. Accept and cancel then wait for it, and their reject step sees the new offer.

## Coverage (what each part of the model stands for)

| Model action | Real code / source | Status at sync commit |
|---|---|---|
| `AllowedTransitions` | `app/listings/service.py` `_ALLOWED_TRANSITIONS`, `transition_status` | code, generated |
| `OneActiveBookingIndex`, `AcceptInsertBooking` unique check | `app/bookings/models.py` `uq_bookings_one_active_per_listing` | code, generated |
| `CancelListingStart` | `app/offers/service.py` `cancel_listing` → `app/listings/service.py` `cancel_listing` → `_get_owned_listing_for_update` (`SELECT … FOR UPDATE`) → `transition_status` | code |
| `CancelListingReject` | `app/offers/service.py` `cancel_listing` → `_reject_pending_offers` | code |
| `MakeStart`, `MakeInsert` | `app/offers/service.py` `make_offer` (`SELECT … FOR SHARE`, then insert) | code |
| `AcceptStart` … `AcceptInsertBooking` | `app/offers/service.py` `accept_offer` → `claim_for_booking`, conditional offer `UPDATE`, `_reject_pending_offers`, booking insert. The model's `keep` set stands for the transaction seeing its own `ACCEPTED` write | code |
| `WithdrawStart` (also stands for decline) | `app/offers/service.py` `withdraw_offer` / `decline_offer` → `_get_visible_offer(lock=True)` (`FOR UPDATE OF offers`) → `_close_pending_offer` | code |
| `CancelBookingStart`, `CompleteStart`, `MoveListing` | `app/bookings/service.py` `cancel_booking` / `complete_booking` → `_end_booking`: conditional booking `UPDATE … WHERE status='ACTIVE'`, then `move_listing` (`SELECT … FOR UPDATE`, `transition_status`) | code |

**Sync commit: the commit that ticks task 5.11 in `openspec/changes/marketplace-core/tasks.md`** (`git log -S "[x] 5.11" -- openspec/changes/marketplace-core/tasks.md`). The bookings rows need that commit's code. At this commit, the model was confirmed to describe the code rows above. Move it forward only after you confirm, by reading the code, that the model still describes every row at the new commit. When a "design only" row gets real code, open it, check that each model step is one SQL statement in the same order with the same `WHERE` and locks, and change the row's status to code.

To see whether a change touches the verified code: `git diff <sync-commit> -- app/listings/service.py app/bookings/ app/offers/ migrations/`. Any diff in the functions named above means re-run the check and re-read the coverage table.

## Modeling rules (keep them when you edit the model)

- One listing. Each offer id is made by its own company. Each request kind runs at most once per offer. This is enough for every promise above, because none of them relates two listings.
- Each step is one SQL statement in a PostgreSQL READ COMMITTED transaction. Writes are buffered until `commit`. `UPDATE`/`FOR UPDATE` take row locks held until commit, and a blocked writer re-evaluates its `WHERE` on the newly committed row. Uncommitted inserts are invisible to other requests. A unique-index insert waits for an in-progress conflicting insert.
- A multi-row `UPDATE` (reject pending offers) is modeled as one step that sees the committed rows. This is slightly coarser than PostgreSQL, which locks rows one at a time.
- TLC reports a lock cycle as `deadlock`. In production PostgreSQL would abort one request with a 500.

## A real bug or a modeling error?

Run `/pstack:statechart` on the failing `.out` and walk the counterexample against the code:

- **Real bug:** every step maps to a statement the code actually runs, in that order, with the locks the code takes. Report it with the step list. Do not weaken the property and do not change the model to make it pass.
- **Modeling error:** a step does something the code cannot do. For example, it reads a row the code locks, skips a `WHERE` the code has, or a request runs twice. Fix the model to match the code, and record why in the commit message.
- **Intended behavior change:** update the model and the coverage table, re-run `mutants`, and only then move the sync commit.

## Not covered

- Pickup-window expiry (`pickup_to < today`) and the clock. Treat expiry as one more reason a step returns conflict.
- Who may call what (auth, ownership, 403/404). Prices and the offer price copy. Edits (`update_listing` locks the row but never changes status).
- More than one listing. More than 2 offers by default (3 with `OFFERS=3`). Each request kind runs at most once per offer.
- Liveness (that a request eventually finishes). Only safety properties and deadlock freedom are checked.
- A pass covers this model at this bound, not the running system. `tests/test_offers_race.py` races the real endpoints against PostgreSQL.
