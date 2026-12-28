# Spec Delta

## ADDED Requirements

### Requirement: Rose activity in run audit records
Each live run's final audit record SHALL include rose-phase summary fields: `roses_sent`, `rose_status` (`not_attempted`, `unavailable`, `no_candidates`, `selection_failed`, `sent`, or `failed`), `rose_remaining` when observed, and scanned/eligible standout counts. Legacy records without these fields SHALL be treated as `not_attempted` with zero counts.

#### Scenario: Run record captures rose sent
- **WHEN** a live run scans Standouts with one available rose, selects a candidate, and confirms the rose send
- **THEN** its final run audit record reports `roses_sent` equal to 1, `rose_status` equal to `sent`, the observed remaining rose count, and scanned/eligible candidate counts

#### Scenario: Run record captures unavailable rose
- **WHEN** the rose phase opens Standouts and observes no positive remaining rose count
- **THEN** its final run audit record reports `roses_sent` equal to 0 and `rose_status` equal to `unavailable`

#### Scenario: Run record captures skipped or failed rose phase
- **WHEN** no qualified standout candidate is available, model selection fails, or the run stops after selection before a confirmed rose send
- **THEN** its final run audit record reports `roses_sent` equal to 0 and the matching `rose_status` of `no_candidates`, `selection_failed`, or `failed`

#### Scenario: Legacy run without rose fields
- **WHEN** an existing audit record has no rose-phase fields
- **THEN** reads treat it as `roses_sent` 0 and `rose_status` `not_attempted` without error

### Requirement: Terminal standout rose profile record
When the rose phase selects a standout profile, the run SHALL persist exactly one terminal rose profile record keyed to the run, written once at `sent` or the applicable run stop reason. The record SHALL include the standout name, card index, extraction summary, vitals, prompts, qualification, compatibility selection result, ranking, selected prompt, opener, and status.

#### Scenario: Sent standout rose record includes reached fields
- **WHEN** the selected standout receives a confirmed rose
- **THEN** its rose profile record contains the extracted profile, qualification, compatibility selection order/evidence/reason/candidate count, ranking order/reason, selected prompt, opener, card index, and status `sent`

#### Scenario: Failed standout rose record uses stop reason
- **WHEN** the selected standout is opened and the run stops before a confirmed rose send, such as `ranking_failed`, `opener_generation_failed`, `like_target_not_found`, `unconfirmed_send`, `like_flow_failed`, or `standout_target_not_found`
- **THEN** its rose profile record contains the fields reached before the stop and status equal to that stop reason

#### Scenario: No selected standout writes no rose profile record
- **WHEN** the rose phase is disabled, unavailable, has no eligible candidate, or fails selection before a standout is selected
- **THEN** no rose profile record is written for that run and only the run-level rose fields are recorded

### Requirement: Rose audit writes are best effort
Persisting the run rose summary or rose profile record SHALL be best-effort and SHALL NOT alter device actions, counts, stop reasons, or exit codes when the write fails.

#### Scenario: Rose audit write failure is isolated
- **WHEN** persisting the run rose summary or rose profile record fails
- **THEN** the live run continues with unchanged taps, sends, rose/like counts, stop reason, and exit code
