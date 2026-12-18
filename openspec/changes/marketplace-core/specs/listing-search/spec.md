# Spec Delta

## Purpose

Lets users find relevant open listings quickly by route, kind, load type, size and date, with stable pagination.

## ADDED Requirements

### Requirement: Search returns only bookable listings
The system SHALL return only listings that are `OPEN` and whose last pickup date is today (UTC) or later.

#### Scenario: Excludes non-open listings
- **WHEN** a user searches with no filters
- **THEN** listings that are `BOOKED`, `COMPLETED` or `CANCELLED` are not returned

#### Scenario: Excludes expired listings
- **WHEN** a listing is `OPEN` but its last pickup date was yesterday (UTC)
- **THEN** it is not returned

#### Scenario: Last pickup day still included
- **WHEN** a listing is `OPEN` and its last pickup date is today (UTC)
- **THEN** it is returned

### Requirement: Route filters
The system SHALL filter by origin and destination country, and by origin and destination city, case-insensitively.

#### Scenario: Route match
- **WHEN** a user filters origin city `warsaw` and destination country `LV`
- **THEN** only listings from Warsaw to Latvia are returned

### Requirement: Attribute filters
The system SHALL filter by kind, load type, maximum asking price in euro cents, minimum and maximum weight in kg, and a date range overlapping the pickup window (inclusive dates).

#### Scenario: Kind and load type
- **WHEN** a user filters kind `CAPACITY` and load type `LTL`
- **THEN** only listings matching both are returned

#### Scenario: Weight range
- **WHEN** a user filters minimum weight 500 and maximum weight 1500
- **THEN** only listings whose weight is between 500 and 1500 kg inclusive are returned, whether they are `CARGO` or `CAPACITY`

#### Scenario: Maximum price
- **WHEN** a user filters maximum price 100000
- **THEN** only listings with an asking price at or below 100000 euro cents are returned, and listings without an asking price are not returned

#### Scenario: Date overlap
- **WHEN** a user filters pickup between 10 and 12 June
- **THEN** returned listings have a pickup window that overlaps that range

#### Scenario: Invalid filter value
- **WHEN** a filter value is malformed, such as an unknown kind or an inverted date range
- **THEN** the system rejects the request with a validation error

### Requirement: Sorting and pagination
The system SHALL sort results by pickup start (default), asking price, or creation time in a chosen direction, and SHALL paginate with a stable order.

#### Scenario: Default order and page size
- **WHEN** a user searches without sort or page parameters
- **THEN** results are ordered by earliest first pickup date and limited to 20 results, with a way to fetch the next page

#### Scenario: Stable pages
- **WHEN** two listings share the same sort value
- **THEN** their relative order is the same on every request, so no listing appears on two pages or is skipped between them

#### Scenario: Unpriced listings sort last
- **WHEN** results are sorted by asking price in either direction
- **THEN** listings without an asking price come after all priced listings, and paging through them neither skips nor repeats a listing

#### Scenario: Page size cap
- **WHEN** a user requests a page size above the maximum of 100
- **THEN** the system rejects the request with a validation error
