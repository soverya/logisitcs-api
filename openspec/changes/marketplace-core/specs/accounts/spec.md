# Spec Delta

## Purpose

Identifies who is acting on the marketplace. Every listing and booking belongs to a company, and every request is made by an authenticated user of one company.

## ADDED Requirements

### Requirement: Company registration
The system SHALL let a visitor register a company together with its first user, supplying company name, country, user email and password. Further users join only by invitation.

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
The system SHALL require a valid access token for every endpoint except registration, sign-in, session refresh, sign-out, password reset, accepting an invite and the health check.

#### Scenario: Missing or expired token
- **WHEN** a request to a protected endpoint has no token, an invalid token, or an expired token
- **THEN** the system responds as unauthorized

### Requirement: Company scoping
The system SHALL attribute every created listing and booking to the company of the authenticated user. All users of a company have equal rights over its listings, offers and bookings.

#### Scenario: Current identity
- **WHEN** an authenticated user requests their own profile
- **THEN** the system returns the user and their company

#### Scenario: Colleague acts for the company
- **WHEN** user U2 of company A cancels a listing created by user U1 of company A
- **THEN** the system cancels it

### Requirement: Session refresh
The system SHALL issue a refresh token at sign-in in a cookie that page scripts cannot read, and SHALL exchange a valid refresh token for a new access token and a new refresh token, invalidating the one presented.

#### Scenario: Refresh with a valid token
- **WHEN** a client presents an unexpired, unrevoked refresh token
- **THEN** the system returns a new access token with its expiry and replaces the refresh cookie with a new token

#### Scenario: Refresh with an expired, revoked or missing token
- **WHEN** a client presents no refresh token, or one that is expired or revoked
- **THEN** the system responds as unauthorized

#### Scenario: Reuse of a replaced token
- **WHEN** a refresh token that was already exchanged is presented again
- **THEN** the system responds as unauthorized and revokes every refresh token of that user

### Requirement: Sign out
The system SHALL let a client sign out, revoking its refresh token and clearing the refresh cookie.

#### Scenario: Sign out
- **WHEN** a client signs out with a refresh token
- **THEN** that token can no longer be used to refresh, and the response clears the cookie

#### Scenario: Sign out without a token
- **WHEN** a client signs out with no refresh token
- **THEN** the system responds with success and clears the cookie

### Requirement: Password reset request
The system SHALL accept a password reset request for an email address and, when a user has that email, send a single-use reset link valid for 1 hour. The response SHALL be the same whether or not the email is registered.

#### Scenario: Registered email
- **WHEN** a visitor requests a reset for a registered email
- **THEN** the system responds as accepted and sends a reset link to that email

#### Scenario: Unknown email
- **WHEN** a visitor requests a reset for an email no user has
- **THEN** the system responds exactly as for a registered email and sends nothing

### Requirement: Password reset confirmation
The system SHALL set a new password when given a valid, unused, unexpired reset token, and SHALL then invalidate the token and every refresh token of the user.

#### Scenario: Valid token
- **WHEN** a visitor submits a valid reset token and a new password of at least 10 characters
- **THEN** the user can sign in with the new password, not the old one, and existing refresh tokens no longer work

#### Scenario: Used or expired token
- **WHEN** the token was already used or is older than 1 hour
- **THEN** the system rejects the request with a validation error and the password is unchanged

### Requirement: Invite a colleague
The system SHALL let a user invite an email address to their company, sending a single-use invite link valid for 7 days.

#### Scenario: Invite sent
- **WHEN** a user of company A invites an email that belongs to no user
- **THEN** the system records a pending invite and sends the link to that email

#### Scenario: Email already registered
- **WHEN** the invited email already belongs to a user
- **THEN** the system rejects the request with a conflict error

### Requirement: Accept an invite
The system SHALL create a user in the inviting company when a visitor submits a valid, unused, unexpired invite token and a password, using the invited email.

#### Scenario: Invite accepted
- **WHEN** a visitor submits a valid invite token from company A and a password of at least 10 characters
- **THEN** a user with the invited email is created in company A and can sign in

#### Scenario: Used or expired invite
- **WHEN** the invite token was already used or is older than 7 days
- **THEN** the system rejects the request with a validation error and creates no user

### Requirement: List company users
The system SHALL let a user list the users of their own company and its pending invites.

#### Scenario: Colleagues listed
- **WHEN** a user of company A lists company users
- **THEN** the system returns company A's users and pending invites, and no users of other companies

### Requirement: Edit company profile
The system SHALL let a user edit their own company's profile: name, VAT code, registration code, address and phone. The country is set at registration and cannot be edited.

#### Scenario: Profile updated
- **WHEN** a user of company A sets the VAT code and phone
- **THEN** company A's profile returns the new values

#### Scenario: Invalid value
- **WHEN** the name is empty or a field exceeds its maximum length
- **THEN** the system rejects the request with a validation error
