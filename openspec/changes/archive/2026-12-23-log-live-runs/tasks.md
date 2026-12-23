# Tasks

## 1. Best-effort JSONL audit writer

- [x] 1.1 Add a dedicated audit-log writer that lazily creates `artifacts_dir`, appends UTF-8 JSON lines to `run-<timestamp>.jsonl`, flushes after each record, reports its path only after the first successful write, and disables itself after one warning on the first open/serialization/write failure; verify with unit tests for multi-record output and path exposure
- [x] 1.2 Add unit tests that an unwritable or failing log path never raises, emits at most one warning, and stops further write attempts; verify they pass

## 2. Runner audit records and summary

- [x] 2.1 Add a profile record builder producing sequence, profile name, vitals, extraction `complete`/`scrolls`, qualification fields, ranking order `{id, kind, topic}` and reason, selected prompt fields (including validated `photo_description` for photos), opener, and status, with `null` for unreached stages and no temporary screenshot paths; verify with unit tests for sent, skipped, failure-stop, and photo-prompt records
- [x] 2.2 Inject the audit writer into `Runner`/`run` (defaulting to a file writer from `config.artifacts_dir`) and keep existing tests isolated with fake or temporary writers; verify existing runner tests pass without writing to the repository `artifacts/` directory
- [x] 2.3 Write exactly one profile record at each terminal outcome (`sent` after confirmed advance, `skipped` after confirmed skip, or the profile's stop reason on failure stops) and the matching run record for stops with no profile; verify tests cover `sent`, `skipped`, `skip_unconfirmed`, `ranking_failed`, `opener_generation_failed`, `unconfirmed_send`, limit stop before any profile, and `max_likes_reached`
- [x] 2.4 Add optional `log_path` to `RunResult` and print `Log: <path>` in the live-run summary only when a log was written; verify summary/CLI tests and that dry-run and `--inspect-profile` create no `run-*.jsonl` file
- [x] 2.5 Update `README.md` to describe the per-run audit log location, fields, best-effort behavior, live-run-only scope, and gitignored personal-data warning; verify the documented filename and fields match the implemented records

## 3. Integration verification

- [x] 3.1 Run `python3 -m unittest discover -s tests` and verify the full suite passes with no new audit-log files created in the repository `artifacts/` directory
- [x] 3.2 Run `openspec validate log-live-runs --strict` and verify the change validates cleanly

## Workflow follow-up

- Archive the change after implementation and review.
