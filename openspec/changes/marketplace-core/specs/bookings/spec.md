# Spec Delta

## Purpose

Lets a company commit to an open listing at its listed price, guaranteeing that a listing is booked by at most one company and that both parties can follow the booking through to completion or cancellation.

## ADDED Requirements

### Requirement: Book an open listing
The system SHALL let a user book an `OPEN` listing owned by a different company, at the listing's price at the time of booking.

#### Scenario: Successful booking
- **WHEN** a user from company B books an `OPEN` listing owned by company A
- **THEN** a booking with status `ACTIVE` is created for company B, the listing status becomes `BOOKED`, and the booking records the price and currency

#### Scenario: Own listing
- **WHEN** a user books a listing owned by their own company
- **THEN** the system rejects the request with a validation error

#### Scenario: Listing not open
- **WHEN** a user books a listing whose status is not `OPEN`
- **THEN** the system rejects the request with a conflict error

#### Scenario: Listing past its pickup window
- **WHEN** a user books an `OPEN` listing whose last pickup date is before today (UTC)
- **THEN** the system rejects the request with a conflict error and the listing stays `OPEN`

### Requirement: Exactly one winner
The system SHALL ensure a listing has at most one active booking even when several companies book it at the same moment.

#### Scenario: Concurrent bookings
- **WHEN** two companies book the same `OPEN` listing simultaneously
- **THEN** exactly one booking succeeds and the other receives a conflict error
- **AND** the listing has exactly one active booking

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
