# Spec Delta

## ADDED Requirements

### Requirement: Compatibility profile summaries and options
The `/api/profiles` summary SHALL include compatibility verdict and source fields, null when unreached or absent, and filter options SHALL expose observed compatibility verdicts and sources plus `not_reached`.

#### Scenario: Compatibility summary fields and derived options
- **WHEN** `/api/profiles` reads profiles with compatibility verdicts and sources plus legacy records without the field
- **THEN** each summary includes its compatibility verdict/source or null when unreached and the options include observed values plus `not_reached`

### Requirement: Compatibility profile filters
List requests SHALL support compatibility verdict and source filters combined with existing filters, treat `not_reached` as unreached or missing compatibility, and preserve compatibility filters in cursor and fingerprint state.

#### Scenario: Combined compatibility filters
- **WHEN** a client requests `/api/profiles` with compatibility verdict and source filters alongside another existing filter
- **THEN** only profiles satisfying all selected filters are returned and pagination remains stable across pages

#### Scenario: Filter unreached compatibility
- **WHEN** a client filters profiles by compatibility verdict `not_reached`
- **THEN** profiles with missing or unreached compatibility are returned and profiles with reached compatibility are excluded

### Requirement: Compatibility pills and filter controls
Profile cards on the Profiles view SHALL show compatibility pills. The view SHALL expose compatibility verdict/source filter controls with URL persistence, active filter chips, and matched-pill highlighting when compatibility filters are active.

#### Scenario: Compatibility pills and matched highlighting
- **WHEN** compatibility filters are active on the Profiles page
- **THEN** matching profile cards promote and highlight their compatibility pills and URL reload restores the compatibility filter controls

#### Scenario: Compatibility filter controls update results
- **WHEN** a user selects a compatibility verdict or source filter
- **THEN** the list requests the filtered profiles and shows removable active filter chips

### Requirement: Profile details compatibility section
The shared profile details sheet SHALL display compatibility source and verdict, reason, and collapsible evidence when available, show not reached when compatibility is absent or unreached, and explain compatibility-skipped profiles with status `skipped`. In redacted mode the sheet SHALL keep compatibility source and verdict visible while omitting evidence and reason and indicating those details are hidden.

#### Scenario: Details show compatibility information
- **WHEN** a user opens profile details for a profile with compatibility data
- **THEN** the sheet shows the source, verdict, reason, and an expandable evidence list

#### Scenario: Details show unreached compatibility
- **WHEN** a user opens profile details for a legacy profile with null or missing compatibility
- **THEN** the sheet reports compatibility as not reached without errors

#### Scenario: Redacted profile details compatibility
- **WHEN** a user opens profile details while redaction is active
- **THEN** compatibility source and verdict remain visible, evidence and reason are not displayed, and the sheet indicates those prose details are hidden
