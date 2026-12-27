# Tasks

## 1. Database foundation

- [x] 1.1 Add `hinge_auto/db.py` with connection creation, default path
  `<artifacts_dir>/hinge.db` plus `HINGE_DB_PATH` override, WAL/synchronous/
  foreign-key/busy-timeout pragmas, ordered schema migrations, `user_version`
  handling, schema-newer refusal, and a transactional revision counter; verify
  with unit tests for fresh creation, upgrade from an older schema, and
  refusing a newer schema without modifying the file.
- [x] 1.2 Add shared database test/fixture helpers (temporary DB, seeding
  runs/profiles/cache rows) and verify they create and read records without
  touching the network or global paths.
- [x] 1.3 Verify concurrent writer/reader behavior and interrupted-transaction
  behavior with tests: a committed profile/run row becomes visible to a second
  connection immediately, an uncommitted write is not visible, and an
  interrupted transaction leaves prior rows readable.

## 2. Legacy artifact importer

- [x] 2.1 Add `hinge_auto/importer.py` and the
  `python -m hinge_auto migrate-artifacts` CLI command to import
  `run-*.jsonl` logs and `model-cache/v1/{ranking,opener,compatibility}/*.json`
  entries into the database with idempotent inserts, per-source skipped
  counts/warnings, run start/stop metadata derivation, and untouched source
  files; verify with unit tests covering completed/in-progress logs, malformed
  lines, invalid cache files, repeated runs, and unchanged file contents/mtime.
- [x] 2.2 Add CLI parsing/dispatch tests for `migrate-artifacts` (including
  `--artifacts-dir`, `--db-path`, and config-driven default) and verify exit
  codes and reported counts in tests.

## 3. Audit writer, runner, and run identity

- [x] 3.1 Replace `audit_log.AuditLogWriter` file appends with transactional
  database writes, explicit run IDs, lazy initialization, best-effort disable/
  warn-once behavior, and protocol updates; verify tests for atomic profile/run
  persistence, no `run-*.jsonl` creation, failure isolation, and dry-run/
  inspection writing nothing.
- [x] 3.2 Update `runner.py` and `ProfileAuditRecord` serialization to use the
  writer's explicit `run_id` for photo paths and `RunResult` identity/database
  fields instead of parsing `target_path`; verify runner tests cover saved
  photo paths under `profile-photos/<run_id>/`, final run records, and stop
  records without a JSONL file.
- [x] 3.3 Update `cli.py` run summary output and notification `RunSummary`
  handling to expose/pass explicit `run_id` (keeping legacy `log_path` fallback
  parsing where needed); verify CLI and ntfy tests cover direct dashboard links
  from `run_id`, root fallback without a run ID, and unchanged notification
  privacy/error behavior.
- [x] 3.4 Update audit/notifications documentation in `README.md` for
  database-backed records, run ID summaries, and retention of legacy JSONL as
  import/backup material; verify the documented commands and field descriptions
  match the implemented behavior.

## 4. Stats scanner and profile browser

- [x] 4.1 Implement the SQLite-backed `StatsScanner` preserving existing
  methods and run/profile dictionary shapes, revision tracking from
  `artifact_meta.revision`, in-progress duration computation, summary mismatch
  detection, safe asset resolution, and transactional `delete_run` that
  deletes assets safely before cascade-deleting run/profile rows while leaving
  cache rows untouched; verify tests port current stats/delete coverage to DB
  fixtures plus unexpected auxiliary deletion failure rollback.
- [x] 4.2 Update `ProfileBrowser` and its tests to read database-backed
  snapshot rows with revision invalidation, verify malformed imported records
  are omitted/skipped, and confirm search/filter/sort/cursor/redaction behavior
  remains unchanged.
- [x] 4.3 Verify stats, vitals, and profile-browser integration tests pass
  against database fixtures (including completed/in-progress runs, legacy
  imported records, deletion, and refresh visibility).

## 5. Model result cache

- [x] 5.1 Back `result_cache.ModelResultCache` with `model_cache` rows while
  preserving key functions, validation-on-read, upsert/delete operations, and
  best-effort warn-once failure handling; verify tests for cache hits/misses,
  invalid/corrupt payloads, partial staged persistence, confirmed-send cleanup,
  and unwritable database behavior.
- [x] 5.2 Add tests verifying legacy cache files imported by the importer are
  reusable by `CachedRanker` and `CachedCompatibilityEvaluator` and that cache
  writes create no per-key JSON files.

## 6. Dashboard API and frontend compatibility

- [x] 6.1 Update `web/app.py` and `web/models.py` for database-backed records,
  nullable legacy `log_path`/`log_file`, preserved response schema and
  redaction/photo routes, and delete mode behavior; verify `test_web.py` and
  `test_dashboard_auth.py` pass with DB fixtures and cover read routes leaving
  stored records/assets unchanged.
- [x] 6.2 Update the frontend run identity display to prefer/use `run_id` when
  legacy `log_file` is absent and verify frontend tests/build (`npm test` or
  the project's existing web test command and `npm run build`) succeed.
- [x] 6.3 Update dashboard documentation in `README.md` for database-backed
  persistence, deletion behavior, and endpoint response changes; verify the
  documented API/deletion contract matches tests.

## 7. Docker and deployment

- [x] 7.1 Change `docker/dashboard/compose.yaml` to mount
  `../../artifacts:/artifacts:rw` and configure a writable container user
  mapping (configurable UID/GID defaulting to host uid/gid), update Docker
  examples/docs to match, and keep `HINGE_ALLOW_RUN_DELETE` disabled by
  default; verify `docker compose -f docker/dashboard/compose.yaml config`
  renders a writable mount and intended user settings.
- [x] 7.2 Add or update deployment tests/docs covering writable-artifact
  startup and read-only API behavior with deletion disabled; verify the
  dashboard can read/write SQLite companion files under the mounted directory
  when run with matching permissions.

## 8. Integration and migration verification

- [x] 8.1 Run the full Python test suite and web test/build suite and verify
  all pass with the new database backend.
- [x] 8.2 Run `migrate-artifacts` against a copy of the repository's
  `artifacts/` directory, compare imported stats/run/profile responses with the
  legacy expectations, and verify repeated import is idempotent and legacy
  files remain unchanged.
- [x] 8.3 Verify an end-to-end local scenario with a live-style run writing
  records while the dashboard reads: new in-progress/completed runs appear
  without restart, profile browsing updates via revision, and deletion of a
  completed run with deletion enabled removes only that run's records/assets.

## Workflow follow-up

- Archive the change after review and verification.
- Update the main spec purposes if they still refer to JSONL-only artifacts.
