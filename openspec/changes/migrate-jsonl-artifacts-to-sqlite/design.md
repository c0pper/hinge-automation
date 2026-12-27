# Design

## Context

See proposal.md - Why and specs for observable behavior. Current storage and
integration seams:

- `audit_log.AuditLogWriter` appends `artifacts/run-<timestamp>.jsonl`; the
  runner derives run IDs and thumbnail paths from its filename.
- `stats.StatsScanner` scans every `run-*.jsonl`, caches parses by
  mtime/size, and feeds web endpoints and `ProfileBrowser` via
  `snapshot()`, `scan()`, `get_run()`, `get_stats()`, `delete_run()`, and
  `artifacts_dir`.
- `result_cache.ModelResultCache` stores one JSON file per key under
  `model-cache/v1/{ranking,opener,compatibility}/`.
- The dashboard Compose service mounts `artifacts` read-only; deletion is
  separately gated by `HINGE_ALLOW_RUN_DELETE=1`.
- Python's stdlib `sqlite3` is available in both the host environment and the
  dashboard container; no new runtime dependency is needed.

## Goals / Non-Goals

**Goals:**

- Make one SQLite database the canonical store for run/profile audit records
  and model-cache entries while preserving existing API response shapes.
- Keep the existing `StatsScanner` and `ModelResultCache` public methods so
  `web/app.py`, `ProfileBrowser`, and cached ranker wrappers change minimally.
- Provide an idempotent, non-destructive importer for existing JSONL and cache
  files.
- Support concurrent live-run writes and dashboard reads with immediate
  visibility and atomic records.
- Keep binary assets, debug traces, and timer logs as filesystem artifacts.

**Non-Goals:**

- Do not normalize every nested profile structure into child tables; the
  hybrid schema keeps contract-shaped JSON columns.
- Do not migrate debug traces or timer/progress logs into the database.
- Do not push all profile-browser filtering/sorting into SQL; keep its Python
  query logic over database-loaded records for behavior parity.
- Do not add encryption or change redaction semantics; existing filesystem
  privacy and API redaction remain the boundary.
- Do not make automatic background migration mandatory; the importer is an
  explicit operation before cutover.

## Decisions

### Hybrid database schema

Use small relational tables for indexed entities and contract-shaped JSON
columns for nested payloads. Rationale: minimizes migration risk and preserves
exact normalized output from `stats.py` and `profile_browser.py`, while still
providing transactional storage, uniqueness, and indexed lookups.

Proposed schema (schema version in `PRAGMA user_version`, currently `1`):

```sql
CREATE TABLE artifact_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
); -- e.g. revision counter for dashboard refresh fingerprints

CREATE TABLE runs (
  run_id TEXT PRIMARY KEY,
  start_time TEXT NOT NULL,              -- ISO timestamp parsed from legacy/run id
  stop_time TEXT,                        -- from run record/screenshot when known
  state TEXT NOT NULL,                   -- completed | in_progress
  stop_reason TEXT,
  profiles_seen INTEGER,
  qualified INTEGER,
  skipped INTEGER,
  likes_sent INTEGER,
  screenshot_path TEXT,
  log_path TEXT                          -- legacy JSONL path metadata only, nullable
);

CREATE TABLE profiles (
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL,
  profile_name TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'unknown',
  extraction_complete INTEGER NOT NULL DEFAULT 0,
  extraction_scrolls INTEGER NOT NULL DEFAULT 0,
  qualification_json TEXT,
  compatibility_json TEXT,
  ranking_json TEXT,
  selected_prompt_json TEXT,
  prompts_json TEXT NOT NULL DEFAULT '[]',
  vitals_json TEXT NOT NULL DEFAULT '[]',
  opener TEXT,
  photo TEXT,
  PRIMARY KEY (run_id, sequence)
);

CREATE TABLE model_cache (
  kind TEXT NOT NULL,                    -- ranking | opener | compatibility
  key TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  last_used_at TEXT,
  PRIMARY KEY (kind, key)
);

CREATE INDEX profiles_status_idx ON profiles(status);
CREATE INDEX runs_start_time_idx ON runs(start_time);
```

- `runs` stores recorded summary counts separately from profile rows so
  `summary_mismatch` remains detectable.
- Profile records are written once when terminal; primary key collision is
  treated as a write conflict/ignore rather than duplicate rows. Importer uses
  `INSERT OR IGNORE` semantics keyed by `(run_id, sequence)`.
- `artifact_meta.revision` (monotonic integer incremented in the same
  transaction as every run/profile/cache mutation) supplies the revision string
  for `StatsScanner.snapshot()` and `ProfileBrowser` cache invalidation.
- Alternatives: fully normalized vitals/prompts/ranking tables (rejected for
  churn and little current benefit; can be added by a later migration) and
  storing whole run documents as JSON blobs (rejected because it loses
  per-profile uniqueness/indexing and transactional deletion granularity).

### Database location, pragmas, and connections

- Default path: `<artifacts_dir>/hinge.db`. Override with `HINGE_DB_PATH`
  (read by both runner and dashboard); when set it takes precedence over
  `artifacts_dir` for database storage while assets remain under
  `artifacts_dir`.
- Open with `journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`,
  `busy_timeout=5000`. WAL allows dashboard readers during live-run writes.
- Use short-lived transactions and a connection per operation/thread (or
  per-request) rather than sharing a connection across FastAPI threadpool
  workers. Keep `StatsScanner`'s lock around its local snapshot/revision
  bookkeeping.
- Add `hinge_auto/db.py` for connection creation, schema bootstrap/migrations,
  pragmas, and revision helpers. Migrations are ordered `(version, SQL)`
  steps applied in a transaction; refusing `user_version > supported` with a
  clear exception prevents downgrade corruption.
- For read operations, use a deferred read transaction so a stats/run/profile
  response sees a consistent snapshot. Read routes issue only `SELECT`
  statements; opening the database may create/update SQLite companion files
  in the writable mount, but logical stored content is never changed.

### Audit persistence and explicit run identity

- Replace `AuditLogWriter` internals with database writes while retaining the
  avoidable-crash contract: initialize schema/lazily open on first write,
  commit each record transactionally, on any failure disable the writer, warn
  once, and never raise into the run loop.
- Extend the writer/`AuditWriter` protocol with explicit `run_id` (from the
  timestamp `run-YYYYMMDD-HHMMSS-ffffff`), `database_path`, `write`, and
  `close`. Keep a compatibility `path` property only if existing call sites
  still need a logical identifier during the transition; new runner code must
  not parse `target_path`. `Runner._save_profile_photo` uses `run_id`, and
  `RunResult` gains `run_id` and `audit_db_path` fields. Legacy `log_path`
  stays nullable for API compatibility/tests.
- `run_id` remains in the existing `run-<timestamp>` format so dashboard deep
  links and existing URL contracts are unchanged.
- CLI summary prints the run ID and artifact database path; dry-run/inspection
  continue to write nothing.

### Dashboard storage adapter and API compatibility

- Implement `StatsScanner` over the database, preserving method signatures and
  returned run/profile dictionaries:
  - `_build_run` converts stored columns + JSON payloads into the same shape
    (`run_id`, `start_time`, `stop_time`, `duration_seconds`, `state`,
    `stop_reason`, `summary`, `screenshot_path`, `log_path`, `profile_counts`,
    `summary_mismatch`, `profiles`).
  - `log_file`/`log_path` remain present fields for API/frontend
    compatibility; imported runs retain legacy values, new runs expose null
    and the UI displays `run_id` instead of requiring `log_file`.
  - revision comes from `artifact_meta.revision` (plus maybe run state), so
    every committed write/import/delete invalidates `ProfileBrowser` caches.
  - `delete_run` validates `run_id`, checks completed state, resolves safe
    screenshot/photo paths, deletes asset files first while retaining records
    if auxiliary deletion fails, then deletes the run row (cascade profiles)
    in a transaction. Cache rows are untouched.
- Keep `profile_browser.ProfileBrowser` unchanged except for source records and
  `resolve_profile_photo` behavior; malformed imported data is already
  normalized by the importer/storage loader.

### Cache storage

- Keep `ModelResultCache` methods (`load_*`, `store_*`, `delete_*`) and
  validation calls unchanged; back them with `model_cache` rows keyed by
  `(kind, key)`.
- Store serialization stays JSON in `payload_json` so the same validation
  functions parse it exactly as before. Loads treat missing/corrupt/invalid
  rows as misses and warn at most once per cache instance.
- `store_*` uses an upsert in a short transaction; `delete_*` removes the row.
  `forget()` semantics remain three targeted deletes. Connection/open errors
  warn once and return `False`/`None` without affecting the run.

### Legacy importer

- Add `hinge_auto/importer.py` and a CLI command
  `python -m hinge_auto migrate-artifacts --config PATH` (or
  `--artifacts-dir DIR` / `--db-path PATH`) that:
  1. Creates/upgrades the database.
  2. Globs sorted `run-*.jsonl` files, parses valid JSON lines using the
     existing `stats._parse_file`/normalization semantics, derives run
     identity/start time from the filename, derives stop time/reason from the
     run record screenshot filename as today, and imports each run/profile
     with `INSERT OR IGNORE`.
  3. Scans `model-cache/v1/{ranking,opener,compatibility}/*.json`, validates
     entries with the existing cache parser/validation functions, and inserts
     valid rows with `INSERT OR IGNORE`.
  4. Reports counts of imported/skipped runs, profiles, and cache entries,
     plus per-source warnings for malformed input; exits successfully after a
     clean pass and never deletes/modifies source files.
- Import is idempotent because primary keys match legacy file/record
  identities and reruns ignore existing rows. In-progress legacy logs import a
  run with `state=in_progress` and no final record.
- Legacy files remain in place as backup/export material; automatic import on
  dashboard startup is intentionally omitted to keep read/startup behavior
  explicit and predictable.

### Notifications and run identity

- Add `run_id: str | None` to `ntfy.RunSummary`; `build_summary_message` and
  `send_run_summary` use it first and fall back to parsing a legacy
  `log_path` only for old call sites/tests. CLI populates `run_id` from
  `RunResult`. Dashboard link/fallback behavior stays identical.

### Docker/deployment changes

- Change `docker/dashboard/compose.yaml` volume to
  `../../artifacts:/artifacts:rw` and configure a writable container user
  (for example a configurable `HINGE_DASHBOARD_UID`/`GID` defaulting to the
  typical host uid/gid `1000:1000`, or documented `user:` override) so the
  dashboard can write SQLite WAL/SHM files. Update README Docker examples to
  use writable mounts and matching user permissions, while keeping deletion
  disabled unless `HINGE_ALLOW_RUN_DELETE=1`.
- Read-only dashboard mount is no longer the default; read-only route
  enforcement and authentication remain code-level protections. Keep the
  existing deletion security checks for symlinks/outside paths.

## Risks / Trade-offs

- **SQLite on bind mounts / network filesystems** → WAL and locking are
  reliable on local filesystems; document that `artifacts_dir` should be local
  disk, use `busy_timeout`, and keep transactions short.
- **Writable dashboard mount increases blast radius** → dashboard still only
  issues `SELECT` on read routes unless deletion is explicitly enabled;
  container user should have minimal permissions; consider limiting writable
  access to the database directory if needed.
- **History invisible before import** → migration instructions run the
  importer before deploying the new version; legacy files stay untouched as
  backup, and importer reports skipped/malformed counts.
- **Existing tests rely on JSONL/cache files** → preserve `StatsScanner` /
  `ModelResultCache` public APIs, add DB fixture helpers, and keep legacy
  parser tests focused on import behavior.
- **Database corruption or schema downgrade** → refuse newer schemas clearly,
  never silently overwrite, keep legacy JSONL backups, and allow rollback by
  reverting code while legacy files are still present (model cache files also
  remain untouched until cleanup).
- **Lost cache cleanup if DB delete fails** → cache cleanup remains best-effort
  like today; cache rows can be retried/ignored on next run.
- **Notification/dashboard `log_path` consumers** → make fields nullable and
  update frontend/ntfy to prefer `run_id`; retain legacy `log_path` values for
  imported runs.

## Migration Plan

1. Add `db.py`, schema bootstrap, and `StatsScanner`/writer/cache integration
   behind existing interfaces; add importer and tests first using temporary
   databases.
2. Run `python -m hinge_auto migrate-artifacts --config config.json` against
   the artifacts directory; verify counts and compare dashboard responses for
   imported runs against the previous JSONL scanner behavior.
3. Deploy updated runner and dashboard; update Compose/Docker mounts to
   writable and configure container UID/GID; enable `HINGE_ALLOW_RUN_DELETE=1`
   only where intended.
4. Keep legacy `run-*.jsonl` and `model-cache` files unchanged as backup
   during verification; remove them only in a later explicit cleanup if
   desired.
5. Rollback: stop new version, restore previous code; because legacy files are
   untouched and new runs exist only in the DB, run an export/import path or
   retain the previous version until the new DB is trusted (consider adding a
   JSONL export command as a follow-up, not required for cutover).
