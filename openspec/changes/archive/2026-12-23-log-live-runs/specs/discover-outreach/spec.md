# Spec Delta

## ADDED Requirements

### Requirement: Live-run audit log
Every live run that passes preflight SHALL append UTF-8 JSON Lines records to one `run-<timestamp>.jsonl` file under `artifacts_dir`. Dry-run and profile-inspection modes SHALL NOT write an audit log. Temporary photo-prompt screenshot paths SHALL NOT be recorded in the audit log.

#### Scenario: Live run writes an audit log
- **WHEN** a live run starts processing profiles after preflight
- **THEN** it appends profile and run records to a single `run-<timestamp>.jsonl` file under `artifacts_dir`

#### Scenario: Dry-run writes no audit log
- **WHEN** the system runs in dry-run mode
- **THEN** it creates no audit log file

#### Scenario: Inspection writes no audit log
- **WHEN** the system runs in profile-inspection mode
- **THEN** it creates no audit log file

### Requirement: Profile audit record contents
Each profile audit record SHALL include its sequence number, profile name, vitals, qualification fields (source, verdict, cues, evidence, reason), extraction completeness, selected prompt, ranking order and reason, generated opener, and status. The selected prompt SHALL record kind, topic, answer, options, or validated photo description. Ranking order entries SHALL record candidate id, kind, and topic.

#### Scenario: Sent profile records all reached fields
- **WHEN** a qualified profile receives a confirmed like
- **THEN** its audit record contains the profile name and vitals, qualification fields, extraction completeness, selected prompt, ranking order and reason, generated opener, and status `sent`

#### Scenario: Skipped profile records only reached fields
- **WHEN** a profile is not qualified and is skipped
- **THEN** its audit record contains the sequence number, profile name, vitals, extraction completeness, qualification fields, and status `skipped`, without selected prompt, ranking, or opener fields

#### Scenario: Photo prompt uses validated description
- **WHEN** a photo prompt is selected for a qualified profile
- **THEN** the selected prompt records its kind, topic, and validated photo description rather than a temporary screenshot path

### Requirement: Profile audit terminal outcome
The system SHALL write a profile's audit record exactly once when that profile reaches a terminal outcome: a confirmed sent like (`sent`), a confirmed skip (`skipped`), or a run-stopping failure with status equal to that profile's stop reason. A failure stop SHALL record the fields from all stages reached before the stop.

#### Scenario: Skip failure uses stop reason as status
- **WHEN** a skip tap cannot be confirmed and the run stops with `skip_unconfirmed`
- **THEN** the profile's audit record has status `skip_unconfirmed`

#### Scenario: Ranking failure records reached fields
- **WHEN** prompt ranking fails and the run stops with `ranking_failed`
- **THEN** the profile's audit record contains profile, qualification, and extraction fields with status `ranking_failed`, and has no selected prompt or opener

#### Scenario: Unconfirmed send is not logged as sent
- **WHEN** an opener is generated and typed but the like is not confirmed and the run stops with `unconfirmed_send`
- **THEN** the profile's audit record contains the selected prompt and generated opener with status `unconfirmed_send`

### Requirement: Run audit record
For every logged live run that reaches a stop condition, the system SHALL write a final run audit record containing profiles seen, qualified, skipped, likes sent, stop reason, stop screenshot path, and audit log path. A run that stops before processing any profile SHALL still write the run record.

#### Scenario: Finished run records counts and paths
- **WHEN** a logged live run stops at the like cap after sending likes
- **THEN** its run audit record contains the final counts, stop reason `max_likes_reached`, the stop screenshot path, and the audit log path

#### Scenario: Early stop before any profile writes run record
- **WHEN** a logged live run stops at the limit prompt before processing any profile
- **THEN** its run audit record has zero profile and like counts, stop reason `limit_reached`, and the stop screenshot and audit log paths

### Requirement: Audit logging is best effort
Audit log creation and writes SHALL be best effort. If the log cannot be opened or written, the system SHALL continue the run without raising, altering device actions, changing the stop reason, or changing like counts. The system MAY emit one warning to stderr when logging fails.

#### Scenario: Unwritable log does not alter the run
- **WHEN** the audit log file cannot be created or written during a live run
- **THEN** the run still processes profiles, sends likes, and reports its normal stop reason and counts

## MODIFIED Requirements

### Requirement: Run summary
At the end of every run, the system SHALL report the number of profiles seen, qualified, skipped, and likes sent, the stop reason, and the path of any saved screenshot. For a live run with an audit log, the summary SHALL also report the audit log path.

#### Scenario: Summary after limit stop
- **WHEN** a run stops at the out-of-likes boundary
- **THEN** it prints counts for seen, qualified, skipped, and sent likes, the stop reason, the screenshot path, and the audit log path when a live-run audit log was written
