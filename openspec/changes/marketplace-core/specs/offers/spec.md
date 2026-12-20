# Spec Delta

## Purpose

Lets companies propose a price for a listing and lets the listing owner choose one of them, so a deal exists only when the owner accepts an offer.

## ADDED Requirements

### Requirement: Make an offer
The system SHALL let a user make an offer on an `OPEN` listing owned by a different company whose last pickup date is today (UTC) or later. A new offer has status `PENDING`.

#### Scenario: Offer on an open listing
- **WHEN** a user from company B makes an offer on an `OPEN` listing owned by company A
- **THEN** the offer is created with status `PENDING` for company B

#### Scenario: Own listing
- **WHEN** a user makes an offer on a listing owned by their own company
- **THEN** the system rejects the request with a validation error

#### Scenario: Listing not open
- **WHEN** a user makes an offer on a listing whose status is not `OPEN`
- **THEN** the system rejects the request with a conflict error

#### Scenario: Listing past its pickup window
- **WHEN** a user makes an offer on an `OPEN` listing whose last pickup date is before today (UTC)
- **THEN** the system rejects the request with a conflict error

### Requirement: Offer price
The system SHALL record each offer's price as an integer amount in euro cents with currency `EUR`. The price MAY be omitted only when the listing has an asking price, and the offer then takes the asking price.

#### Scenario: Offer with its own price
- **WHEN** a user offers 95000 on a listing asking 100000
- **THEN** the offer records 95000 `EUR`

#### Scenario: Offer at the asking price
- **WHEN** a user makes an offer without a price on a listing asking 100000
- **THEN** the offer records 100000 `EUR`

#### Scenario: No price on an unpriced listing
- **WHEN** a user makes an offer without a price on a listing that has no asking price
- **THEN** the system rejects the request with a validation error

#### Scenario: Non-positive price
- **WHEN** the offered price is zero or negative
- **THEN** the system rejects the request with a validation error

#### Scenario: Asking price changed later
- **WHEN** the owner changes or removes the asking price after an offer was made
- **THEN** the existing offer keeps the price it recorded

### Requirement: One pending offer per company
The system SHALL allow a company at most one `PENDING` offer per listing.

#### Scenario: Second pending offer
- **WHEN** a company that already has a `PENDING` offer on a listing makes another offer on it
- **THEN** the system rejects the request with a conflict error

#### Scenario: Offer again after withdrawing
- **WHEN** a company withdraws its `PENDING` offer and then makes a new offer on the same listing
- **THEN** the new offer is created with status `PENDING`

### Requirement: Sealed offers
The system SHALL show an offer only to the listing owner and to the company that made it, and SHALL NOT reveal to other companies how many offers a listing has.

#### Scenario: Owner sees all offers
- **WHEN** the listing owner lists offers on their listing
- **THEN** all offers on it are returned with their prices and statuses

#### Scenario: Offering company sees only its own
- **WHEN** company B lists its offers
- **THEN** only offers made by company B are returned

#### Scenario: Another company's offer
- **WHEN** a user requests an offer made by a company other than their own, on a listing their company does not own
- **THEN** the system responds as not found

#### Scenario: No offer count for other companies
- **WHEN** a user who is not from the owning company reads or searches a listing
- **THEN** the response does not include the number of offers on it

### Requirement: Withdraw an offer
The system SHALL let the offering company withdraw its own `PENDING` offer.

#### Scenario: Withdraw pending offer
- **WHEN** the offering company withdraws its `PENDING` offer
- **THEN** the offer status becomes `WITHDRAWN`

#### Scenario: Withdraw a decided offer
- **WHEN** the offering company withdraws an offer that is not `PENDING`
- **THEN** the system rejects the request with a conflict error

### Requirement: Decline an offer
The system SHALL let the listing owner decline a `PENDING` offer on their listing.

#### Scenario: Decline pending offer
- **WHEN** the listing owner declines a `PENDING` offer
- **THEN** the offer status becomes `DECLINED` and the listing stays `OPEN`

### Requirement: Accept an offer
The system SHALL let the listing owner accept one `PENDING` offer on an `OPEN` listing whose last pickup date is today (UTC) or later, creating the booking and rejecting the listing's other `PENDING` offers in the same step.

#### Scenario: Acceptance
- **WHEN** the owner of an `OPEN` listing accepts company B's `PENDING` offer
- **THEN** the offer becomes `ACCEPTED`, the listing becomes `BOOKED`, an `ACTIVE` booking is created for company B at the offer's price, and every other `PENDING` offer on the listing becomes `REJECTED`

#### Scenario: Accept by the offering company
- **WHEN** the company that made the offer tries to accept it
- **THEN** the system rejects the request as forbidden

#### Scenario: Listing past its pickup window
- **WHEN** the owner accepts an offer on a listing whose last pickup date is before today (UTC)
- **THEN** the system rejects the request with a conflict error, and the offer stays `PENDING` and the listing `OPEN`

#### Scenario: Offer not pending
- **WHEN** the owner accepts an offer that is not `PENDING`
- **THEN** the system rejects the request with a conflict error

### Requirement: Exactly one winning offer
The system SHALL ensure a listing has at most one active booking and that each offer forms at most one booking, even when acceptances happen at the same moment. An `ACCEPTED` offer records that the offer formed a deal; the booking carries the deal's current state, so a listing whose booking was cancelled can accept another offer.

#### Scenario: Concurrent acceptances
- **WHEN** two offers on the same `OPEN` listing are accepted simultaneously
- **THEN** exactly one acceptance succeeds and the other receives a conflict error
- **AND** the listing has exactly one active booking

#### Scenario: Offer made during an acceptance
- **WHEN** a company makes an offer at the same moment the owner accepts another offer on the listing
- **THEN** the new offer either receives a conflict error or is created and becomes `REJECTED`
- **AND** no `PENDING` offer remains on the `BOOKED` listing

### Requirement: Offers when a listing closes or reopens
The system SHALL reject a listing's `PENDING` offers when its owner cancels it, and SHALL NOT revive `REJECTED` offers when a booking is cancelled.

#### Scenario: Listing cancelled
- **WHEN** the owner cancels an `OPEN` listing that has `PENDING` offers
- **THEN** those offers become `REJECTED`

#### Scenario: Offer made during cancellation
- **WHEN** a company makes an offer at the same moment the owner cancels the listing
- **THEN** the new offer either receives a conflict error or is created and becomes `REJECTED`
- **AND** no `PENDING` offer remains on the `CANCELLED` listing

#### Scenario: Booking cancelled
- **WHEN** a booking is cancelled and its listing returns to `OPEN`
- **THEN** offers that were `REJECTED` stay `REJECTED`, and companies can make new offers on the listing

### Requirement: Offer shows its listing and company
The system SHALL include in every offer it returns a summary of its listing (id, kind, origin, destination, load type, pickup window and status) and the offering company's id, name and country.

#### Scenario: Summaries on an offer
- **WHEN** company B lists its offers
- **THEN** each offer includes its listing's route and pickup window and company B's name, without a separate request per offer

### Requirement: Accepted offer links its booking
The system SHALL include the id of the booking an offer formed once the offer is `ACCEPTED`, and no booking id for offers in any other status.

#### Scenario: Booking id after acceptance
- **WHEN** company B reads its offer after the owner accepted it
- **THEN** the offer has status `ACCEPTED` and the id of the booking it formed

#### Scenario: Pending offer
- **WHEN** an offer is `PENDING`
- **THEN** it has no booking id

### Requirement: Paginated offer lists
The system SHALL paginate the owner's list of offers on a listing and a company's list of its own offers with a cursor, newest first, default 20 and maximum 100 per page.

#### Scenario: Stable pages
- **WHEN** a company pages through its offers
- **THEN** no offer appears on two pages or is skipped between them

#### Scenario: Page size cap
- **WHEN** a page size above 100 is requested
- **THEN** the system rejects the request with a validation error

### Requirement: Offers changed since
The system SHALL filter offer lists to offers changed after a given time, and every offer list response SHALL include the server's current time for the next request.

#### Scenario: Only changed offers
- **WHEN** company B lists its offers with the server time from its previous response, and since then one offer was accepted
- **THEN** only that offer is returned
