# Spec Delta

## ADDED Requirements

### Requirement: Compatibility dashboard breakdowns
The stats response SHALL include `compatibility_verdicts` counts for `compatible`, `incompatible`, `unclear`, and `not_reached`, plus `compatibility_sources` counts for `model`, `hard_rule`, and `not_reached`, across all readable profile records. Missing or unreached compatibility SHALL count as `not_reached`.

#### Scenario: Compatibility counts across runs
- **WHEN** readable runs contain profiles with different compatibility verdicts and sources, including legacy records without a compatibility field
- **THEN** the stats response counts each observed verdict and source and counts legacy or missing entries as `not_reached`

#### Scenario: No compatibility data yet
- **WHEN** all readable profiles lack compatibility data
- **THEN** the stats response reports zero reached verdicts and counts them as `not_reached`

### Requirement: Compatibility overview cards and KPI
The Overview SHALL render compatibility verdict and source breakdown cards and a compatibility-allowed KPI computed as allowed verdicts (`compatible` or `unclear`) over reached profiles, excluding `not_reached` from the denominator and showing an empty value when no profile reached compatibility.

#### Scenario: Overview compatibility cards and KPI
- **WHEN** the Overview renders with compatibility data available
- **THEN** it shows breakdown cards for compatibility verdicts and sources and a compatibility-allowed KPI that excludes `not_reached` from its denominator

#### Scenario: Overview with no reached compatibility
- **WHEN** no readable profile has a reached compatibility verdict
- **THEN** the Overview shows an empty compatibility-allowed KPI rather than an error

### Requirement: Run-detail profile compatibility fields
Run-detail profile records SHALL include the normalized compatibility object (`source`, `verdict`, `evidence`, `reason`) or null when compatibility was not reached or absent from legacy logs.

#### Scenario: Run detail includes compatibility
- **WHEN** a run contains a profile record with compatibility source, verdict, evidence, and reason
- **THEN** the run-detail response preserves those compatibility fields for that profile

#### Scenario: Legacy run detail without compatibility
- **WHEN** a run contains a legacy profile record with no compatibility field
- **THEN** the run-detail response returns null compatibility for that profile without error

### Requirement: Compatibility badge and details display
The shared profile details view SHALL show a Compatibility section with source, verdict, reason, and collapsible evidence, or not reached when compatibility is absent. Profile cards SHALL show a compatibility badge, and compatibility-skipped profiles SHALL show the compatibility reason alongside status `skipped`.

#### Scenario: Run detail displays compatibility
- **WHEN** a run-detail card opens details for a profile with compatibility data
- **THEN** the card shows the compatibility badge and details show source, verdict, reason, and expandable evidence

#### Scenario: Legacy profile details
- **WHEN** details open for a profile with null or missing compatibility
- **THEN** the section reports compatibility as not reached without errors

#### Scenario: Compatibility-skipped profile explanation
- **WHEN** a profile was skipped by the compatibility gate
- **THEN** its card keeps status `skipped` and its details show the compatibility verdict and reason explaining the skip

### Requirement: Compatibility redaction in stats responses
When redaction is requested, redacted run/profile/stats API responses SHALL omit compatibility `evidence` and `reason` while retaining compatibility `source` and `verdict`. The UI SHALL hide compatibility evidence and reason in redacted mode and indicate that those details are hidden.

#### Scenario: Redacted compatibility details
- **WHEN** a redacted run detail or profile detail response includes a reached compatibility verdict
- **THEN** the compatibility source and verdict remain present while evidence and reason are absent

#### Scenario: Redacted UI hides compatibility prose
- **WHEN** the dashboard renders a profile in redacted mode
- **THEN** it shows compatibility source and verdict but does not display compatibility evidence or reason and indicates the prose is hidden
