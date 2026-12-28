# Spec Delta

## MODIFIED Requirements

### Requirement: Read live-run artifacts safely
The dashboard backend SHALL read run and profile records from the artifact database under the configured `artifacts_dir` without modifying stored records or asset files through read, stats, run-detail, profile, or photo routes. Only an explicitly enabled deletion request may remove data. Malformed or partial legacy records SHALL be skipped during import and SHALL NOT fail requests; unrelated files and directories SHALL be ignored.

#### Scenario: Valid and partial logs
- **WHEN** the database contains complete and in-progress runs and an imported legacy log had a malformed line
- **THEN** the backend returns stats for all valid stored records and the skipped malformed line does not cause a request failure

#### Scenario: No artifacts present
- **WHEN** the artifact database does not exist or contains no runs
- **THEN** the backend returns empty stats with zero totals rather than an error and does not modify unrelated files

#### Scenario: Read routes leave artifacts untouched
- **WHEN** a client requests stats, runs, run detail, profile lists, profile details, or profile photos
- **THEN** every stored run, profile, cache record, screenshot, and thumbnail remains unchanged

### Requirement: Identify completed and in-progress runs
A stored run with a final `run` record SHALL be reported as completed with its stop reason and summary counts. A run with profile records but no final `run` record SHALL be reported as in progress; its duration SHALL be computed to the current time until a stop timestamp is available.

#### Scenario: Completed run
- **WHEN** a stored run has profile records and a final run record
- **THEN** the run is listed as completed with its stop reason, summary counts, and stop-to-start duration

#### Scenario: In-progress run
- **WHEN** a stored run has profile records but no final run record
- **THEN** the run is listed as in progress with each flushed profile record visible and an elapsed time measured from its start timestamp

### Requirement: Aggregate run and profile metrics
The stats response SHALL include total runs, completed and in-progress run counts, total likes sent, profiles processed, status and stop-reason breakdowns, qualification verdict counts, selected prompt kind counts, extraction completeness, and average extraction scrolls. Per-profile totals SHALL prioritize profile records while run summary counts remain available for comparison.

#### Scenario: Aggregate totals across runs
- **WHEN** multiple stored or imported runs are present
- **THEN** the stats response totals likes, profiles, and breakdowns across all stored runs and exposes per-run summaries

#### Scenario: Mismatched run summary
- **WHEN** a completed run's summary counts differ from its profile records
- **THEN** the response reports both instead of hiding the discrepancy

### Requirement: Expose per-run detail
The backend SHALL provide a run index and per-run detail from stored records containing metadata, profile records, qualification and ranking results, all recorded profile prompts with answers or options, selected prompts, and opener text for that run. Legacy profile records imported without a stored prompt list SHALL expose an empty prompt list without error. Requests for unknown run identifiers SHALL return not found rather than another run's data.

#### Scenario: Known run detail
- **WHEN** the client requests the detail for an existing completed stored run
- **THEN** the response contains that run's metadata and profile records in sequence order

#### Scenario: Unknown run detail
- **WHEN** the client requests a run identifier that does not exist in the artifact database
- **THEN** the backend responds with not found

### Requirement: Automatic stats refresh
The backend SHALL revalidate the artifact database on each stats request so newly committed, updated, or removed run records are reflected without restarting the service. The frontend SHALL refresh stats automatically while visible and SHALL reflect in-progress and newly completed runs without a manual reload.

#### Scenario: New run appears
- **WHEN** a live run commits a new run record while the dashboard is open
- **THEN** a subsequent refresh includes the new run without restarting the backend

#### Scenario: Run record is appended
- **WHEN** an in-progress run commits additional profile records or a final run record
- **THEN** the refreshed stats update the run's profiles, status, and duration

### Requirement: Delete one completed run and its artifacts
`DELETE /api/runs/{run_id}` SHALL hard-delete one completed run's database run record and its profile records, its recorded stop screenshot when safely inside `artifacts_dir`, and its `profile-photos/<run_id>/` directory when present. Other runs, shared model-cache entries in the database, `debug` or `timer` content, and unrelated files SHALL NOT be deleted. Successful deletion SHALL return HTTP 204; in-progress runs SHALL be refused with HTTP 409 and left unchanged.

#### Scenario: Completed run is removed everywhere
- **WHEN** a client deletes an existing completed run
- **THEN** the response is HTTP 204, that run's database rows, associated stop screenshot, and profile-photo directory are gone, and subsequent stats, runs, run-detail, profile, and photo responses no longer include the run

#### Scenario: In-progress run is refused
- **WHEN** a client requests deletion of a run that has no final run record
- **THEN** the response is HTTP 409 and the run's database rows and thumbnail files remain unchanged

#### Scenario: Missing optional artifacts do not block deletion
- **WHEN** a completed run's recorded stop screenshot or profile-photo directory is already absent
- **THEN** deletion still succeeds and removes the remaining run records and artifacts

#### Scenario: Shared and unrelated artifacts are preserved
- **WHEN** a completed run is deleted while cached model results, `debug`, `timer`, other runs, other profile-photo directories, and unrelated files exist
- **THEN** only the targeted run's own database records and artifacts are removed and all other records and files remain

#### Scenario: Failed auxiliary deletion keeps the run discoverable
- **WHEN** removing an associated screenshot or profile-photo directory fails
- **THEN** the response reports an error and the run's database records are not removed, so the run remains visible on refresh

### Requirement: Run deletion rejects unknown and unsafe targets
Unknown or malformed run identifiers SHALL return HTTP 404 without removing records or files. Run deletion SHALL NOT remove files outside `artifacts_dir`: recorded screenshot paths that are unsafe or not stop-screenshot regular files SHALL be skipped without modifying any outside target, and profile-photo deletion SHALL not follow symlinks.

#### Scenario: Unknown run is not found
- **WHEN** a client requests deletion of a run identifier that does not correspond to a stored run
- **THEN** the response is HTTP 404 and no records or files are removed

#### Scenario: Unsafe recorded paths are not followed
- **WHEN** a run record references an absolute path, a path containing `..`, or a path that symlink-resolves outside `artifacts_dir`
- **THEN** the referenced outside file is left untouched while the run's own safe records and artifacts are deleted
