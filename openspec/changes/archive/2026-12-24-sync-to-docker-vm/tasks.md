# Tasks

## 1. Sync script and tests

- [x] 1.1 Add `scripts/sync_to_vm.sh` with executable bit, usage documentation, `--apply`/`--dry-run`/`--help` argument handling (unknown arguments exit `2`), default target `simo@192.168.1.4:/home/simo/hinge-autoamation` with `HINGE_VM_HOST`/`HINGE_VM_PATH` overrides, and required-tool checks for `ssh`/`rsync`; verify with `bash -n scripts/sync_to_vm.sh`, `--help` exit `0`, and an unknown argument exiting `2`.
- [x] 1.2 Implement the SSH preflight active-run guard (refuse on active `hinge-emulator.service` or running `hinge-emulator` container before any rsync), the default dry-run rsync invocation with `--itemize-changes` and `--delete`, the explicit `--apply` mode, and the exclusion list (`.git/`, `artifacts/`, `__pycache__/`, `*.py[cod]`, `.agents/`, `openspec/`) without `--delete-excluded`; verify preview prints a plan and exits `0`, apply omits dry-run, and active states or SSH/rsync failures exit non-zero without a write.
- [x] 1.3 Add `tests/test_sync_script.py` with fake `ssh`/`rsync` executables that assert preview-by-default, apply mode, exclusions/delete flags, active-service and active-container refusal, preflight/rsync error propagation, host/path overrides, and help/unknown-flag handling; run `python3 -m unittest tests.test_sync_script` and verify all pass.

## 2. Project-scoped skill

- [x] 2.1 Add `.agents/skills/sync-docker-vm/SKILL.md` with frontmatter `name: sync-docker-vm` and a trigger description covering syncing/deploying changes to the Docker VM or `192.168.1.4`, and instructions covering local verification, Dockerfile-versus-entrypoint image caveat, preview then `--apply`, stopping on active-run refusal, and result reporting without starting live runs or handling credentials; verify the file is readable, frontmatter is valid, and it references `scripts/sync_to_vm.sh`.
- [x] 2.2 Extend `tests/test_sync_script.py` with assertions that the project skill exists with the expected name/trigger keywords, references the sync script, and documents preview/apply, active-run refusal, and the image rebuild caveat; run `python3 -m unittest tests.test_sync_script` and verify all pass.

## 3. Deployment documentation

- [x] 3.1 Update `README.md` deployment documentation and Layout with a sync section covering default preview, `--apply`, target overrides, exclusions, preserved VM artifacts/secrets, active-run refusal, project skill invocation, and the entrypoint-bind-mount versus Dockerfile image rebuild caveat; add README consistency assertions to `tests/test_sync_script.py` and verify with `python3 -m unittest tests.test_sync_script` that documented flags/exclusions/caveat match the script and skill.

## 4. Integration verification

- [x] 4.1 Run `bash -n scripts/sync_to_vm.sh` and the full local suite `python3 -m unittest discover -s tests`, verifying all tests pass.
- [x] 4.2 Run a read-only preview `scripts/sync_to_vm.sh` against the Docker VM and verify the active-run guard passes, the itemized plan reflects local changes with exclusions omitted, and no remote files are modified; record the observed output summary in the review notes.

## Workflow follow-up

- Archive the change after review and verification succeed.
