# Spec Delta

## Purpose

Identifies who is acting on the marketplace. Every listing and booking belongs to a company, and every request is made by an authenticated user of one company.

## ADDED Requirements

### Requirement: Company registration
The system SHALL let a visitor register a company together with its only user, supplying company name, country, user email and password. In this version a company has exactly one user.

#### Scenario: Successful registration
- **WHEN** a visitor submits a valid company name, country code, email and password
- **THEN** the system creates the company and a user belonging to it
- **AND** the response contains the company and user, but never the password

#### Scenario: Email already in use
- **WHEN** a visitor registers with an email that belongs to an existing user
- **THEN** the system rejects the request with a conflict error and creates nothing

#### Scenario: Weak or invalid input
- **WHEN** the email is malformed or the password is shorter than 10 characters
- **THEN** the system rejects the request with a validation error naming the invalid fields

### Requirement: User sign-in
The system SHALL issue a time-limited access token in exchange for valid email and password credentials.

#### Scenario: Valid credentials
- **WHEN** a user submits the correct email and password
- **THEN** the system returns an access token and its expiry

#### Scenario: Invalid credentials
- **WHEN** the email is unknown or the password is wrong
- **THEN** the system rejects the request as unauthorized with the same error in both cases

### Requirement: Authenticated access
The system SHALL require a valid access token for every endpoint except registration, sign-in and the health check.

#### Scenario: Missing or expired token
- **WHEN** a request to a protected endpoint has no token, an invalid token, or an expired token
- **THEN** the system responds as unauthorized

### Requirement: Company scoping
The system SHALL attribute every created listing and booking to the company of the authenticated user.

#### Scenario: Current identity
- **WHEN** an authenticated user requests their own profile
- **THEN** the system returns the user and their company
