# Spec Delta

## MODIFIED Requirements

### Requirement: Cross-run profile list API

The backend SHALL expose `GET /api/profiles` returning a page of lightweight
profile summaries across all stored runs, including the owning run metadata,
profile identity, status, qualification verdict, extraction summary, and
headline vitals. The response SHALL include the total match count, the next
cursor when more rows exist, and filter options derived from the available
data rather than hardcoded values.

#### Scenario: Summaries across runs

- **WHEN** multiple runs contain stored profile records
- **THEN** `/api/profiles` lists profile occurrences from all of them with run context and summary fields only

#### Scenario: Data-derived filter options

- **WHEN** recorded profiles contain the observed status and verdict values
- **THEN** the response exposes those values as filter options without requiring a separate request

#### Scenario: Malformed and empty artifacts

- **WHEN** the artifact database is empty or malformed legacy records were skipped during import
- **THEN** the endpoint succeeds with valid rows or an empty list and total of zero
