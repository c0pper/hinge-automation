# Spec Delta

## Purpose

Provide a local-only stats dashboard over live-run JSONL audit artifacts so run outcomes, profile processing, qualification, prompt selection, and run health can be reviewed across runs and while a run is in progress.

## ADDED Requirements

### Requirement: Read live-run artifacts safely
The dashboard backend SHALL read `run-*.jsonl` files from the configured `artifacts_dir` without modifying, truncating, or deleting any artifact. Unrelated files and directories SHALL be ignored, and unreadable files or malformed or partial JSONL lines SHALL be skipped without failing the request.

#### Scenario: Valid and partial logs
- **WHEN** the artifacts directory contains complete logs, an in-progress log, a malformed line, and unrelated files
- **THEN** the backend returns stats for all readable records and skips the malformed line and unrelated files

#### Scenario: No artifacts present
- **WHEN** the artifacts directory contains no run logs or does not exist
- **THEN** the backend returns empty stats with zero totals rather than an error

### Requirement: Identify completed and in-progress runs
A run log containing a final `run` record SHALL be reported as completed with its stop reason and summary counts. A log with profile records but no `run` record SHALL be reported as in progress; its duration SHALL be computed to the current time until a stop timestamp is available.

#### Scenario: Completed run
- **WHEN** a log contains profile records and a final `run` record
- **THEN** the run is listed as completed with its stop reason, summary counts, and stop-to-start duration

#### Scenario: In-progress run
- **WHEN** a log contains profile records but no final `run` record
- **THEN** the run is listed as in progress with each flushed profile record visible and an elapsed time measured from its start timestamp

### Requirement: Aggregate run and profile metrics
The stats response SHALL include total runs, completed and in-progress run counts, total likes sent, profiles processed, status and stop-reason breakdowns, qualification verdict counts, selected prompt kind counts, extraction completeness, and average extraction scrolls. Per-profile totals SHALL prioritize profile records while run summary counts remain available for comparison.

#### Scenario: Aggregate totals across runs
- **WHEN** multiple run logs are present
- **THEN** the stats response totals likes, profiles, and breakdowns across all readable logs and exposes per-run summaries

#### Scenario: Mismatched run summary
- **WHEN** a completed run's summary counts differ from its profile records
- **THEN** the response reports both instead of hiding the discrepancy

### Requirement: Expose per-run detail
The backend SHALL provide a run index and per-run detail containing metadata, profile records, qualification and ranking results, selected prompts, and opener text for that run. Requests for unknown run identifiers SHALL return not found rather than another run's data.

#### Scenario: Known run detail
- **WHEN** the client requests the detail for an existing completed run
- **THEN** the response contains that run's metadata and profile records in sequence order

#### Scenario: Unknown run detail
- **WHEN** the client requests a run identifier that does not exist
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
The backend SHALL revalidate the artifacts directory on each stats request so newly created, appended, or removed run logs are reflected without restarting the service. The frontend SHALL refresh stats automatically while visible and SHALL reflect in-progress and newly completed runs without a manual reload.

#### Scenario: New run appears
- **WHEN** a new run log is created while the dashboard is open
- **THEN** a subsequent refresh includes the new run without restarting the backend

#### Scenario: Run record is appended
- **WHEN** an in-progress log receives additional profile records or a final `run` record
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
