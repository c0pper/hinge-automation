# Design

## Context

See `proposal.md` for motivation and the `run-stats-dashboard` delta spec for
required behavior. Today `hinge_auto/stats.py` scans `run-*.jsonl` files under
`artifacts_dir` with a lock-protected mtime/size parse cache and never modifies
files; `hinge_auto/web/app.py` exposes read-only FastAPI routes and
`hinge_auto/web/models.py` validates responses. Run artifacts may include the
JSONL log, one stop screenshot under `artifacts_dir` referenced by the final
`run` record, and thumbnails under `profile-photos/<run_id>/`. The Docker
image mounts artifacts read-only and the README promises read-only operation
by default. Personal data in artifacts makes accidental deletion a privacy and
data-loss concern.

## Goals / Non-Goals

**Goals:**
- Opt-in single-run hard deletion with a small, auditable backend surface.
- Delete only artifacts owned by the chosen run and never follow unsafe paths.
- Keep scans/API caches coherent immediately after deletion.
- Provide a clear, accessible confirmation flow in the existing React UI.
- Preserve default read-only behavior and existing CLI/runner behavior.

**Non-Goals:**
- Bulk selection, multi-run deletion, undo/trash, or automatic retention
  policies.
- Deleting debug traces, timer logs/screenshots, or shared model-cache entries.
- Authentication or CSRF protection (service remains local-only; destructive
  action is opt-in).

## Decisions

### Opt-in mode exposed through the stats response

Read `HINGE_ALLOW_RUN_DELETE == "1"` when `create_app` is built (optionally
accept an `allow_delete` argument for tests, defaulting to the env check).
Add `delete_enabled: bool` to `StatsResponse` from `GET /api/stats`. The UI
already polls stats for both overview and run detail, so it can gate all
delete controls on this flag without another endpoint. `DELETE
/api/runs/{run_id}` checks the flag first and returns HTTP 403 when disabled,
even if the run is unknown, keeping disabled servers strictly read-only.

Alternative: infer writability from the filesystem or let deletes fail with
EACCES. Rejected because a read-only volume cannot be distinguished from an
unexpected permission problem and the UI should not show broken controls.

### Deletion lives on the scanner under its existing lock

Add `StatsScanner.delete_run(run_id, now=...)` raising typed errors for not
found, in-progress, and filesystem failure. It validates the run identifier
against the same `run-<timestamp>` pattern, acquires the scanner lock, scans
current files to locate the run, refuses any run without a final `run` record,
resolves deletion targets, removes auxiliary artifacts first and the JSONL log
last, then evicts the affected cache entries. Holding the lock serializes
deletion with scans and cache updates. If deleting an auxiliary file fails, the
log stays in place and the API returns a server error so the run remains
discoverable; if the final log unlink fails, the run also remains.

Alternative: delete inside the fastapi route via pathlib. Rejected because it
bypasses cache coherence and duplicates the artifact rules.

### Safe target resolution

- Run log: the matched file under `artifacts_dir` only (`run_id` is validated,
  not joined from arbitrary user input).
- Stop screenshot: take `screenshot_path` from the run's final record, require
  the basename pattern of a stop screenshot, resolve relative paths against
  the artifacts root (and tolerate the legacy `artifacts/stop-...` prefix and
  absolute paths inside the root), then require the resolved regular file's
  parent to be the artifacts root and its real path to stay inside the root.
  Missing/unsafe/non-regular targets are skipped without touching outside
  files.
- Profile photos: only `artifacts_dir/profile-photos/<run_id>` when it resolves
  inside the root, is a real directory (not a symlink), and remove it with
  `shutil.rmtree`; never traverse symlinks.
- Never touch `model-cache`, `debug`, `timer`, other run logs, or unrelated
  entries.

Alternative: `shutil.move` to a trash folder. Rejected to keep the one-run
hard-delete contract and avoid retaining personal data.

### API contract

`DELETE /api/runs/{run_id}` returns `204 No Content` on success, `403` when
deletion is disabled, `404` for unknown/invalid IDs, `409` for in-progress
runs, and `500` with detail if filesystem deletion fails. No model additions
are needed beyond `delete_enabled` on `StatsResponse`; the frontend already
uses `readErrorDetail` for error text.

### Accessible UI confirmation and refresh

Use the existing design-system styles plus a centered modal confirmation
pattern (same accessibility approach as the profile sheet: `role="dialog"`,
`aria-modal`, focus trap/restore, Escape to cancel, backdrop click to cancel).
The dialog names the run ID and summarizes removals (audit log, stop
screenshot, profile thumbnails), with Cancel and a danger-styled Delete
button. Pass `deleteEnabled` and an `onDeleteRequest` callback into the Runs
table and `RunDetail`:

- Show a delete icon/button per completed run in the Runs table and a Delete
  run action in run-detail meta only when `delete_enabled` is true and the run
  is completed. Omit/disable for in-progress runs and when disabled.
- Confirm sends `DELETE /api/runs/{id}` and disables buttons while pending.
  Success closes the dialog, shows the existing snackbar feedback, refreshes
  stats, and if the deleted run was open clears detail state, `?run=`, and
  incompatible hash and navigates to the overview. Refresh also removes it
  from any loaded Profiles data on the next poll.
- Failure keeps the dialog open with the server detail/error, leaves the run
  displayed, and does not modify URL state.

### Deployment and documentation

Keep `docker/dashboard/compose.yaml` read-only by default. Update README:
default deletion is disabled; local opt-in is `HINGE_ALLOW_RUN_DELETE=1 uv run
uvicorn ...`; Docker opt-in requires a writable bind mount (`:rw`) and
`-e HINGE_ALLOW_RUN_DELETE=1`. Document what is deleted, what is preserved,
and privacy caveats about irreversible deletion.

## Risks / Trade-offs

- [Deleting while a run is writing] → reject in-progress runs with 409; only
  completed runs are deletable.
- [Path traversal or symlink escape via recorded screenshot/photo paths] →
  strict pattern checks, realpath containment under `artifacts_dir`, skip
  unsafe targets, and tests for absolute/`..`/symlink cases.
- [Partial deletion leaves run in mixed state] → delete auxiliary files
  before the log; on auxiliary failure keep log and report error; stats
  scanner picks up whatever remains on next refresh.
- [Accidental deletion] → opt-in env flag, accessible explicit confirmation
  naming the run, and read-only Docker default.
- [UI stale after deletion] → evict scanner cache immediately and call existing
  stats refresh; detail navigation clears `?run=` so refresh does not request
  the deleted run.

## Migration Plan

Additive and opt-in: existing installations without `HINGE_ALLOW_RUN_DELETE=1`
keep read-only behavior and existing artifacts untouched. Rollback is removing
the route/UI flag and `delete_enabled` field; deleted artifacts are not
recoverable, so documentation warns users before enabling the mode.
