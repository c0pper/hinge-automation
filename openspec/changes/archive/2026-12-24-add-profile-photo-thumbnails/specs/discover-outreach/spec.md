# Spec Delta

## ADDED Requirements

### Requirement: Profile audit thumbnail reference

When a thumbnail was saved for a processed profile, the profile audit record
SHALL include an optional `photo` path relative to `artifacts_dir`; records
with no saved thumbnail SHALL omit the field. Existing audit record fields
SHALL remain unchanged.

#### Scenario: Saved profile thumbnail is referenced

- **WHEN** a thumbnail was saved for a processed profile
- **THEN** its audit record contains the `photo` path relative to `artifacts_dir` and no absolute or temporary path

#### Scenario: Missing thumbnail reference is omitted

- **WHEN** no thumbnail was saved for a processed profile because no photo card was found or thumbnail capture failed
- **THEN** the audit record still records the profile's terminal outcome and omits the `photo` field
