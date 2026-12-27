# Tasks

## 1. Scanner deletion support

- [x] 1.1 Add scanner deletion errors and `StatsScanner.delete_run` validation for malformed/unknown IDs and in-progress runs; verify tests in `tests/test_stats.py` cover unknown, malformed, and in-progress returns without touching files.
- [x] 1.2 Implement safe target resolution for a run's JSONL log, recorded stop screenshot (including legacy relative/absolute forms, rejecting `..`, absolute outside root, non-regular files, and symlink escapes), and `profile-photos/<run_id>/` directory; verify tests cover safe deletion, missing optional artifacts, unsafe screenshot paths leaving outside files intact, and preservation of model-cache/debug/timer/other runs/unrelated files.
- [x] 1.3 Delete auxiliary artifacts before the log, evict the scanner cache under the existing lock, and verify tests cover immediate disappearance from scan/stats/profile data plus simulated auxiliary deletion failure leaving the run log discoverable.

## 2. Opt-in API and response flag

- [x] 2.1 Add `delete_enabled` to `StatsResponse` and populate it from the explicit `HINGE_ALLOW_RUN_DELETE=1` opt-in (with optional test override in `create_app`), defaulting to false; verify API tests assert the flag in both modes.
- [x] 2.2 Add `DELETE /api/runs/{run_id}` returning 204 on success, 403 when disabled (even for unknown IDs), 404 for unknown/malformed IDs, 409 for in-progress runs, and 500 on deletion errors; verify `tests/test_web.py` covers every status and that deleted runs vanish from stats, runs, detail, profiles, and photo endpoints.
- [x] 2.3 Document the delete endpoint and opt-in flag behavior in the README API section; verify documented paths and status codes match the implemented routes and tests.

## 3. Dashboard deletion flow

- [x] 3.1 Add the accessible confirmation modal (names the run, lists removed artifacts, Cancel/Delete actions, Escape/backdrop cancel, focus trap/restore, danger styling, pending/error states) and wire delete actions into the Runs table and run detail gated by `stats.delete_enabled` and completed state; verify `npm run build` in `web/` succeeds.
- [x] 3.2 Implement confirmed `DELETE` request handling: success closes the modal, shows feedback, refreshes stats, clears detail/`?run=`/hash and returns to overview when the open run was deleted; failure keeps the run visible with error detail; cancel sends no request; in-progress/disabled runs expose no actionable control. Verify through code-level checks plus a local API/UI smoke test or build check.

## 4. Deployment docs and integration

- [x] 4.1 Update README dashboard/privacy/deployment sections for default read-only mode, local and Docker opt-in commands (writable `:rw` mount plus `HINGE_ALLOW_RUN_DELETE=1`), what is deleted/preserved, irreversibility, and Docker Compose remaining read-only by default; verify documented commands match `docker/dashboard/compose.yaml` and `create_app` behavior.
- [x] 4.2 Run the full Python test suite (`uv run python -m unittest discover -s tests`), `openspec validate delete-runs-from-ui`, and `cd web && npm run build`; confirm all pass.

## Workflow follow-up

- Archive the change after review and implementation are complete.
- Verify archived main spec reflects the run deletion requirements.
