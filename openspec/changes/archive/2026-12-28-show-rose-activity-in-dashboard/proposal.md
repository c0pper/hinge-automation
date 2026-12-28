# Proposal

## Why

Live runs now prioritize spending an available Standouts rose on the most
compatible standout profile, but the dashboard only shows Discover likes and
profiles. The rose phase is visible only in progress logs and the `Roses sent`
summary line: rose outcomes, the selected standout, its compatibility
selection reason, and the sent opener are not persisted in the audit database,
so operators cannot review or trust how limited roses are being used.

## What Changes

- Persist Standouts rose activity in the artifact database: extend run audit
  records with rose summary fields (`roses_sent`, `rose_status`,
  `rose_remaining`, scanned/eligible candidate counts) and store one optional
  terminal rose profile record per run with the selected standout's extracted
  profile, qualification, compatibility selection result, prompt ranking,
  selected prompt, opener, card position, and terminal status.
- Write the rose summary with the final run record and write the rose profile
  record best-effort when the selected standout reaches a terminal outcome
  (sent or stop reason), using the same fail-safe audit semantics as profiles.
- Expose rose activity in dashboard APIs: totals and rose-outcome breakdowns in
  `/api/stats`, rose summary fields in run summaries, and an optional `rose`
  detail object in `/api/runs/{run_id}`. Legacy runs report zero rose counts /
  no rose detail without errors.
- Show rose information in the Overview (Roses Sent KPI and rose-outcome
  breakdown), Runs table (rose count), and run detail (rose status meta and a
  Standout rose section with profile details, selection reason/evidence,
  selected prompt, and opener), including legacy empty states.
- Extend redaction so redacted run/stats responses and UI hide the rose
  profile name, opener, and selection evidence/reason while keeping rose
  counts, statuses, and non-identifying profile details consistent with
  existing profile redaction.
- Delete rose records with their run (database cascade) and preserve the
  existing Discover profile metrics, Profiles page semantics, and run summary
  mismatch checks.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `discover-outreach`: live-run audit records gain rose summary fields and a
  terminal Standout rose audit record capturing selection, ranking, opener,
  and outcome.
- `run-stats-dashboard`: stats and run-detail APIs, redaction, and the
  Overview/Runs/run-detail UI expose rose counts, statuses, and the selected
  standout rose record.

## Impact

- Database/storage/audit: `hinge_auto/db.py` schema migration v2,
  `hinge_auto/storage.py`, `hinge_auto/audit_log.py`, and `hinge_auto/stats.py`.
- Runner: `hinge_auto/runner.py` records the rose phase summary and terminal
  standout rose profile as it scans, selects, and sends, including failure stop
  paths, without changing live device actions.
- Web/API/UI: `hinge_auto/web/models.py`, `hinge_auto/web/app.py`,
  `web/src/App.jsx`, `web/src/ProfileDetails.jsx` (or a shared detail
  component), and supporting styles/tests.
- Docs/tests: README dashboard/run-summary/audit documentation, Python and
  frontend tests for migration, persistence, stats aggregation, redaction,
  API models, UI rendering, and run deletion cascade.
- Stored rose data remains plaintext in the gitignored `artifacts/hinge.db`
  like existing profile records; no external service or new dependency is
  introduced.
