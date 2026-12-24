# Design

## Context

See `proposal.md` for motivation and `specs/vm-sync/spec.md` for required behavior.

The VM copy at `simo@192.168.1.4:/home/simo/hinge-autoamation` is a plain directory with no `.git`, while the dev host is a Git working tree with local modifications. The VM already has `rsync` and the dev host has both `rsync` and `ssh`. Existing deployment scripts live in `scripts/` and use Bash with environment-variable overrides. Existing project skills live under `.agents/skills/<name>/SKILL.md`; OpenCode discovers them at project scope.

## Goals / Non-Goals

**Goals:**

- Provide one small shell entry point that mirrors the working tree onto the VM without Git metadata, planning files, caches, or VM runtime artifacts.
- Make destructive/overwriting behavior explicit and previewable by default.
- Prevent syncing over an active scheduled run or interactive emulator session.
- Wire the script into a project-scoped skill and README so agents and humans use the same safe workflow.
- Keep tests hermetic by using fake `ssh`/`rsync` executables instead of touching the VM.

**Non-Goals:**

- Building, saving, compressing, or loading the emulator Docker image.
- Seeding or synchronizing the `hinge_emulator_avd` Docker volume.
- Managing VM systemd units, `ntfy.env`, or SSH credentials.
- Running the scheduled runner or login helper remotely after syncing.
- Making the VM checkout a Git repository or adding a two-way merge/conflict workflow.

## Decisions

### Rsync snapshot with default preview

`scripts/sync_to_vm.sh` runs `rsync -az --delete --itemize-changes` from the repository root to the remote target and adds `--dry-run` unless `--apply` is passed. `--dry-run` and `--help` are accepted for clarity; unknown arguments exit `2`.

Alternatives considered:

- **`tar | ssh` pipeline**: avoids an rsync dependency and handles deletes awkwardly or requires separate remote cleanup. Rsync gives itemized output, deletion handling, and works with the already-installed VM tool.
- **Git push/pull**: the VM directory is not a repository and local work includes uncommitted changes and untracked files that need to reach the VM. Requiring commits would add friction and expose personal config history differently.
- **Plain `scp -r`**: cannot reliably remove stale files or preview changes and is slower for repeated syncs.
- **Apply by default**: rejected because overwriting a production scheduler tree should require an explicit opt-in, especially for agent-invoked runs.

### Explicit exclusion list protects VM state

The rsync invocation excludes `.git/`, `artifacts/`, `__pycache__/`, `*.py[cod]`, `.agents/`, and `openspec/`. These are either dev-only planning metadata, regenerated caches, or VM runtime output. Because rsync `--delete` protects excluded receiver paths unless `--delete-excluded` is passed, omitted flags keep `artifacts/` and other excluded VM files intact while still deleting stale files inside synced paths. The script never uses `--delete-excluded` and never references files outside the remote repository path, so `~/.config/hinge-autoamation/ntfy.env` is out of scope.

Alternative considered: **not using `--delete`** so nothing on the VM can disappear. Rejected because deleted/renamed Python modules or scripts would linger and be importable/executable on the VM; stale-file cleanup is the point of mirroring. The preview default shows deletions before `--apply`.

### Remote active-run guard before transfer

Before running rsync, the script runs one SSH command that checks:

1. `systemctl --user is-active --quiet hinge-emulator.service` — catches the scheduled service.
2. `docker ps --filter name=^/hinge-emulator$ --format '{{.Names}}'` matching `hinge-emulator` — catches the scheduled container or interactive login helper using the same container name.

The remote command returns distinct marker/status values for active-service, active-container, or idle. The local script maps any active state to a refusal with a clear message, and treats other SSH failure as a preflight error. No rsync call happens in either failure case.

Alternative considered: relying on the runner's own container cleanup or asking the operator to remember. Rejected because replacing files mid-run can mix module versions and produce confusing failures; an automated guard is cheap.

### Environment overrides and standard SSH auth

`HINGE_VM_HOST` defaults to `simo@192.168.1.4` and `HINGE_VM_PATH` defaults to `/home/simo/hinge-autoamation`. SSH and rsync come from `PATH`, with standard SSH config/agent/askpass handling. No credentials are embedded in the script or docs; tests prepend a fake bin directory to `PATH`. If password auth is needed, the invoking environment supplies an askpass helper (on this machine the existing global `ssh-simo` skill already provides one); credentials stay outside the repo and logs.

### Project-scoped skill under `.agents/skills`

Add `.agents/skills/sync-docker-vm/SKILL.md` with frontmatter `name: sync-docker-vm` and a description matching sync/deploy/update requests for the Docker VM or `192.168.1.4`. Its instructions:

1. Verify local changes/tests as appropriate before deploying.
2. Check whether `docker/emulator/Dockerfile` changed (requires image rebuild/transfer) versus only `entrypoint.sh` (used via bind mount).
3. Run the sync script without arguments to preview, inspect output, then run with `--apply`.
4. On active-run refusal, stop and report instead of stopping services or forcing sync.
5. Report changed files and any required image follow-up; do not start a live run automatically.

Alternative considered: global user skill. Rejected because the workflow and script belong to this repository and should travel with it; `.agents/skills` is already the project skill location used by OpenSpec.

### Script tests with fake SSH/rsync

`tests/test_sync_script.py` creates a temporary `PATH` with fake `ssh` and `rsync` scripts that log invocations and emulate statuses. Tests assert:

- default mode passes `--dry-run` and all exclusion/delete/target arguments;
- `--apply` omits `--dry-run`;
- active service and active container statuses exit non-zero and never call rsync;
- SSH preflight failure and rsync failure propagate non-zero;
- host/path overrides appear in the SSH target and rsync destination;
- `--help` works and unknown flags exit `2`;
- skill file/frontmatter and README references exist and mention the script and image caveat.

This avoids requiring network access or a live VM in the normal test suite.

### Image transfer remains a documented manual step

The script syncs `docker/emulator/entrypoint.sh` and `Dockerfile` text files, but does not rebuild/transfer the ~4.4 GB image. The existing bind mount uses the synced entrypoint immediately; Dockerfile changes still follow the documented `docker build` + `docker save | zstd | docker load` flow. Keeping image handling out of the script avoids a slow, privileged operation during routine code syncs; the skill/README explicitly prompt this check.

## Risks / Trade-offs

- **[Rsync `--delete` removes a file the operator expected to keep on the VM]** → Preview is the default and itemized output shows deletions; exclusions cover runtime artifacts and caches; the workflow requires reviewing the preview before `--apply`.
- **[Password-auth SSH inside non-interactive agent runs prompts or fails]** → Reuse the machine's askpass setup (e.g. `ssh-simo` helper environment) or SSH agent; failures stop before any rsync write.
- **[Active check misses a run started immediately after the check]** → Small TOCTOU window remains; sync is still refused during known active service/container states and docs tell operators not to deploy during the scheduled window. The runner can be stopped/avoided as needed.
- **[Remote lacks rsync or has an incompatible version]** → Preflight/rsync error exits non-zero; rsync is already installed on the target VM, and the script reports failures clearly.
- **[Exclusion list drifts from repository layout]** → Keep it in one documented array in the script, cover it with argument-assertion tests, and document exclusions in README.
- **[Stale Docker image after Dockerfile change]** → README and project skill explicitly call out Dockerfile rebuild/transfer; entrypoint-only changes are unaffected due to bind mount.

## Migration Plan

No data/config migration is needed. Add the script, skill, README section, and tests. Rollback removes those files and any references; the VM snapshot remains usable as before. First real use should be a preview run (`scripts/sync_to_vm.sh`) followed by `--apply` during an idle emulator window.
