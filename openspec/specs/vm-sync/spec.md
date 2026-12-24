# vm-sync Specification

## Purpose

Safely synchronize the local development working tree to the Proxmox Docker VM that runs the scheduled Hinge automation, with previewable changes, active-run protection, preserved VM state, and a project skill for invocations.

## Requirements

### Requirement: Preview by default and write only on explicit apply

The sync command SHALL preview the planned file changes without modifying the VM when invoked normally, and SHALL transfer files only when invoked with `--apply`.

#### Scenario: Default invocation previews without writing
- **WHEN** the sync script is run without `--apply`
- **THEN** it performs an rsync dry-run against the configured VM target, shows the planned additions, modifications, and deletions, and does not write any remote files

#### Scenario: Apply performs the synchronization
- **WHEN** the sync script is run with `--apply` and the remote preflight passes
- **THEN** it synchronizes the selected local project files to the configured remote path and exits `0` on success

### Requirement: Synchronize project files and remove stale synced files

The sync script SHALL mirror the current project working tree to the VM target path and SHALL remove files under synced paths that no longer exist locally.

#### Scenario: Changed and removed files are propagated
- **WHEN** a local project file has changed or was deleted since the last sync and the script runs with `--apply`
- **THEN** the changed file is updated on the VM and the deleted file is removed from the VM within synced paths

#### Scenario: Transfer or connection failure is reported
- **WHEN** SSH preflight or rsync fails
- **THEN** the script exits non-zero with an error message instead of reporting a successful sync

### Requirement: Preserve excluded VM-local state and secrets

The sync script SHALL exclude Git metadata, VM `artifacts/`, Python caches, and development-only planning/agent directories, and SHALL NOT read, copy, overwrite, or print VM-local secrets outside the synced paths.

#### Scenario: Excluded paths survive apply with delete enabled
- **WHEN** the VM contains files under `artifacts/`, `.git/`, `__pycache__/`, `.agents/`, or `openspec/` and the script runs with `--apply`
- **THEN** those paths are excluded from the transfer and remain untouched on the VM

#### Scenario: VM-local secret config is untouched
- **WHEN** the VM has `~/.config/hinge-autoamation/ntfy.env` or similar local secret configuration
- **THEN** the sync script neither includes it in the transfer nor modifies or logs its contents

### Requirement: Refuse synchronization while the VM emulator is active

Before any transfer, the sync script SHALL check the VM's scheduled emulator service and running emulator container and SHALL refuse to synchronize while either is active.

#### Scenario: Active scheduled service blocks sync
- **WHEN** the VM reports `hinge-emulator.service` as active and the script is invoked in preview or apply mode
- **THEN** the script exits non-zero with a clear message and performs no file transfer

#### Scenario: Running emulator container blocks sync
- **WHEN** a running Docker container named `hinge-emulator` is present on the VM
- **THEN** the script exits non-zero with a clear message and performs no file transfer

### Requirement: Target and authentication are configurable without stored credentials

The sync script SHALL default to `simo@192.168.1.4` and `/home/simo/hinge-autoamation`, allow host and remote path overrides through environment variables, and rely on standard SSH authentication without storing credentials in the repository.

#### Scenario: Environment overrides select another target
- **WHEN** the host and remote path environment overrides are set
- **THEN** SSH preflight and rsync use those overridden values instead of the defaults

#### Scenario: Missing dependencies fail clearly
- **WHEN** a required local tool such as `ssh` or `rsync` is unavailable
- **THEN** the script exits non-zero before attempting any remote change with a message naming the missing requirement

### Requirement: Documented project skill guides VM synchronization

The project SHALL include a project-scoped skill triggered by requests to sync or deploy changes to the Docker VM, describing the safe preview-then-apply workflow, local verification, active-run refusal, image rebuild caveat, and result reporting.

#### Scenario: Skill is discoverable for Docker VM sync requests
- **WHEN** an agent receives a request to sync, deploy, or update code on the Docker VM or `192.168.1.4`
- **THEN** the project-scoped skill's name and description match that request and direct the agent to the sync script

#### Scenario: Skill enforces the safe workflow
- **WHEN** the skill is invoked to synchronize changes
- **THEN** it instructs running local verification, previewing changes before applying, stopping on the script's active-run refusal, checking whether a Docker image rebuild is required, and reporting the applied changes

### Requirement: Deployment documentation covers sync usage and image caveat

`README.md` SHALL document the sync script's usage, preview/apply behavior, overrides, exclusions, active-run guard, project skill invocation, and when emulator image rebuild/reload is or is not required.

#### Scenario: README documents script and skill
- **WHEN** a maintainer reads the deployment documentation
- **THEN** it explains how to preview and apply a sync, the preserved/excluded paths, the active-run refusal, and how to invoke the project skill

#### Scenario: README explains image caveat
- **WHEN** a maintainer changes `docker/emulator/entrypoint.sh` or `docker/emulator/Dockerfile`
- **THEN** the documentation states that entrypoint changes are used via the existing bind mount without an image rebuild, while Dockerfile changes still require building and transferring the image
