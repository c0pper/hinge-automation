# Proposal

## Why

The scheduled Hinge run is dominated by emulator overhead rather than Hinge work. During a live run the VM reached load average 9–12 on 4 vCPUs, exhausted its 4 GB swap, and the emulator used ~3.8 GB RSS and ~135–210% CPU while software-rendering a full Pixel 6 `1080×2400 @ 420dpi` Google Play Store image. A single profile extraction took ~204 seconds and the overall run risked hitting the 30-minute service timeout.

The current AVD still boots and keeps many unused Google/system apps, Gboard, sensors, camera, audio, Bluetooth, NFC, and the full Pixel Launcher. Trimming the AVD to the hardware and software Hinge actually needs should cut software-rendering CPU and guest/host memory pressure while preserving Hinge login, Play Integrity, ADBKeyboard input, and the existing automation flow.

## What Changes

- Switch the AVD to an aggressive but layout-preserving display profile: `540×1200 @ 210dpi` (same ~411×914 dp as `1080×2400 @ 420dpi`, ~4× fewer pixels), with `720×1600 @ 280dpi` as the documented fallback if validation shows unreadable screenshots or vision-ranking regressions.
- Disable unneeded emulated hardware: rear/front camera, audio input/output, accelerometer, gyroscope, orientation/light/proximity/pressure/humidity/temperature/magnetic-field sensors, Bluetooth, and NFC. Keep GPS, touch/display, networking, telephony/SMS support for login, and emulated storage needed by `uiautomator dump`.
- Disable Gboard (`com.google.android.inputmethod.latin`) now that ADBKeyboard is the persistent default IME.
- Uninstall for user 0 the identified set of unused user-facing Google/system apps (Quick Search/Assistant, Wellbeing, Photos, YouTube/Music, Gmail, Maps, Drive/Docs, Calendar, Contacts, Dialer, Messaging, SafetyHub, Android Auto, TalkBack/Switch Access/Voice Access, Chrome, Camera2, print services, Egg/Traceur, Dreams, Feedback, Partner Setup, TTS, restore/setup helpers where safe), falling back to `disable-user` when uninstall is not possible or fails. Keep Hinge, ADBKeyboard, GMS/GSF, Play Store, Play Integrity checker during validation, WebView, network/Wi-Fi, permission controller, providers, and telephony/core system packages.
- Trim idle background activity at boot: keep animations off, disable Wi-Fi/BLE background scanning, and clear cached background apps before launching Hinge.
- Replace Pixel Launcher with a minimal HOME launcher and disable Pixel Launcher after the replacement is verified.
- Add idempotent emulator tuning/preparation and verification logging so every scheduled-run and login-helper boot reapplies the runtime trim and reports the active IME, display, and disabled-package state.
- Add a safe rollout workflow: clone/back up the AVD volume, apply changes in stages, cold-boot and validate Hinge Discover, Play Integrity, ADBKeyboard, `uiautomator dump`, screenshots/vision ranking, dry-run/inspect, and a live like before keeping the changes.
- Leave medium-impact options (`EMULATOR_CORES` reduction, `EMULATOR_MEMORY` reduction, VM RAM/other Docker cleanup, snapshots/quickboot) as a follow-up evaluation after this change is measured.

## Capabilities

### New Capabilities

- `emulator-runtime`: defines the trimmed AVD hardware/software configuration, persistent IME/launcher setup, idle background trimming, and rollout/validation requirements for the Dockerized Android emulator used by scheduled runs and the login helper.

### Modified Capabilities

None.

## Impact

- `scripts/emulator_lib.sh` (shared emulator preparation/runtime trim), `docker/emulator/` (entrypoint/image or provisioning for the minimal launcher), `scripts/seed_emulator_avd.sh` or a new AVD tuning/rollout script, AVD volume `hinge_emulator_avd` configuration/packages, and `README.md`.
- Adds a minimal HOME launcher artifact/build step and package disable/enable or uninstall/restore procedures.
- No changes to Hinge extraction, ranking, opener generation, like flow, dashboard, ntfy, or config schemas.
- Validation must explicitly protect Hinge login/session state and Play Integrity; a reversible backup/restore path for the AVD volume is required.
