# Tasks

## 1. Stdlib thumbnail module

- [x] 1.1 Add `hinge_auto/profile_photo.py` with `find_top_photo_card(nodes)` using the existing profile photo-card label pattern, top-down ordering, positive bounds validation, and video exclusion; verify with new `tests/test_profile_photo.py` cases for top photo, video skipped, photo-prompt card, absent card, and invalid bounds.
- [x] 1.2 Implement stdlib-only PNG decode, full-card bounds crop, downscale to a square PNG no larger than 256×256, and encode in `build_thumbnail_png`, preserving the full card including the heart overlay; verify with synthetic PNG fixtures covering RGB/RGBA, filter types, clamping, unsupported/corrupt inputs, and output dimensions.
- [x] 1.3 Implement `save_thumbnail` with safe `run_id` validation, atomic temp-file replace under `<artifacts_dir>/profile-photos/<run-id>/<sequence>.png`, relative POSIX path return, and swallowed failures with at-most-one warning; verify tests in `tests/test_profile_photo.py` for successful write, path traversal/unsafe run id rejection, and unwritable directory returning `None`.

## 2. Live extraction and audit records

- [x] 2.1 Add opt-in profile-photo capture to `extract_full_profile` (enabled only by live runs): capture one screenshot from a temporary file when the first top-down photo card is found after top confirmation, encode immediately, clean the temp directory, and skip silently on no card or any failure; verify extraction/runner tests show no extra taps/swipes for thumbnails and no capture work when disabled.
- [x] 2.2 Extend `ProfileAuditRecord`/`build_profile_record` with optional `photo` relative path serialized only when a thumbnail was saved; verify audit-log tests cover records with and without `photo` and confirm existing record fields stay unchanged.
- [x] 2.3 Wire live `Runner` to pass the capture flag, derive the run id from the audit log filename, save the thumbnail best-effort, and attach the relative `photo` path to every profile record path including early terminal stops after extraction; verify runner tests with temporary `artifacts_dir`s cover saved thumbnail reference, skipped/qualified/stopped outcomes, missing/invalid screenshot tolerance, and no `profile-photos` output from dry-run or inspection.
- [x] 2.4 Document thumbnail capture, storage path, best-effort behavior, and personal-data handling in `README.md`; verify the documented paths and commands match the implementation.

## 3. Dashboard API and redaction

- [x] 3.1 Preserve optional `photo` in `stats._normalize_profile` and add a path resolver that requires a relative path resolving to an existing regular file inside the artifacts root; verify stats tests cover normalized photo fields, missing files, absolute paths, and `..`/symlink escapes.
- [x] 3.2 Add `photo_url` to the run-detail profile model and response enrichment, and add `GET /api/runs/{run_id}/profiles/{sequence}/photo` serving the resolved PNG with 404 for unknown run/profile, missing file, or unsafe reference; verify `tests/test_web.py` covers existing thumbnail URL/bytes, missing and unsafe references, and older logs without `photo`.
- [x] 3.3 Clear profile photo references in `redact_run` and ensure redacted run-detail responses contain no photo URL or reference; verify stats/web tests cover redacted responses.
- [x] 3.4 Document the thumbnail route, `photo_url` field, and redaction behavior in `README.md`; verify the documented API behavior against `tests/test_web.py`.

## 4. Dashboard frontend

- [x] 4.1 Render a fixed-size rounded square thumbnail in `ProfileCard` next to sequence/name when `photo_url` exists and `redact` is false, using lazy loading and an error fallback, with a neutral placeholder when absent; verify `cd web && npm run build` succeeds and the built bundle contains the thumbnail rendering path.
- [x] 4.2 Add thumbnail/placeholder styles with fixed dimensions so cards do not shift layout between older and newer records, and ensure redacted mode renders no `<img>`; verify `cd web && npm run build` succeeds and inspect the built CSS/JS for the fixed thumbnail sizing and redact guard.

## 5. Integration verification

- [x] 5.1 Run `python3 -m unittest discover -s tests` and `cd web && npm run build`; verify the full Python suite and frontend build pass with no repository `artifacts/profile-photos/` files created by tests.
- [x] 5.2 Run `openspec validate add-profile-photo-thumbnails --strict`; verify the change validates with no errors.

## Workflow follow-up

- Rebuild/redeploy the dashboard container after frontend changes (`docker compose -f docker/dashboard/compose.yaml up --build`) and sync the runner/frontend to the VM using the `sync-docker-vm` workflow.
- Archive the change after implementation and review are complete.
