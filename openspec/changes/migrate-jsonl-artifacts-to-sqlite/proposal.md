# Proposal

## Why

Live-run audit records and cached model results are stored as per-run JSONL logs
and one JSON file per cache key. These file stores require full directory
scans and re-parsing for every dashboard query, cannot enforce record
uniqueness transactionally, and make a profile record span loosely coupled
files and lines. Moving both stores into one SQLite database under
`artifacts_dir` provides a queryable, transactional source of truth while
keeping binary assets and diagnostic logs as plain files.

## What Changes

- Store live-run audit records (runs and profile records) in a versioned
  SQLite database under `artifacts_dir` as the canonical source of truth.
- Store validated compatibility verdicts, rankings, and openers in the same
  database instead of `model-cache/v1/*/*.json` files.
- Add an idempotent importer that migrates existing `run-*.jsonl` logs and
  `model-cache` JSON entries into the database while leaving source files
  untouched; keep JSONL as a legacy/import format, not a live write target.
- Give each run an explicit run ID in storage, runner summaries, dashboard
  responses, and notification deep links instead of deriving it from a JSONL
  filename.
- Keep screenshots, profile photo thumbnails, `debug/` traces, and `timer/`
  logs as filesystem artifacts referenced from database records.
- Switch the dashboard Docker deployment and Compose service to mount
  `artifacts` writable so SQLite WAL readers/writers work; read routes remain
  non-modifying and deletion stays gated by `HINGE_ALLOW_RUN_DELETE=1`.
- **BREAKING**: new live runs no longer create `run-*.jsonl` files, and
  `log_path`-based run identification is replaced by `run_id`. Existing
  dashboards must run the importer (or rely on the legacy importer step) to
  see pre-migration history.

## Capabilities

### New Capabilities

- `artifact-storage`: Canonical SQLite artifact database for run audit
  records and model-result cache entries, including schema versioning,
  transactional writes, concurrent dashboard reads, record/asset separation,
  and idempotent legacy JSONL/JSON import.

### Modified Capabilities

- `discover-outreach`: Live-run audit records are written best-effort to the
  database rather than a JSONL file; run summaries expose the run ID and
  database location instead of a JSONL log path.
- `run-stats-dashboard`: The dashboard reads runs and profiles from the
  database, refreshes on live database changes, and deletes a run by deleting
  its database rows plus its safe screenshot/photo files; read routes still
  never modify stored data.
- `profile-result-cache`: Cache persistence, best-effort behavior, atomicity,
  corruption tolerance, and confirmed-send cleanup apply to database rows
  instead of per-key JSON files.
- `profiles-browser`: Cross-run profile browsing reads database-backed records
  and tolerates imported malformed legacy records as empty/skipped rather than
  file-scan failures.
- `run-summary-notification`: Dashboard deep links use the run's explicit run
  ID rather than parsing a JSONL log filename, with the existing root-link
  fallback when no run ID is available.

## Impact

- Storage and integration code: `hinge_auto/audit_log.py`,
  `hinge_auto/result_cache.py`, `hinge_auto/stats.py`,
  `hinge_auto/profile_browser.py`, `hinge_auto/runner.py`,
  `hinge_auto/cli.py`, `hinge_auto/ntfy.py`, `hinge_auto/web/app.py` and new
  database/importer modules.
- Dashboard deployment: `docker/dashboard/compose.yaml` and Docker/Compose
  docs switch from read-only to writable `artifacts` mount; container user
  permissions must allow writing the database and WAL files.
- Configuration and CLI: database path defaults under `artifacts_dir` (with
  environment override), and a migration command imports existing artifacts.
- API responses keep existing run/profile shapes; `run_id` becomes explicit and
  legacy `log_file`/`log_path` fields are retained only as compatibility
  metadata or removed as specified by the design.
- Tests and specs covering JSONL fixtures, cache files, run deletion, ntfy
  links, and Docker deployment need database-backed fixtures plus importer and
  concurrency coverage.
- Personal profile data remains plaintext in the gitignored `artifacts/`
  directory; no external service or new runtime dependency is introduced
  (`sqlite3` is part of the Python standard library).
