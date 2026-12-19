---------------------------- MODULE BookingRace ----------------------------
(***************************************************************************)
(* One listing, its offers and bookings, under concurrent HTTP requests.   *)
(* Each request is one PostgreSQL READ COMMITTED transaction. Each step    *)
(* below is one SQL statement. Writes are buffered until COMMIT and hold   *)
(* row locks until then. A write to a row locked by another transaction    *)
(* waits, then re-checks its WHERE on the newly committed row, as          *)
(* PostgreSQL does. Rows another transaction has inserted but not yet      *)
(* committed are invisible to reads and to UPDATE ... WHERE.               *)
(*                                                                         *)
(* Sources (see SKILL.md "Coverage" for the full map):                     *)
(*   AllowedTransitions, OneActiveBookingIndex: generated from the code    *)
(*     (FromCode.tla).                                                     *)
(*   CancelListing step 1: app/listings/service.py cancel_listing          *)
(*     (_get_owned_listing_for_update = SELECT ... FOR UPDATE, then        *)
(*     transition_status).                                                 *)
(*   Accept: design.md decision 4 (task 5.6, not yet implemented).         *)
(*   MakeOffer, Withdraw, CancelBooking, Complete, CancelListing step 2:   *)
(*     specs/offers and specs/bookings (tasks 5.3, 5.4, 5.8, 5.9, 5.10,    *)
(*     not yet implemented).                                               *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets, FromCode

CONSTANTS
    Offers,                 \* offer ids; each is made by its own company
    MakeOfferLocksListing,  \* TRUE: make-offer reads the listing with SELECT ... FOR SHARE
    Mutant                  \* "none", or a deliberate break used to show the check can fail

None == "NONE"
Nobody == <<"nobody", "-">>

Kinds == {"make", "accept", "withdraw", "cancelBooking", "complete"}
Procs == (Kinds \X Offers) \cup {<<"cancelListing", "-">>}
Kind(p) == p[1]
Of(p) == p[2]
ListingRow == <<"L", "-">>
Rows == {ListingRow} \cup ({"O", "B"} \X Offers)

VARIABLES
    lst,      \* committed listings.status
    off,      \* committed offers.status, per offer (None = row not committed yet)
    bk,       \* committed bookings.status, per offer (bookings.offer_id is unique)
    pc,       \* each request's next statement
    wL,       \* each request's uncommitted write to the listing
    wO,       \* each request's uncommitted writes to offers
    wB,       \* each request's uncommitted writes to bookings
    xlock,    \* row -> request holding its exclusive (FOR UPDATE / UPDATE) lock
    slock,    \* requests holding a FOR SHARE lock on the listing
    outcome   \* how each request ended: "ok", "conflict", "unique_violation"

vars == <<lst, off, bk, pc, wL, wO, wB, xlock, slock, outcome>>

NoWrites == [o \in Offers |-> None]

Init ==
    /\ lst = "OPEN"
    /\ off = NoWrites
    /\ bk = NoWrites
    /\ pc = [p \in Procs |-> "start"]
    /\ wL = [p \in Procs |-> None]
    /\ wO = [p \in Procs |-> NoWrites]
    /\ wB = [p \in Procs |-> NoWrites]
    /\ xlock = [r \in Rows |-> Nobody]
    /\ slock = {}
    /\ outcome = [p \in Procs |-> None]

CanX(p, r) == xlock[r] \in {Nobody, p} /\ (r = ListingRow => slock \subseteq {p})
CanS(p) == xlock[ListingRow] \in {Nobody, p}
Lock(p, rs) == [r \in Rows |-> IF r \in rs THEN p ELSE xlock[r]]
Merge(c, w) == [o \in Offers |-> IF w[o] # None THEN w[o] ELSE c[o]]

\* COMMIT (result "ok") or ROLLBACK (any other result). Releases every lock.
Finish(p, result) ==
    /\ IF result = "ok"
         THEN /\ lst' = IF wL[p] # None THEN wL[p] ELSE lst
              /\ off' = Merge(off, wO[p])
              /\ bk' = Merge(bk, wB[p])
         ELSE UNCHANGED <<lst, off, bk>>
    /\ wL' = [wL EXCEPT ![p] = None]
    /\ wO' = [wO EXCEPT ![p] = NoWrites]
    /\ wB' = [wB EXCEPT ![p] = NoWrites]
    /\ xlock' = [r \in Rows |-> IF xlock[r] = p THEN Nobody ELSE xlock[r]]
    /\ slock' = slock \ {p}
    /\ pc' = [pc EXCEPT ![p] = "done"]
    /\ outcome' = [outcome EXCEPT ![p] = result]

Goto(p, label) == pc' = [pc EXCEPT ![p] = label]

Commit(p) == pc[p] = "commit" /\ Finish(p, "ok")

\* UPDATE offers SET status = 'REJECTED' WHERE listing_id = :l AND status = 'PENDING' [AND id <> :keep]
\* Sees only committed offers. Waits for any matching row another request has locked.
RejectPending(p, keep, next) ==
    LET victims == {o \in Offers \ keep : off[o] = "PENDING"}
    IN /\ \A v \in victims : CanX(p, <<"O", v>>)
       /\ wO' = [wO EXCEPT ![p] = [o \in Offers |-> IF o \in victims THEN "REJECTED" ELSE wO[p][o]]]
       /\ xlock' = Lock(p, {<<"O", v>> : v \in victims})
       /\ Goto(p, next)
       /\ UNCHANGED <<lst, off, bk, wL, wB, slock, outcome>>

-----------------------------------------------------------------------------
(* Make an offer (spec: Make an offer; task 5.3).                          *)
(* 1. SELECT the listing [FOR SHARE], require OPEN. 2. INSERT the offer.   *)
MakeStart(p) ==
    /\ pc[p] = "start" /\ Kind(p) = "make"
    /\ MakeOfferLocksListing => CanS(p)
    /\ IF lst = "OPEN"
         THEN /\ slock' = IF MakeOfferLocksListing THEN slock \cup {p} ELSE slock
              /\ Goto(p, "insertOffer")
              /\ UNCHANGED <<lst, off, bk, wL, wO, wB, xlock, outcome>>
         ELSE Finish(p, "conflict")

MakeInsert(p) ==
    /\ pc[p] = "insertOffer"
    /\ wO' = [wO EXCEPT ![p][Of(p)] = "PENDING"]
    /\ xlock' = Lock(p, {<<"O", Of(p)>>})
    /\ Goto(p, "commit")
    /\ UNCHANGED <<lst, off, bk, wL, wB, slock, outcome>>

(* Accept an offer (design.md decision 4; task 5.6).                       *)
(* 0. Read the offer: it must exist (committed). Its status is checked    *)
(*    only by the conditional UPDATE in step 2, as in accept_offer.        *)
(* 1. UPDATE listings SET status='BOOKED' WHERE id=:l AND status='OPEN'.   *)
(* 2. UPDATE offers SET status='ACCEPTED' WHERE id=:o AND status='PENDING'.*)
(* 3. Reject the listing's other PENDING offers.                           *)
(* 4. INSERT the ACTIVE booking (unique index: one ACTIVE per listing).    *)
AcceptStart(p) ==
    /\ pc[p] = "start" /\ Kind(p) = "accept"
    /\ IF off[Of(p)] # None
         THEN Goto(p, "bookListing") /\ UNCHANGED <<lst, off, bk, wL, wO, wB, xlock, slock, outcome>>
         ELSE Finish(p, "conflict")   \* not found: the offer is not committed

AcceptBookListing(p) ==
    /\ pc[p] = "bookListing"
    \* Mutant accept_no_listing_lock: a plain read and unconditional write, no row lock.
    /\ Mutant = "accept_no_listing_lock" \/ CanX(p, ListingRow)
    /\ IF lst = "OPEN" \/ Mutant = "accept_no_listing_lock"
         THEN /\ wL' = [wL EXCEPT ![p] = "BOOKED"]
              /\ xlock' = IF Mutant = "accept_no_listing_lock" THEN xlock ELSE Lock(p, {ListingRow})
              /\ Goto(p, "acceptOffer")
              /\ UNCHANGED <<lst, off, bk, wO, wB, slock, outcome>>
         ELSE Finish(p, "conflict")

AcceptOffer(p) ==
    /\ pc[p] = "acceptOffer"
    /\ CanX(p, <<"O", Of(p)>>)
    /\ IF off[Of(p)] = "PENDING"
         THEN /\ wO' = [wO EXCEPT ![p][Of(p)] = "ACCEPTED"]
              /\ xlock' = Lock(p, {<<"O", Of(p)>>})
              /\ Goto(p, "rejectOthers")
              /\ UNCHANGED <<lst, off, bk, wL, wB, slock, outcome>>
         ELSE Finish(p, "conflict")

AcceptRejectOthers(p) == pc[p] = "rejectOthers" /\ RejectPending(p, {Of(p)}, "insertBooking")

AcceptInsertBooking(p) ==
    /\ pc[p] = "insertBooking"
    \* A unique-index insert waits for an uncommitted conflicting insert to finish.
    /\ OneActiveBookingIndex =>
         ~\E q \in Procs \ {p}, o \in Offers : wB[q][o] = "ACTIVE"
    /\ IF OneActiveBookingIndex /\ \E o \in Offers : bk[o] = "ACTIVE"
         THEN Finish(p, "unique_violation")
         ELSE /\ wB' = [wB EXCEPT ![p][Of(p)] = "ACTIVE"]
              /\ xlock' = Lock(p, {<<"B", Of(p)>>})
              /\ Goto(p, "commit")
              /\ UNCHANGED <<lst, off, bk, wL, wO, slock, outcome>>

(* Withdraw an offer (task 5.4). Decline has the same shape.               *)
(* UPDATE offers SET status='WITHDRAWN' WHERE id=:o AND status='PENDING'.  *)
WithdrawStart(p) ==
    /\ pc[p] = "start" /\ Kind(p) = "withdraw"
    /\ IF off[Of(p)] = None
         THEN Finish(p, "conflict")   \* not found: the offer is not committed
         ELSE /\ CanX(p, <<"O", Of(p)>>)
              /\ IF off[Of(p)] = "PENDING"
                   THEN /\ wO' = [wO EXCEPT ![p][Of(p)] = "WITHDRAWN"]
                        /\ xlock' = Lock(p, {<<"O", Of(p)>>})
                        /\ Goto(p, "commit")
                        /\ UNCHANGED <<lst, off, bk, wL, wB, slock, outcome>>
                   ELSE Finish(p, "conflict")

(* Cancel a listing: app/listings/service.py cancel_listing, plus task 5.8.*)
(* 1. SELECT ... FOR UPDATE, transition_status(listing, CANCELLED).        *)
(* 2. Reject the listing's PENDING offers.                                 *)
CancelListingStart(p) ==
    /\ pc[p] = "start" /\ Kind(p) = "cancelListing"
    /\ CanX(p, ListingRow)
    /\ IF <<lst, "CANCELLED">> \in AllowedTransitions
         THEN /\ wL' = [wL EXCEPT ![p] = "CANCELLED"]
              /\ xlock' = Lock(p, {ListingRow})
              /\ Goto(p, IF Mutant = "no_reject_on_cancel" THEN "commit" ELSE "rejectPending")
              /\ UNCHANGED <<lst, off, bk, wO, wB, slock, outcome>>
         ELSE Finish(p, "conflict")

CancelListingReject(p) == pc[p] = "rejectPending" /\ RejectPending(p, {}, "commit")

(* Cancel a booking (task 5.9) and complete it (task 5.10).               *)
(* 1. UPDATE bookings SET status=:to WHERE id=:b AND status='ACTIVE'.     *)
(* 2. SELECT listing FOR UPDATE, transition_status(listing, :listingTo).   *)
EndBookingStart(p, bookingTo) ==
    /\ IF bk[Of(p)] = None
         THEN Finish(p, "conflict")   \* not found
         ELSE /\ CanX(p, <<"B", Of(p)>>)
              /\ IF bk[Of(p)] = "ACTIVE"
                   THEN /\ wB' = [wB EXCEPT ![p][Of(p)] = bookingTo]
                        /\ xlock' = Lock(p, {<<"B", Of(p)>>})
                        /\ Goto(p, "moveListing")
                        /\ UNCHANGED <<lst, off, bk, wL, wO, slock, outcome>>
                   ELSE Finish(p, "conflict")

EndBookingListing(p, listingTo) ==
    /\ pc[p] = "moveListing"
    /\ CanX(p, ListingRow)
    /\ IF <<lst, listingTo>> \in AllowedTransitions
         THEN /\ wL' = [wL EXCEPT ![p] = listingTo]
              /\ xlock' = Lock(p, {ListingRow})
              /\ Goto(p, "commit")
              /\ UNCHANGED <<lst, off, bk, wO, wB, slock, outcome>>
         ELSE Finish(p, "conflict")

CancelBookingStart(p) == pc[p] = "start" /\ Kind(p) = "cancelBooking" /\ EndBookingStart(p, "CANCELLED")
CompleteStart(p) == pc[p] = "start" /\ Kind(p) = "complete" /\ EndBookingStart(p, "COMPLETED")
MoveListing(p) ==
    \/ Kind(p) = "cancelBooking" /\ EndBookingListing(p, "OPEN")
    \/ Kind(p) = "complete" /\ EndBookingListing(p, "COMPLETED")

-----------------------------------------------------------------------------
Step(p) ==
    \/ MakeStart(p) \/ MakeInsert(p)
    \/ AcceptStart(p) \/ AcceptBookListing(p) \/ AcceptOffer(p)
    \/ AcceptRejectOthers(p) \/ AcceptInsertBooking(p)
    \/ WithdrawStart(p)
    \/ CancelListingStart(p) \/ CancelListingReject(p)
    \/ CancelBookingStart(p) \/ CompleteStart(p) \/ MoveListing(p)
    \/ Commit(p)

\* Every request has finished. Anything else that cannot move is a lock deadlock.
AllDone == (\A p \in Procs : pc[p] = "done") /\ UNCHANGED vars

Next == (\E p \in Procs : Step(p)) \/ AllDone
Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Properties. All are about committed state, which is what users see.     *)

\* A listing has at most one ACTIVE booking.
AtMostOneActiveBooking == Cardinality({o \in Offers : bk[o] = "ACTIVE"}) <= 1

\* The listing is BOOKED exactly when it has an ACTIVE booking, and COMPLETED exactly
\* when its booking is COMPLETED.
ListingMatchesBooking ==
    /\ (lst = "BOOKED") <=> (\E o \in Offers : bk[o] = "ACTIVE")
    /\ (lst = "COMPLETED") <=> (\E o \in Offers : bk[o] = "COMPLETED")

\* An offer is ACCEPTED exactly when it formed a booking.
AcceptedIffBooking == \A o \in Offers : (off[o] = "ACCEPTED") <=> (bk[o] # None)

\* A PENDING offer exists only while its listing is OPEN: accept rejects the other
\* PENDING offers, and cancelling the listing rejects them all.
PendingOnlyWhileOpen == \A o \in Offers : off[o] = "PENDING" => lst = "OPEN"

\* No request fails on the unique index: it is the second line of defence, and
\* reaching it is a 500 to the user.
NoUniqueViolation == \A p \in Procs : outcome[p] # "unique_violation"

\* REJECTED is final.
RejectedIsFinal == [][\A o \in Offers : off[o] = "REJECTED" => off'[o] = "REJECTED"]_vars

\* The listing's status moves only along transitions the code allows.
ListingMovesAllowed == [][lst' # lst => <<lst, lst'>> \in AllowedTransitions]_vars
=============================================================================
