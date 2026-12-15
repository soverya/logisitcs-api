# Spec Delta

## Purpose

Lets users find relevant open listings quickly by route, kind, load type, size and date, with stable pagination.

## ADDED Requirements

### Requirement: Search returns only bookable listings
The system SHALL return only listings that are `OPEN` and whose pickup window has not ended.

#### Scenario: Excludes non-open listings
- **WHEN** a user searches with no filters
- **THEN** listings that are `BOOKED`, `COMPLETED` or `CANCELLED` are not returned

#### Scenario: Excludes expired listings
- **WHEN** a listing is `OPEN` but its pickup window ended yesterday
- **THEN** it is not returned

### Requirement: Route filters
The system SHALL filter by origin and destination country, and by origin and destination city, case-insensitively.

#### Scenario: Route match
- **WHEN** a user filters origin city `warsaw` and destination country `LV`
- **THEN** only listings from Warsaw to Latvia are returned

### Requirement: Attribute filters
The system SHALL filter by kind, load type, maximum price, minimum weight capacity, and a date range overlapping the pickup window.

#### Scenario: Kind and load type
- **WHEN** a user filters kind `CAPACITY` and load type `LTL`
- **THEN** only listings matching both are returned

#### Scenario: Date overlap
- **WHEN** a user filters pickup between 10 and 12 June
- **THEN** returned listings have a pickup window that overlaps that range

#### Scenario: Invalid filter value
- **WHEN** a filter value is malformed, such as an unknown kind or an inverted date range
- **THEN** the system rejects the request with a validation error

### Requirement: Sorting and pagination
The system SHALL sort results by pickup start (default), price, or creation time in a chosen direction, and SHALL paginate with a stable order.

#### Scenario: Default order and page size
- **WHEN** a user searches without sort or page parameters
- **THEN** results are ordered by earliest pickup start and limited to a default page size with a way to fetch the next page

#### Scenario: Stable pages
- **WHEN** two listings share the same sort value
- **THEN** their relative order is the same on every request, so no listing appears on two pages or is skipped between them

#### Scenario: Page size cap
- **WHEN** a user requests a page size above the maximum
- **THEN** the system rejects the request with a validation error
