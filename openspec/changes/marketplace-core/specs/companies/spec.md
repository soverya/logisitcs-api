# Spec Delta

## Purpose

Lets companies find out who they are dealing with: search for a company, read its public profile, and see reports of invoices it left unpaid.

## ADDED Requirements

### Requirement: Company search
The system SHALL let a signed-in user search companies by a text that matches the company name (case-insensitive, partial) or the registration code (exact), with cursor pagination (default 20, maximum 100).

#### Scenario: Search by name
- **WHEN** a user searches `trans` and companies "Baltic Trans" and "TransLit" exist
- **THEN** both are returned with their id, name and country

#### Scenario: Search by registration code
- **WHEN** a user searches a company's exact registration code
- **THEN** that company is returned

#### Scenario: Too short a query
- **WHEN** the search text is shorter than 2 characters
- **THEN** the system rejects the request with a validation error

### Requirement: Company profile
The system SHALL let any signed-in user read a company's profile: name, country, VAT code, registration code, address, phone, member-since date, and the number of its unpaid and paid payment reports. User emails SHALL NOT be shown.

#### Scenario: Profile read
- **WHEN** a user reads company A's profile
- **THEN** the system returns those fields and no user data

#### Scenario: Unknown company
- **WHEN** a user reads a company id that does not exist
- **THEN** the system responds as not found

### Requirement: Report an unpaid invoice
The system SHALL let a company report an unpaid invoice from another company, naming a booking both were parties to, the amount in euro cents, the invoice date and the due date. A new report is `UNPAID`.

#### Scenario: Report filed
- **WHEN** company A, party to a booking with company B, reports an invoice of 120000 due last month against company B for that booking
- **THEN** the report is created as `UNPAID` and counts on company B's profile

#### Scenario: No shared booking
- **WHEN** company A reports company B with a booking company B was not party to, or a booking company A was not party to
- **THEN** the system rejects the request with a validation error

#### Scenario: Report against itself
- **WHEN** a company reports its own company
- **THEN** the system rejects the request with a validation error

#### Scenario: Invalid amount or dates
- **WHEN** the amount is not positive or the due date is before the invoice date
- **THEN** the system rejects the request with a validation error

### Requirement: List a company's payment reports
The system SHALL let any signed-in user list the payment reports against a company, newest first, with the reporting company's id and name, amount, dates and status, with cursor pagination.

#### Scenario: Reports listed
- **WHEN** a user lists company B's payment reports
- **THEN** every report against company B is returned, `UNPAID` and `PAID`

### Requirement: Mark a report paid
The system SHALL let only the reporting company mark its `UNPAID` report as `PAID`. Reports SHALL NOT be deleted.

#### Scenario: Reporter marks paid
- **WHEN** company A marks its `UNPAID` report against company B as paid
- **THEN** the report becomes `PAID` and company B's profile counts it as paid

#### Scenario: Reported company tries
- **WHEN** company B tries to mark a report against itself as paid
- **THEN** the system rejects the request as forbidden

#### Scenario: Already paid
- **WHEN** the report is already `PAID`
- **THEN** the system rejects the request with a conflict error
