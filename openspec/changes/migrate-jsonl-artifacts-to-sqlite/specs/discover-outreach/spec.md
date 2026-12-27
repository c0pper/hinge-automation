# Spec Delta

## MODIFIED Requirements

### Requirement: Run summary
At the end of every run, the system SHALL report the number of profiles seen, qualified, skipped, and likes sent, the stop reason, and the path of any saved screenshot. For a live run that persisted audit records, the summary SHALL also report the run ID and the artifact database location.

#### Scenario: Summary after limit stop
- **WHEN** a run stops at the out-of-likes boundary
- **THEN** it prints counts for seen, qualified, skipped, and sent likes, the stop reason, the screenshot path, and for a live run with persisted audit records the run ID and artifact database location

#### Scenario: Dry run summary has no run ID
- **WHEN** a dry run finishes without persisting audit records
- **THEN** the summary omits the run ID and audit database details

### Requirement: Live-run audit log
Every live run that passes preflight SHALL persist its profile and run audit records in the canonical artifact database under `artifacts_dir` with a unique run ID, without creating a new `run-*.jsonl` log file. Dry-run and profile-inspection modes SHALL NOT write audit records. Temporary photo-prompt screenshot paths SHALL NOT be recorded in audit records.

#### Scenario: Live run writes an audit log
- **WHEN** a live run starts processing profiles after preflight
- **THEN** its profile and run records are stored in the artifact database under `artifacts_dir` with a unique run ID and no new `run-*.jsonl` file is created

#### Scenario: Dry-run writes no audit log
- **WHEN** the system runs in dry-run mode
- **THEN** it writes no audit run or profile records to the artifact database

#### Scenario: Inspection writes no audit log
- **WHEN** the system runs in profile-inspection mode
- **THEN** it writes no audit run or profile records to the artifact database

#### Scenario: Temporary screenshot paths are omitted
- **WHEN** a profile with a photo prompt is processed and recorded
- **THEN** its audit record contains no temporary photo-prompt screenshot paths

### Requirement: Run audit record
For every logged live run that reaches a stop condition, the system SHALL persist a final run audit record containing the run ID, profiles seen, qualified, skipped, likes sent, stop reason, and stop screenshot path. A run that stops before processing any profile SHALL still persist the run record.

#### Scenario: Finished run records counts and paths
- **WHEN** a logged live run stops at the like cap after sending likes
- **THEN** its stored run audit record contains the final counts, stop reason `max_likes_reached`, the stop screenshot path, and the run ID

#### Scenario: Early stop before any profile writes run record
- **WHEN** a logged live run stops at the limit prompt before processing any profile
- **THEN** its stored run audit record has zero profile and like counts, stop reason `limit_reached`, the stop screenshot path, and the run ID

### Requirement: Audit logging is best effort
Audit record persistence to the artifact database SHALL be best effort. If the database cannot be opened, initialized, or written, the system SHALL continue the run without raising, altering device actions, changing the stop reason, or changing like counts. The system MAY emit one warning to stderr when persistence fails.

#### Scenario: Unwritable log does not alter the run
- **WHEN** the artifact database location cannot be opened or written during a live run
- **THEN** the run still processes profiles, sends likes, and reports its normal stop reason and counts, and at most one warning is emitted
