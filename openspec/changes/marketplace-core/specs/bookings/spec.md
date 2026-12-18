# Spec Delta

## Purpose

Records the deal formed when a listing owner accepts an offer, and lets both companies follow it through to completion or cancellation.

## ADDED Requirements

### Requirement: Booking records the accepted offer
The system SHALL create a booking only by accepting an offer. The booking SHALL record the offering company as the booking company, and the accepted offer's price and currency.

#### Scenario: Price from the offer
- **WHEN** the owner of a listing asking 100000 accepts an offer of 95000
- **THEN** the booking records 95000 `EUR` and the booking company is the company that made the offer

#### Scenario: Only one active booking
- **WHEN** a listing already has an `ACTIVE` booking
- **THEN** no second `ACTIVE` booking can exist for that listing

### Requirement: Cancel booking
The system SHALL let either company party to a `BOOKED` listing cancel its booking, returning the listing to `OPEN`.

#### Scenario: Cancelled by booker
- **WHEN** the booking company cancels
- **THEN** the booking status becomes `CANCELLED` and the listing returns to `OPEN`

#### Scenario: Cancelled by listing owner
- **WHEN** the owning company cancels the booking
- **THEN** the booking status becomes `CANCELLED` and the listing returns to `OPEN`

#### Scenario: Cancel by third party
- **WHEN** a user from a company that is not party to the booking tries to cancel it
- **THEN** the system responds as not found

### Requirement: Complete booking
The system SHALL let the owning company mark a `BOOKED` listing as completed.

#### Scenario: Completion
- **WHEN** the owning company completes a `BOOKED` listing
- **THEN** the listing and its booking become `COMPLETED`

#### Scenario: Completion by booker
- **WHEN** the booking company tries to complete the listing
- **THEN** the system rejects the request as forbidden

### Requirement: List own bookings
The system SHALL let a user list bookings where their company is the booker or the listing owner, filterable by status.

#### Scenario: Both sides see the booking
- **WHEN** a booking exists between company A (owner) and company B (booker)
- **THEN** users of A and users of B each see it, and users of other companies do not
