# Spec Delta

## Purpose

Lets companies publish freight to the marketplace: either cargo that needs transport or spare truck capacity, each on a defined route with size and an optional asking price.

## ADDED Requirements

### Requirement: Create listing
The system SHALL let an authenticated user create a listing for their company with kind, route, load type, size, an optional asking price and pickup window.

#### Scenario: Valid CARGO listing
- **WHEN** a user submits kind `CARGO`, origin and destination (city and ISO country code), load type `LTL`, weight in kg, an asking price in EUR and a pickup window given as first and last pickup dates
- **THEN** the system creates the listing with status `OPEN`, owned by the user's company

#### Scenario: Valid CAPACITY listing
- **WHEN** a user submits kind `CAPACITY` with the same required fields
- **THEN** the system creates the listing with status `OPEN`

#### Scenario: Listing without asking price
- **WHEN** a user submits an otherwise valid listing with no price
- **THEN** the system creates the listing with status `OPEN` and no asking price

#### Scenario: Invalid size
- **WHEN** weight is zero or negative, or any provided volume, pallet count or loading meters is not positive
- **THEN** the system rejects the request with a validation error

#### Scenario: Invalid route or window
- **WHEN** origin equals destination, or the last pickup date is before the first, or the last pickup date is before today (UTC)
- **THEN** the system rejects the request with a validation error

### Requirement: Asking price representation
The system SHALL store and return an optional asking price as an integer amount in euro cents together with the currency code `EUR`, the only currency accepted in this version.

#### Scenario: Price round-trip
- **WHEN** a listing is created with price 125000 and currency `EUR`
- **THEN** reading it returns exactly 125000 and `EUR`

#### Scenario: No asking price
- **WHEN** a listing has no asking price
- **THEN** reading it returns no price and the currency `EUR`

#### Scenario: Non-positive price
- **WHEN** the price is zero or negative
- **THEN** the system rejects the request with a validation error

#### Scenario: Unsupported currency
- **WHEN** a listing is created with a currency other than `EUR`
- **THEN** the system rejects the request with a validation error

### Requirement: Read listing
The system SHALL let any authenticated user read an `OPEN` listing, and SHALL restrict a non-open listing to the owning company and the company whose offer was accepted.

#### Scenario: Open listing visible to others
- **WHEN** a user from another company requests an `OPEN` listing
- **THEN** the system returns it

#### Scenario: Booked listing visible to booking company
- **WHEN** a user from the company whose offer was accepted requests the `BOOKED` listing
- **THEN** the system returns it

#### Scenario: Booked listing hidden from third parties
- **WHEN** a user who is neither from the owning company nor the booking company requests a `BOOKED` listing
- **THEN** the system responds as not found

### Requirement: Edit listing
The system SHALL let users of the owning company edit a listing only while it is `OPEN`.

#### Scenario: Edit open listing
- **WHEN** a user of the owning company changes the price of an `OPEN` listing
- **THEN** the system saves the change

#### Scenario: Remove asking price
- **WHEN** a user of the owning company clears the asking price of an `OPEN` listing
- **THEN** the listing has no asking price

#### Scenario: Edit booked listing
- **WHEN** a user attempts to edit a listing whose status is not `OPEN`
- **THEN** the system rejects the request with a conflict error

#### Scenario: Edit by another company
- **WHEN** a user from another company attempts to edit the listing
- **THEN** the system responds as not found

### Requirement: Cancel open listing
The system SHALL let users of the owning company cancel a listing that is `OPEN`.

#### Scenario: Cancel open listing
- **WHEN** a user of the owning company cancels an `OPEN` listing
- **THEN** the listing status becomes `CANCELLED` and it no longer appears in search

### Requirement: Listing lifecycle
The system SHALL allow only these status transitions: `OPEN → BOOKED` (offer accepted), `BOOKED → OPEN` (booking cancelled), `BOOKED → COMPLETED`, and `OPEN → CANCELLED`.

#### Scenario: Illegal transition
- **WHEN** an action would move a listing along any other transition, such as `COMPLETED → OPEN`
- **THEN** the system rejects it with a conflict error and leaves the listing unchanged

### Requirement: Listing shows its company
The system SHALL include the owning company's id, name and country in every listing it returns, including search results.

#### Scenario: Company on a listing
- **WHEN** a user reads or searches listings
- **THEN** each listing includes its company's id, name and country

### Requirement: Own listings in any status
The system SHALL let a user list their company's listings in every status, optionally filtered by one or more statuses, newest first, with cursor pagination (default 20, maximum 100).

#### Scenario: All statuses
- **WHEN** company A has `OPEN`, `BOOKED`, `COMPLETED` and `CANCELLED` listings, and an `OPEN` listing whose pickup window has passed
- **THEN** listing its own listings returns all five, and no listings of other companies

#### Scenario: Status filter
- **WHEN** company A lists its own listings filtered by `BOOKED`
- **THEN** only its `BOOKED` listings are returned

#### Scenario: Stable pages
- **WHEN** company A pages through its listings
- **THEN** no listing appears on two pages or is skipped between them
