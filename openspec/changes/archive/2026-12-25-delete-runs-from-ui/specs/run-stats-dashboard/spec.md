# Spec Delta

## MODIFIED Requirements

### Requirement: Read live-run artifacts safely
The dashboard backend SHALL read `run-*.jsonl` files from the configured `artifacts_dir` without modifying, truncating, or deleting artifacts through read, stats, run-detail, profile, or photo routes. Only an explicitly enabled deletion request may remove artifacts. Unrelated files and directories SHALL be ignored by scans, and unreadable files or malformed or partial JSONL lines SHALL be skipped without failing the request.

#### Scenario: Valid and partial logs
- **WHEN** the artifacts directory contains complete logs, an in-progress log, a malformed line, and unrelated files
- **THEN** the backend returns stats for all readable records and skips the malformed line and unrelated files

#### Scenario: No artifacts present
- **WHEN** the artifacts directory contains no run logs or does not exist
- **THEN** the backend returns empty stats with zero totals rather than an error

#### Scenario: Read routes leave artifacts untouched
- **WHEN** a client requests stats, runs, run detail, profile lists, profile details, or profile photos
- **THEN** every artifact file remains present with unchanged contents and modification time

## ADDED Requirements

### Requirement: Opt-in run deletion mode
The server SHALL enable run deletion only when configured with `HINGE_ALLOW_RUN_DELETE=1`. Otherwise the dashboard SHALL remain read-only: the stats response SHALL report `delete_enabled: false`, delete controls SHALL be hidden or disabled, and delete requests SHALL be rejected with HTTP 403. When enabled, the stats response SHALL report `delete_enabled: true`.

#### Scenario: Deletion disabled by default
- **WHEN** the server starts without `HINGE_ALLOW_RUN_DELETE=1` and a client requests deletion of an existing run
- **THEN** the stats response reports `delete_enabled: false`, the request returns HTTP 403, and all artifacts remain unchanged

#### Scenario: Deletion enabled explicitly
- **WHEN** the server starts with `HINGE_ALLOW_RUN_DELETE=1`
- **THEN** the stats response reports `delete_enabled: true` and deleting an existing completed run is allowed

### Requirement: Delete one completed run and its artifacts
`DELETE /api/runs/{run_id}` SHALL hard-delete one completed run's `run-*.jsonl` log, its recorded stop screenshot when safely inside `artifacts_dir`, and its `profile-photos/<run_id>/` directory when present. Shared `model-cache`, `debug`, or `timer` content, other runs, and unrelated files SHALL NOT be deleted. Successful deletion SHALL return HTTP 204; in-progress runs SHALL be refused with HTTP 409 and left unchanged.

#### Scenario: Completed run is removed everywhere
- **WHEN** a client deletes an existing completed run
- **THEN** the response is HTTP 204, that run log and its associated stop screenshot and profile-photo directory are gone, and subsequent stats, runs, run-detail, profile, and photo responses no longer include the run

#### Scenario: In-progress run is refused
- **WHEN** a client requests deletion of a run that has no final `run` record
- **THEN** the response is HTTP 409 and the run log and its thumbnail files remain unchanged

#### Scenario: Missing optional artifacts do not block deletion
- **WHEN** a completed run's recorded stop screenshot or profile-photo directory is already absent
- **THEN** deletion still succeeds and removes the remaining run artifacts

#### Scenario: Shared and unrelated artifacts are preserved
- **WHEN** a completed run is deleted while `model-cache`, `debug`, `timer`, other run logs, other profile-photo directories, and unrelated files exist
- **THEN** only the targeted run's own artifacts are removed and all other files remain

#### Scenario: Failed auxiliary deletion keeps the run discoverable
- **WHEN** removing an associated screenshot or profile-photo directory fails
- **THEN** the response reports an error and the run log is not removed, so the run remains visible on refresh

### Requirement: Run deletion rejects unknown and unsafe targets
Unknown or malformed run identifiers SHALL return HTTP 404 without removing files. Run deletion SHALL NOT remove files outside `artifacts_dir`: recorded screenshot paths that are unsafe or not stop-screenshot regular files SHALL be skipped without modifying any outside target, and profile-photo deletion SHALL not follow symlinks.

#### Scenario: Unknown run is not found
- **WHEN** a client requests deletion of a run identifier that does not correspond to a scanned `run-*.jsonl` file
- **THEN** the response is HTTP 404 and no files are removed

#### Scenario: Unsafe recorded paths are not followed
- **WHEN** a run record references an absolute path, a path containing `..`, or a path that symlink-resolves outside `artifacts_dir`
- **THEN** the referenced outside file is left untouched while the run's own safe artifacts are deleted

### Requirement: Dashboard run deletion flow
The dashboard SHALL offer deletion only for completed runs when deletion is enabled, from the Runs table and run detail. Deletion requires explicit confirmation naming the run; cancelling sends no request. Success shows feedback, refreshes stats, and returns from open detail to overview. Failure keeps the run visible and shows its error. Controls are hidden or disabled when deletion is disabled or the run is in progress.

#### Scenario: Confirmation and cancellation
- **WHEN** the user activates delete for a completed run and cancels the confirmation dialog
- **THEN** no delete request is sent and the UI state is unchanged

#### Scenario: Delete from the Runs table
- **WHEN** the user confirms deletion of a completed run from the Runs table
- **THEN** the run is removed from the table and dashboard totals refresh without a manual page reload

#### Scenario: Delete from run detail
- **WHEN** the user confirms deletion while viewing that run's detail
- **THEN** the UI returns to the overview, reports success, and shows stats without the deleted run

#### Scenario: Failed deletion shows error and keeps run
- **WHEN** the delete request fails
- **THEN** the run remains displayed and the UI reports the failure

#### Scenario: Unavailable deletion has no actionable control
- **WHEN** deletion is disabled or a listed run is in progress
- **THEN** the dashboard does not expose an actionable delete action for that run
