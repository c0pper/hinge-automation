# sync-to-docker-vm

Previewable rsync synchronization from the development tree to the Docker Proxmox VM, with active-run guards, preserved VM state, README documentation, and a project-scoped skill.

## Verification notes (2026-12-24)

- `bash -n scripts/sync_to_vm.sh` passed.
- `python3 -m unittest discover -s tests` passed: 332 tests OK.
- Read-only preview `scripts/sync_to_vm.sh` against `simo@192.168.1.4` exited `0`:
  - Active-run guard passed (service inactive, no running `hinge-emulator` container).
  - Itemized plan showed only expected synced paths: `README.md`, `hinge_auto/runner.py`, `tests/test_extraction.py`, `tests/test_runner.py`, new `scripts/sync_to_vm.sh`, and new `tests/test_sync_script.py`.
  - Excluded paths (`.git/`, `artifacts/`, `__pycache__/`, `*.py[cod]`, `.agents/`, `openspec/`) were omitted.
  - Before/after remote checksum snapshots matched; no VM files were modified.
