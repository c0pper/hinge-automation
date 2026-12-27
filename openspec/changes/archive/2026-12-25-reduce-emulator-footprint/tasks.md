# Tasks

## 1. Safe rollout baseline and AVD backup

- [x] 1.1 Add a guarded AVD backup/restore procedure (helper script or documented commands) that uses `HINGE_AVD_VOLUME`/`HINGE_EMULATOR_IMAGE`, refuses while `hinge-emulator.service` or the `hinge-emulator` container is active, writes a timestamped archive outside the volume with size/checksum, and documents the exact restore command; verify with mocked/script tests and a backup listing.
- [x] 1.2 Pause `hinge-emulator.timer` on the VM during rollout, create the initial AVD backup, and record the backup path/checksum and restore command; verify the archive exists and can be listed with `tar -tzf` without touching the live volume.
- [x] 1.3 Capture baseline measurements on the current AVD: boot time, host `docker stats`/`uptime`/`free`, guest `/proc/meminfo` and top RSS processes, `uiautomator dump` latency, and a read-only dry-run/extraction timing if usable; record the baseline report for later comparison.

## 2. Display and hardware configuration trim

- [x] 2.1 Add a data-driven offline AVD config tuning capability (e.g. `scripts/tune_emulator_avd.sh` + tests) that previews by default, applies only with `--apply`, edits `config.ini` idempotently, and sets the aggressive `540×1200 @ 210dpi` display plus the disabled camera/audio/sensor flags while preserving GPS, touch, emulated storage, networking, telephony, and `hw.gsmModem`; verify unit tests inspect expected key/value edits and repeated apply is a no-op.
- [x] 2.2 Add a documented fallback path to `720×1600 @ 280dpi` and to the original `1080×2400 @ 420dpi` from the backup, with the tuning script/config tests covering profile selection and validation failure handling.
- [x] 2.3 Verify Bluetooth/NFC disabling through supported AVD keys or guest disable fallback without breaking boot; add the chosen behavior to the tuning script/config and tests.
- [x] 2.4 Extend shared `emulator_prepare_device` logging to report active display (`wm size`/`wm density`) and trim status in addition to default IME; update emulator-script tests and verify boot logs include the trimmed display/IME values.
- [x] 2.5 Apply the display/hardware stage to the VM AVD, cold-boot, and verify `wm size`/`wm density`, IME, geo fix, `/sdcard/ui.xml` dump, Hinge Discover/login, readable screenshots, and profile-photo/vision paths; if validation fails, switch to the 720p fallback or restore the backup and report.

## 3. Gboard, nonessential apps, and idle background trim

- [x] 3.1 Add the curated package policy data file and tests covering the uninstall-first list, the Gboard/Pixel Launcher disable-only entries, and the protected core allowlist; verify the allowlist and trim lists are disjoint and every candidate from the proposal is classified.
- [x] 3.2 Implement package provisioning in the tuning script: set/verify ADBKeyboard default first, disable Gboard, uninstall each nonessential package for user 0, fall back to `pm disable-user --user 0` on failure, treat already removed/disabled as success, refuse protected packages, and emit a status summary; verify with fake-adb unit tests for success, fallback, already-done, and protected-package rejection.
- [x] 3.3 Implement best-effort idle trim in shared `emulator_prepare_device` (Wi-Fi/BLE background scanning off, background app clear before Hinge launch, optional Bluetooth service disable) with warnings only for nonfatal failures; update emulator-script tests and verify both run and login helper paths execute it.
- [x] 3.4 Apply the software stage on the VM, cold-boot, and verify ADBKeyboard is default, Gboard is disabled, each nonessential package is uninstalled or disabled, protected packages remain enabled, Play Integrity checker passes, Hinge remains logged in and reaches Discover, and a read-only dry-run/inspect succeeds.
- [x] 3.5 Document the package policy, uninstall/disable behavior, reversible restore commands (`pm enable`, `cmd package install-existing --user 0`), and runtime trim behavior in `README.md`; verify the README commands match the script behavior and tests.

## 4. Minimal HOME launcher replacement

- [x] 4.1 Add minimal launcher source (one HOME activity, no feed/search/background services) and build/bundle its APK in the emulator image Dockerfile at a fixed path; verify the built image contains the APK and its manifest declares the HOME intent/category with the expected component.
- [x] 4.2 Add launcher installation and rollout logic to the tuning script: `adb install -r` the APK, set/verify HOME resolves to the minimal component, test HOME behavior, and only then disable Pixel Launcher; abort/rollback if resolution/install/home checks fail. Verify with fake-adb tests for ordering and failure paths.
- [x] 4.3 Rebuild and transfer `hinge-emulator:latest` to the VM (following the documented `docker save | zstd | docker load` flow), apply the launcher stage, cold-boot, and verify HOME resolves to the minimal launcher, HOME returns correctly, Pixel Launcher is disabled, and Hinge still launches to Discover; document the image rebuild/transfer requirement in `README.md`.

## 5. Integration validation and measurement

- [x] 5.1 Cold-boot the tuned VM AVD twice and verify persistence/idempotence of display, disabled hardware, ADBKeyboard default, Gboard/package states, launcher state, Play Integrity, and Hinge login/Discover before running any automation.
- [x] 5.2 Run read-only dry-run and profile inspection on the tuned AVD and verify extraction, screenshots, profile thumbnails, qualification, ranking, and opener paths still work without device input.
- [x] 5.3 Run one controlled live like on the tuned AVD (timer still paused; `HINGE_MAX_LIKES=1` or equivalent), verify typing/Send/confirmation reaches a new profile with no `unknown_screen`, `like_target_not_found`, or `unconfirmed_send`, and record the outcome.
- [x] 5.4 Record the after-change measurements (boot time, host/guest memory and CPU, top processes, dump latency, extraction/run timing) and produce a concise before/after report; verify all spec validation scenarios and run the full unit test suite.
- [x] 5.5 Re-enable `hinge-emulator.timer` only after validation passes, run `scripts/sync_to_vm.sh` preview/apply as needed, and verify the VM is idle with the timer armed; keep the backup until the rollout is accepted.

## Workflow follow-up

- Archive this change after review and validation; update the main `emulator-runtime` spec.
- Open a separate follow-up change to evaluate medium-impact options using the recorded measurements: `EMULATOR_CORES` reduction, `EMULATOR_MEMORY` reduction, VM RAM changes, and other Docker-service cleanup.
