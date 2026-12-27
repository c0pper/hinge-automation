# Design

## Context

See `proposal.md` for motivation and `specs/emulator-runtime/spec.md` for the required behavior.

The Dockerized emulator uses the persistent volume `hinge_emulator_avd` with Android 16 `google_apis_playstore` x86_64, a Pixel 6 AVD profile, `1080×2400 @ 420dpi`, 4 guest cores, and 3072 MB guest RAM. The shared lifecycle lives in `scripts/emulator_lib.sh`; both `scripts/run_hinge_emulator.sh` and `scripts/login_hinge_emulator.sh` source it and call `emulator_prepare_device` before launching Hinge. The AVD volume holds the Hinge login session, ADBKeyboard, and the Play Integrity checker. The emulator image (`hinge-emulator:latest`) contains the Android system image and emulator; the entrypoint is bind-mounted from `docker/emulator/entrypoint.sh` by the runner.

Observed constraints:

- SwiftShader software rendering at `1080×2400` makes screen rendering and `uiautomator dump` expensive.
- The guest has many unused Google/system apps and services running in the background (Quick Search/Assistant, Wellbeing, Photos, Pixel Launcher, Bluetooth, phone/print/media services, etc.).
- Hinge login and Play Integrity depend on GMS, GSF, Play Store, and network/telephony/providers; these cannot be removed or replaced with an AOSP image.
- `uiautomator dump` uses `/sdcard/ui.xml`, so emulated storage must remain available.
- ADBKeyboard is already installed and can be the persistent default IME; Gboard is no longer needed by the automation.
- The VM has limited RAM/CPU and is also running other Docker services; the safe rollout must not strand the logged-in AVD.

## Goals / Non-Goals

**Goals:**

- Make the emulator's hardware and software surface as small as possible while preserving Hinge Discover/login, Play Integrity, ADBKeyboard typing, screenshots/thumbnails, vision ranking, and `uiautomator dump`.
- Make the trim reproducible and idempotent across planned runs, manual runs, and login-helper boots.
- Provide a staged rollout with backup, baseline/after measurements, and clear rollback paths.
- Keep medium-impact resource changes (`EMULATOR_CORES`, `EMULATOR_MEMORY`, VM RAM/other containers) out of this change.

**Non-Goals:**

- Reducing guest CPU cores or RAM in this change; that is a follow-up evaluation after measuring the trimmed AVD.
- Changing Hinge extraction/ranking/opening behavior or the Python automation.
- Modifying the Play Store account, Hinge session, or Play Integrity validation setup.
- Optimizing the dashboard or non-emulator VM services.

## Decisions

### 1. Persist hardware configuration in AVD `config.ini`, reapply runtime trim on every boot

The display and hardware choices are read by the emulator at boot, so persist them in `/avd/hinge_pixel.avd/config.ini` on the AVD volume. Use a small provisioning script (for example `scripts/tune_emulator_avd.sh`) with preview and apply modes to edit the config offline under the same volume/container guard as sync/login helper. Runtime-only settings (IME default, animation scales, scanning toggles, background kill) stay in shared `emulator_prepare_device`/a new trim helper so scheduled runs and the login helper apply them idempotently even if the AVD package data is reseeded or partially restored.

Rejected alternative: passing all hardware settings only as emulator command-line flags. Flags work for memory/cores but the AVD profile/config still controls display, sensors, camera, and storage; splitting them across flags and `config.ini` makes the resulting device hard to audit. `config.ini` also persists for operators who inspect the AVD.

### 2. Aggressive layout-preserving display with validated fallback

Use `hw.lcd.width=540`, `hw.lcd.height=1200`, `hw.lcd.density=210`. This preserves the original ~411×914 dp logical screen size (`1080/420 ≈ 540/210`, `2400/420 ≈ 1200/210`) while reducing pixel count ~4×, cutting SwiftShader workload. Keep the prior `720×1600 @ 280dpi` values as a documented fallback if validation of Hinge layout, screenshot readability, profile thumbnails, or vision ranking fails. If both fail, restore the original `1080×2400 @ 420dpi` from backup.

All scroll/swipe gestures must derive their coordinates from the device display (`AdbDriver.screen_size()` / `wm size`) with the original 1080×2400 positions as the relative reference, so the automation behaves identically at 540p, 720p, and 1080p. `AdbDriver.dump()` retries transient empty `uiautomator dump` output (bounded, fail-closed on explicit errors) because a transient empty dump after Send previously aborted before confirming the Rose upsell sheet.

### 3. Disable non-required hardware, keep the login/GPS/storage floor

Set camera front/back to none, audio input/output off, and all non-required sensor flags off (`accelerometer`, `accelerometer_uncalibrated`, `gyroscope`, `orientation`, `light`, `proximity`, `pressure`, `humidity`, `temperature`, `magnetic_field`, `magnetic_field_uncalibrated`). Disable Bluetooth and NFC through supported AVD config keys where available and guest package/service disable as fallback. Keep:

- `hw.gps=yes` and the `adb emu geo fix` preparation
- touch/display and `hw.screen=multi-touch`
- emulated storage/sdcard for `/sdcard/ui.xml`
- networking/Wi-Fi and `networkstack`
- telephony/SMS/phone services so the login helper and telephony-dependent Play Services paths remain usable

Bluetooth/NFC/telephony-adjacent changes must be tested explicitly against Hinge login and Play Integrity; if a required subsystem disappears or causes ANRs, revert that toggle. `hw.gsmModem` stays enabled initially for the same reason.

### 4. ADBKeyboard stays default; Gboard is disabled permanently

Preparation keeps `emulator_set_default_ime` setting `com.android.adbkeyboard/.AdbIME` as the persistent default IME. Order matters: set/verify ADBKeyboard first, then disable Gboard (`pm disable-user --user 0 com.google.android.inputmethod.latin`). Since ADBKeyboard is the default at run start, `AdbDriver.type_text` sees no IME switch and `restore_ime` has nothing to restore; Gboard cannot start and ANR during a like flow. Verify with the default input method setting and a typing smoke check before closing the tuning session.

### 5. Uninstall user-0 nonessential apps, with `disable-user` fallback

Maintain the package list as versioned data (for example `scripts/emulator_trim_packages.txt`) grouped into:

- **Uninstall-first set**: the curated nonessential user-facing Google/system apps from the spec. For each, run `pm uninstall --user 0 <pkg>`; if it does not succeed (for example a protected system package), fall back to `pm disable-user --user 0 <pkg>`. Treat already-uninstalled/already-disabled packages as success for idempotence.
- **Disable-only set**: Gboard (explicitly disabled, not uninstalled) and Pixel Launcher (disabled only after the minimal launcher is verified).
- **Protected allowlist**: Hinge, ADBKeyboard, GMS/GSF, Play Store, Play Integrity checker during validation, WebView, network/Wi-Fi, permission controller, providers, telephony/SMS, shell/SystemUI/system core packages. Provisioning refuses to touch packages in this list.

Keep the exact resolved package status (uninstalled vs disabled) in a summary log. Re-enable/restore with `pm enable --user 0` or `cmd package install-existing --user 0`; the minimal launcher and package changes live in AVD data/userdata, so the backup archive is the full rollback path.

Rollout finding: `com.google.android.partnersetup`, `com.google.android.tts`, `com.google.android.apps.restore`, and `com.google.android.onetimeinitializer` return after a cold boot when uninstalled, and their disable state was also lost when the emulator was killed immediately after provisioning. They are treated as disable-target fallback packages in the policy, and `emulator_cleanup` now runs a guest `sync` before `adb emu kill` (with a short post-provisioning pause) so package/launcher/IME changes persist across cold boots.

### 6. Minimal HOME launcher built from tiny source in the emulator image

Replace Pixel Launcher with a minimal launcher containing one HOME activity and no feed/search/background services. Build a tiny launcher APK from checked-in source during the emulator image build (add only the build-time JDK/build-tools/platform packages needed to compile it, copy the APK to a fixed path such as `/usr/local/share/hinge-minimal-launcher.apk`, and remove build-only SDK bits from the final layer if practical). Provisioning installs the APK with `adb install -r`, resolves the HOME intent to the minimal component (`cmd package set-home-activity`), tests HOME/back-to-home behavior, and only then disables Pixel Launcher with `disable-user`.

Rejected alternatives: downloading a third-party launcher at runtime (network/supply-chain/reproducibility risk), or leaving no HOME activity while relying on explicit `am start` of Hinge (breaks home behavior and could make recovery/dialogs unsafe). This decision requires rebuilding and transferring `hinge-emulator:latest`; the sync script only syncs repo source, so rollout includes the image rebuild/reload step.

### 7. Idle background trim in shared preparation

Add a best-effort trim step in shared preparation before Hinge launch:

- keep animation scales at 0 (already present)
- set `wifi_scan_always_enabled=0` and `ble_scan_always_enabled=0` (best effort; failures logged, not fatal)
- optionally disable Bluetooth via guest command if the hardware flag alone does not stop the service
- clear cached/background apps before launch with `am kill-all` (best effort; should not kill Hinge since Hinge is not launched yet, and system critical services restart as needed)
- log the active display (`wm size`/`wm density`), default IME, and trim status so each run has evidence of the trimmed environment

Cosmetic trim failures log warnings and do not fail the run; failing to set the default IME keeps the existing warning/fallback behavior.

### 8. Safe rollout and measurement protocol

Run rollout with `hinge-emulator.timer` temporarily stopped so a scheduled run cannot collide, and refuse to touch the volume while `hinge-emulator.service` or the container is active.

1. **Backup**: create a timestamped compressed archive/clone of `hinge_emulator_avd` outside the volume (VM has ~113 GB free), record its path/checksum, and document the exact restore command. Do not delete the backup until validation completes.
2. **Baseline**: capture boot time, host `docker stats`/`uptime`/`free`, guest `cat /proc/meminfo` and top RSS processes, `uiautomator dump` timing, and a read-only dry-run/extraction timing if the current AVD state is usable.
3. **Display/hardware stage**: apply the `config.ini` changes offline; boot with the tuning script; verify display/density, default IME, geo fix, `/sdcard/ui.xml` dump, Hinge launch to Discover/login session, screenshots, and profile-photo/vision paths. Try `540×1200 @ 210` first; fall back to `720×1600 @ 280` if validation fails.
4. **Software stage**: disable Gboard, uninstall/disable the curated nonessential set, and apply idle trim. Verify protected packages are enabled, Gboard disabled, ADBKeyboard default, Play Integrity checker passes, Hinge remains logged in, and a read-only `--dry-run`/`--inspect-profile` succeeds.
5. **Launcher stage**: rebuild/load the image with the minimal launcher APK, install it, set HOME, verify HOME resolution/return, then disable Pixel Launcher and re-check Hinge launch.
6. **Final validation**: cold-boot the tuned AVD twice to prove persistence/idempotence; run preflight, dry-run/inspect, and one controlled live like (`HINGE_MAX_LIKES=1` or equivalent) to validate typing/Send/confirmation with Gboard disabled and trimmed hardware. Play Integrity checker failures were confirmed pre-existing on the original AVD, so validation records the baseline/after comparison rather than blocking on an existing failure; any new core-package/session regression is still a rollback trigger.
7. **Record before/after**: boot time, host/guest memory and CPU, top processes, dump latency, extraction/run duration, and save the report in the change notes/README. Re-enable the timer only after validation passes.

Rollback: restore the AVD archive into `hinge_emulator_avd` (or reinstall the image if the image changed), re-enable the timer. For partial-stage failures, revert only that stage: restore config display/hardware keys, re-enable packages with `pm enable`/`cmd package install-existing`, restore ADBKeyboard/Gboard defaults as applicable, and re-enable Pixel Launcher as home before disabling the minimal launcher.

## Risks / Trade-offs

- **[Play Integrity or Hinge login breaks]** → preserve the core GMS/GSF/Play Store/WebView/network/telephony allowlist, keep the integrity checker enabled for validation, and roll back from the AVD backup if a check fails. Do not touch the Play Store account or Hinge data.
- **[540×1200 screenshots too small for vision ranking or profile thumbnails]** → validate photo-prompt screenshots and ranking output; fall back to `720×1600 @ 280`; restore `1080×2400 @ 420` if both fail.
- **[Hinge UI layout or accessibility bounds change]** → same-dp display keeps relative layout; verify Discover, composer, Send, and a live like. If selectors fail, fall back display stage.
- **[Uninstalling a protected package or provider breaks system]** → use explicit protected allowlist and uninstall-first/disable-fallback per package; record statuses; restore via `cmd package install-existing` or backup.
- **[Minimal launcher fails to resolve HOME or breaks recovery]** → verify HOME intent and HOME key before disabling Pixel Launcher; if it fails, abort launcher stage and keep Pixel Launcher.
- **[AVD volume corruption or lost login]** → require backup/checksum before changes and test restore procedure; never run while service/container active.
- **[Image rebuild/transfer overhead for launcher APK]** → changes to Dockerfile require `docker save | zstd` transfer; document and perform as part of rollout, while entrypoint/scripts stay bind-mounted/synced normally.
- **[Disabling packages causes unexpected background crashes/ANRs]** → apply in the staged order, check logcat for package/console errors after boot, and roll back packages reported as crash sources.

## Open Questions

None. The medium-impact evaluation (`EMULATOR_CORES`, `EMULATOR_MEMORY`, VM RAM and other Docker service cleanup) is intentionally deferred to a follow-up change after the trimmed AVD measurements are collected.
