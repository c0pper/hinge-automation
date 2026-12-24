# Proposal

## Why

The development working tree lives on this machine while the scheduled automation runs from a plain copied snapshot on the Proxmox Docker VM (`simo@192.168.1.4:/home/simo/hinge-autoamation`). Updating that snapshot is currently an undocumented manual copy process: the VM copy has no Git metadata, there is no sync script or project workflow, and local edits can silently be missing from the VM (observed drift in `hinge_auto/runner.py` and tests). That risks scheduled runs executing stale code and makes routine iteration error-prone.

## What Changes

- Add a documented `scripts/sync_to_vm.sh` that synchronizes the project working tree to the Docker VM over SSH/rsync, previewing planned changes by default and requiring an explicit `--apply` to write.
- Make the script safe for the scheduled VM: refuse while the emulator service or container is active, exclude Git/planning metadata, caches, and VM runtime `artifacts/`, delete stale synced files inside synced paths, preserve VM-local secrets/config outside the repository, and fail clearly on SSH/rsync errors.
- Add a project-scoped skill (`.agents/skills/sync-docker-vm/SKILL.md`) invoked for sync/deploy-to-Docker-VM requests, guiding local verification, preview/apply, active-run handling, Docker image caveat, and reporting.
- Document the script, options, environment overrides, exclusions, safety guards, skill usage, and Docker image rebuild/reload caveat in `README.md`.
- Add script tests covering preview/apply, exclusions and deletion behavior, active-service/container refusal, configurable target, and error propagation.

## Capabilities

### New Capabilities

- `vm-sync`: safe, previewable synchronization of the local project tree to the Docker Proxmox VM, including active-run guards, preserved VM state, and the documented project skill workflow.

### Modified Capabilities

None.

## Impact

- New `scripts/sync_to_vm.sh`; uses `rsync` and `ssh` on the dev host and `rsync` on the VM (both present), relying on existing SSH authentication without storing credentials in the repository.
- New `.agents/skills/sync-docker-vm/SKILL.md` project skill.
- `README.md`: deployment and layout documentation updates.
- New `tests/test_sync_script.py` (with documentation/skill checks if kept in the same suite).
- No changes to Hinge automation behavior, config schema, scheduled runner/login helper semantics, or Docker image contents; image rebuild/reload remains a separately documented manual step when the image itself changes.
