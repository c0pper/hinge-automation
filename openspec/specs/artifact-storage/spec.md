# artifact-storage Specification

## Purpose

Provide one versioned local artifact database under `artifacts_dir` as the canonical store for live-run audit records and model-result cache entries, with safe concurrent access and migration from legacy JSONL and per-key JSON files.

## Requirements

### Requirement: Single artifact database for records and cache
Live-run audit records and validated model-result cache entries SHALL be stored in one local artifact database under the configured `artifacts_dir`. Stop screenshots, profile photo thumbnails, debug traces, and timer/progress logs SHALL remain filesystem files referenced from database records rather than being stored in the database.

#### Scenario: Live run writes records to the database
- **WHEN** a live run records a profile outcome and its final run summary
- **THEN** both are persisted as database records under `artifacts_dir` without creating a new `run-*.jsonl` file

#### Scenario: Cache entries share the database
- **WHEN** a validated compatibility verdict, ranking, or opener is cached
- **THEN** the cache entry is stored in the same artifact database without creating a per-key JSON file

#### Scenario: Binary and diagnostic artifacts stay files
- **WHEN** a run saves a stop screenshot, a profile thumbnail, and optional debug captures
- **THEN** those assets are written as files and database records reference their relative paths

#### Scenario: Legacy JSONL files are not rewritten
- **WHEN** the artifact database already contains an imported run and its legacy `run-*.jsonl` file still exists
- **THEN** running and serving the application leaves the legacy file unchanged and does not duplicate the run

### Requirement: Idempotent legacy artifact import
The system SHALL provide an import operation that loads existing `run-*.jsonl` audit logs and `model-cache` JSON entries from `artifacts_dir` into the artifact database. The import SHALL skip malformed lines or invalid entries without aborting, report imported and skipped counts, leave source files unchanged, and be idempotent when run repeatedly.

#### Scenario: Import existing history
- **WHEN** the importer runs over an artifacts directory containing completed and in-progress `run-*.jsonl` logs and cached ranking, opener, and compatibility files
- **THEN** all readable runs, profiles, and valid cache entries appear in the database with their recorded fields preserved

#### Scenario: Repeated import does not duplicate records
- **WHEN** the importer runs a second time over the same artifacts directory
- **THEN** previously imported runs, profiles, and cache entries are not duplicated and the reported totals are unchanged

#### Scenario: Malformed legacy input is skipped
- **WHEN** a legacy log contains a malformed or partial line, or a cache file contains invalid JSON
- **THEN** the importer skips that record or entry, reports it in skipped counts, and imports the remaining valid data

#### Scenario: Import leaves source artifacts untouched
- **WHEN** the importer processes legacy logs and cache files
- **THEN** their contents and modification times remain unchanged

### Requirement: Database schema lifecycle
The artifact database SHALL record its schema version. Opening an older supported schema SHALL upgrade it in order before reads or writes proceed, and opening a database with a newer unsupported schema SHALL fail with a clear error instead of modifying or serving it.

#### Scenario: Older schema is upgraded
- **WHEN** the application opens a database created with an older supported schema version
- **THEN** the database is upgraded to the current schema and existing records remain readable

#### Scenario: Newer schema is refused
- **WHEN** the application opens a database whose schema version is newer than it supports
- **THEN** startup or the request fails with a clear error and the database file is not modified

### Requirement: Safe concurrent reads and writes
The artifact database SHALL support a live run writing audit records while the dashboard reads without blocking corruption or partial records. Each profile or run record SHALL become visible atomically after commit, and an interrupted write SHALL NOT leave a partially visible record.

#### Scenario: Live record appears without restart
- **WHEN** a live run commits a profile record or final run record while the dashboard is running
- **THEN** a subsequent dashboard refresh includes the new or updated run without restarting the dashboard

#### Scenario: Reader never sees a partial record
- **WHEN** the dashboard reads while a live run is writing a profile record
- **THEN** the dashboard sees either the complete committed record or no record for that profile, never a partial one

#### Scenario: Interrupted write preserves existing data
- **WHEN** a write is interrupted before commit
- **THEN** previously committed runs, profiles, and cache entries remain readable and uncorrupted

### Requirement: Artifact database deployment access
The artifact database SHALL default to a path inside `artifacts_dir` and MAY be overridden by configuration. The default Docker and Compose dashboard deployment SHALL mount `artifacts` writable so database reads and writer coordination files work, while dashboard read routes SHALL still leave stored data unchanged and deletion SHALL remain gated by `HINGE_ALLOW_RUN_DELETE=1`.

#### Scenario: Default Compose deployment starts with writable artifacts
- **WHEN** the dashboard is started with the repository Compose configuration
- **THEN** the `artifacts` directory is mounted writable and the dashboard can read the database and coordinate with an active live writer

#### Scenario: Writable mount does not enable read-route writes
- **WHEN** a client requests stats, runs, run detail, profiles, or photos with deletion disabled
- **THEN** no run, profile, cache, or asset data is modified even though the mount is writable

#### Scenario: Custom database path is honored
- **WHEN** the database path is configured to a custom location
- **THEN** the runner and dashboard both read and write that configured database instead of the default under `artifacts_dir`
