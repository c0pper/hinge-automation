# Spec Delta

## ADDED Requirements

### Requirement: Rose activity totals and breakdowns
The `/api/stats` response SHALL include `totals.roses_sent`, `totals.summary_roses_sent`, and `breakdowns.rose_statuses` counting every recorded rose status across runs, with legacy or missing statuses counted as `not_attempted`. Discover profile counts, like counts, and summary mismatch detection SHALL remain unchanged by rose activity.

#### Scenario: Aggregate rose counts across runs
- **WHEN** readable runs include a sent rose, an unavailable rose, and a legacy run without rose fields
- **THEN** the stats response reports the matching total `roses_sent`, summary rose total, and `rose_statuses` counts including `not_attempted`

#### Scenario: No rose data yet
- **WHEN** all readable runs are legacy records without rose fields
- **THEN** the stats response reports zero roses sent and `not_attempted` counts without errors

### Requirement: Run summary and detail rose fields
Run summary responses SHALL include `roses_sent`, `rose_status`, `rose_remaining`, `rose_candidates_scanned`, and `rose_candidates_eligible`, using zero/null/`not_attempted` defaults for legacy runs. Run detail SHALL include an optional `rose` object containing the terminal standout rose profile record when present and null otherwise.

#### Scenario: Run detail exposes selected standout rose
- **WHEN** a client requests run detail for a run with a sent standout rose
- **THEN** the response includes its rose summary fields and a `rose` object with profile data, selection result, ranking, selected prompt, opener, card index, and status `sent`

#### Scenario: Legacy or no-selection run detail
- **WHEN** a client requests run detail for a legacy run or a run where no standout was selected
- **THEN** rose summary fields use legacy defaults and `rose` is null without error

### Requirement: Rose dashboard overview and run presentation
The Overview SHALL show a Roses Sent KPI using total `roses_sent` with summary comparison context and a rose-status breakdown card. The Runs table SHALL show per-run rose counts, and run detail SHALL show rose summary metadata and, when `rose` is present, a Standout rose section with the selected profile details, compatibility selection reason and evidence, prompts, ranking, selected prompt, and opener, or a clear empty state when absent.

#### Scenario: Overview with rose activity
- **WHEN** the Overview renders stats containing sent and unavailable roses
- **THEN** it shows the Roses Sent KPI and rose-status breakdown with those counts

#### Scenario: Run detail displays standout rose
- **WHEN** a user opens detail for a run with a rose profile record
- **THEN** the run shows rose metadata and a Standout rose section with the selected profile, selection reason/evidence, selected prompt, and opener

#### Scenario: Runs without rose data
- **WHEN** the dashboard renders runs with no rose record
- **THEN** rose counts/statuses show legacy/not-attempted defaults and run detail shows a clear no-rose empty state without errors

### Requirement: Rose detail redaction
Redacted run and stats responses and UI SHALL retain rose counts, statuses, card index, and non-identifying profile details while masking the rose profile name, omitting its opener, and omitting compatibility selection evidence and reason. The redacted UI SHALL indicate that hidden rose profile prose is unavailable.

#### Scenario: Redacted run detail rose record
- **WHEN** a client requests redacted run detail for a run with a rose profile record
- **THEN** the rose name is masked, opener is absent, selection evidence and reason are absent, and counts/statuses remain available

#### Scenario: Redacted UI hides rose prose
- **WHEN** the dashboard renders a rose section in redacted mode
- **THEN** it masks the profile name and does not display opener or selection evidence/reason while indicating those details are hidden

### Requirement: Rose records follow run deletion
Deleting a completed run SHALL remove its rose summary fields and rose profile record together with the run's existing records and artifacts, leaving no orphaned rose data visible in stats, runs, or run detail.

#### Scenario: Delete run with rose deletes rose detail
- **WHEN** a client deletes a completed run that has a rose profile record
- **THEN** the deletion succeeds and subsequent stats and run endpoints no longer report that run or its rose data
