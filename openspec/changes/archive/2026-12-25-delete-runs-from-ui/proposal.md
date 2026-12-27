# Proposal

## Why

Artifacts accumulate personal profile data, screenshots, and thumbnails with no
way to remove old or unwanted runs from the dashboard. Users currently must
delete files by hand in `artifacts_dir`, and the dashboard is deliberately
read-only, so cleanup is error-prone and not available from the UI.

## What Changes

- Add explicit single-run deletion from the dashboard, available on run detail
  and in the Runs table, guarded by a confirmation dialog that names the run and
  the artifacts that will be removed.
- Add an opt-in deletion mode (`HINGE_ALLOW_RUN_DELETE=1`). When disabled, the
  dashboard stays fully read-only, hides/disables delete controls, and the API
  refuses deletion. Docker Compose remains read-only by default; documentation
  shows how to opt in with a writable artifacts mount.
- Add `DELETE /api/runs/{run_id}` that safely hard-deletes one completed run:
  its `run-*.jsonl` log, the recorded stop screenshot when it resolves safely
  inside `artifacts_dir`, and `profile-photos/<run_id>/` when present. Shared
  model cache, debug traces, timer artifacts, other runs, and unrelated files
  are never touched; paths escaping `artifacts_dir` or symlink escapes are
  refused. In-progress runs return `409`; unknown runs return `404`.
- Delete auxiliary files first and the run log last, synchronize deletion with
  the scanner cache so subsequent stats/run/profile requests no longer include
  the run, and surface clear success/failure feedback in the UI (including
  closing run detail if the deleted run was open).
- Extend Python API/scanner tests, frontend tests where present, Docker Compose,
  and README documentation. The core CLI and runner remain unchanged.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `run-stats-dashboard`: Allow opt-in deletion of completed runs from the
  dashboard and API, define exactly which run artifacts are removed, keep
  default operation read-only, reject in-progress deletion, and require the UI
  to confirm deletion and refresh after removal.

## Impact

- Backend: `hinge_auto/stats.py` (scanner cache invalidation and safe artifact
  deletion), `hinge_auto/web/app.py` (delete endpoint and mode flag), and
  response models if the delete-availability flag is exposed.
- Frontend: `web/src/App.jsx`, shared `web/src/ui.jsx`/styles as needed,
  confirmation dialog and Runs table/run-detail controls.
- Deployment/docs: `docker/dashboard/compose.yaml`, README dashboard and
  privacy sections describing the opt-in writable mode.
- Tests: `tests/test_stats.py`, `tests/test_web.py`, and frontend verification.
- No new dependencies; default dashboard behavior and existing audit log
  schema stay unchanged.
