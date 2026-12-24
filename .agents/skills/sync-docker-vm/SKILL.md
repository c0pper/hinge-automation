---
name: sync-docker-vm
description: Synchronize the local hinge_auto development tree to the Docker Proxmox VM (simo@192.168.1.4:/home/simo/hinge-autoamation). Use when the user asks to sync, deploy, or push changes to the Docker server/VM, refresh the scheduled VM copy, or check for dev-to-VM drift.
---

# Sync development tree to the Docker VM

The scheduled automation runs from a plain copied snapshot on the Proxmox Docker VM (`192.168.1.4`), not from Git. Use the repository's sync script for one-way dev-to-VM updates; never copy credential files or start a live run merely to sync.

## Workflow

1. Verify local work before syncing:
   - Inspect `git status` / `git diff` to know what will be deployed.
   - Run `python3 -m unittest discover -s tests` (or at least the relevant tests) and stop if verification fails.
2. Check whether the Docker image needs attention:
   - Changes to `docker/emulator/entrypoint.sh` are used via the existing bind mount after sync; no image rebuild is needed.
   - Changes to `docker/emulator/Dockerfile` still require rebuilding `hinge-emulator:latest` on the dev host and reloading it on the VM per README (`docker save | zstd | docker load`); the sync script does not transfer the image.
3. Preview the sync:
   - Run `scripts/sync_to_vm.sh` with no arguments (dry-run is the default).
   - Review the itemized output: expected changes/deletions only, with `.git/`, `artifacts/`, `__pycache__/`, `*.py[cod]`, `.agents/`, and `openspec/` omitted.
4. Apply when the preview is correct:
   - Run `scripts/sync_to_vm.sh --apply`.
   - If the script refuses because `hinge-emulator.service` is active or the `hinge-emulator` container is running, stop and report. Do not stop services, force sync, or work around the guard without explicit user approval.
5. Verify and report:
   - Confirm the apply exited `0`; optionally rerun `scripts/sync_to_vm.sh` to verify no remaining changes.
   - Summarize what was synced and any Dockerfile/image follow-up.
   - Do not start a live run, login helper, or scheduled service as part of syncing unless the user separately asks.

## Safety and targeting

- Defaults: `HINGE_VM_HOST=simo@192.168.1.4`, `HINGE_VM_PATH=/home/simo/hinge-autoamation`; override only when the user requests another target.
- Use existing SSH authentication (SSH agent/askpass). Never put passwords or keys in the repository, logs, or command arguments.
- Never touch VM-local `~/.config/hinge-autoamation/ntfy.env` or `artifacts/`; the script excludes them and preserves them on the VM.
