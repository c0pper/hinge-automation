# run-stats-dashboard Specification

## Purpose

Provide a local-only stats dashboard over live-run JSONL audit artifacts so run outcomes, profile processing, qualification, prompt selection, and run health can be reviewed across runs and while a run is in progress.

## Requirements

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

### Requirement: Local FastAPI service and SPA serving
The backend SHALL expose `GET /api/health`, `GET /api/stats`, `GET /api/runs`, and `GET /api/runs/{run_id}` as JSON endpoints and SHALL serve the built React frontend for the root and client-side routes. The service SHALL bind to `127.0.0.1` by default and SHALL NOT contact external network services.

#### Scenario: Health and stats endpoints
- **WHEN** the service is running locally
- **THEN** the health endpoint reports readiness and the stats endpoint returns dashboard JSON

#### Scenario: Frontend route
- **WHEN** a browser requests the root or a client-side dashboard route
- **THEN** the service serves the built frontend entry point, and missing build output produces a clear error instead of a misleading API response

### Requirement: Automatic stats refresh
The backend SHALL revalidate the artifact database on each stats request so newly committed, updated, or removed run records are reflected without restarting the service. The frontend SHALL refresh stats automatically while visible and SHALL reflect in-progress and newly completed runs without a manual reload.

#### Scenario: New run appears
- **WHEN** a live run commits a new run record while the dashboard is open
- **THEN** a subsequent refresh includes the new run without restarting the backend

#### Scenario: Run record is appended
- **WHEN** an in-progress run commits additional profile records or a final run record
- **THEN** the refreshed stats update the run's profiles, status, and duration

### Requirement: Redact personal data on request
API responses SHALL support redaction that removes or masks profile names and opener text when requested. The dashboard SHALL provide a way to enable redaction in the UI.

#### Scenario: Redacted detail
- **WHEN** a client requests run or stats data with redaction enabled
- **THEN** profile names and opener text are omitted or masked while aggregate counts remain available

### Requirement: Dashboard overview and navigation
The React frontend SHALL show summary cards, run history with stop reasons and durations, breakdowns for qualification verdicts, profile outcomes, and prompt kinds, and a per-run detail view. It SHALL show loading, empty, and error states clearly and SHALL keep all data display local to the browser session.

#### Scenario: Dashboard with data
- **WHEN** runs are available
- **THEN** the overview shows summary totals and breakdowns, and selecting a run opens its profile detail

#### Scenario: Dashboard with no data
- **WHEN** no run logs are available
- **THEN** the overview shows an empty state instead of broken charts or errors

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

### Requirement: Opt-in run deletion mode
The server SHALL enable run deletion only when configured with `HINGE_ALLOW_RUN_DELETE=1`. Otherwise the dashboard SHALL remain read-only: the stats response SHALL report `delete_enabled: false`, delete controls SHALL be hidden or disabled, and delete requests SHALL be rejected with HTTP 403. When enabled, the stats response SHALL report `delete_enabled: true`.

#### Scenario: Deletion disabled by default
- **WHEN** the server starts without `HINGE_ALLOW_RUN_DELETE=1` and a client requests deletion of an existing run
- **THEN** the stats response reports `delete_enabled: false`, the request returns HTTP 403, and all artifacts remain unchanged

#### Scenario: Deletion enabled explicitly
- **WHEN** the server starts with `HINGE_ALLOW_RUN_DELETE=1`
- **THEN** the stats response reports `delete_enabled: true` and deleting an existing completed run is allowed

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
