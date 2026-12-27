# emulator-runtime Specification

## Purpose

Define the lean, reproducible Android emulator runtime used by the scheduled Hinge runner and the interactive login helper so only the display, hardware, IME, launcher, and background services Hinge needs are active.

## Requirements

### Requirement: Layout-preserving aggressive display profile
The AVD SHALL use `540×1200 @ 210dpi` by default and SHALL fall back to `720×1600 @ 280dpi` if validation shows unreadable screenshots, layout failures, or vision-ranking regressions. Both profiles preserve the original ~411×914 dp layout while reducing rendered pixels.

#### Scenario: Aggressive profile is configured
- **WHEN** the tuned AVD is inspected or booted
- **THEN** the display reports 540×1200 pixels at 210 dpi with the same dp layout as the prior 1080×2400 @ 420dpi profile

#### Scenario: Aggressive profile fails validation
- **WHEN** validation detects a layout, screenshot-readability, or ranking regression attributable to the 540×1200 profile
- **THEN** the AVD is switched to 720×1600 @ 280dpi and revalidated before rollout continues

### Requirement: Only required emulated hardware remains enabled
The AVD SHALL disable camera, audio input/output, accelerometer, gyroscope, orientation, light, proximity, pressure, humidity, temperature, and magnetic-field sensors, Bluetooth, and NFC. GPS, touch/display, networking, telephony/SMS support for login, and emulated storage used by `uiautomator dump` SHALL remain available.

#### Scenario: Unneeded hardware is disabled
- **WHEN** the tuned AVD configuration and guest hardware state are inspected
- **THEN** camera, audio, non-required sensors, Bluetooth, and NFC are disabled or absent

#### Scenario: Required hardware still works
- **WHEN** the tuned emulator boots and a read-only smoke check runs
- **THEN** GPS geo-fix applies, `uiautomator dump` writes and reads `/sdcard/ui.xml`, Wi-Fi/network works, and telephony/SMS services are present for login

### Requirement: ADBKeyboard is the only active input method
ADBKeyboard (`com.android.adbkeyboard/.AdbIME`) SHALL be enabled and set as the persistent default IME on every emulator boot, and Gboard (`com.google.android.inputmethod.latin`) SHALL be disabled so a soft keyboard cannot cover Hinge controls or trigger an IME ANR.

#### Scenario: Boot selects ADBKeyboard
- **WHEN** the emulator boots for a scheduled run or the login helper
- **THEN** the secure default input method is `com.android.adbkeyboard/.AdbIME` and the run log reports the default IME

#### Scenario: Gboard is unavailable
- **WHEN** the tuned AVD package state is inspected
- **THEN** `com.google.android.inputmethod.latin` is disabled and text entry still succeeds through ADBKeyboard

### Requirement: Minimal HOME launcher replaces Pixel Launcher
The AVD SHALL install a minimal HOME launcher with no feed, search integration, or background services, and SHALL disable Pixel Launcher (`com.google.android.apps.nexuslauncher`) only after the minimal launcher is verified to resolve the HOME intent and return to the home screen correctly.

#### Scenario: Minimal launcher handles HOME
- **WHEN** the HOME intent is invoked on the tuned AVD
- **THEN** the minimal launcher opens as the resolved HOME activity and Pixel Launcher is disabled

#### Scenario: Hinge launch remains explicit
- **WHEN** the runner launches `co.hinge.app/.ui.AppActivity` with the minimal launcher active
- **THEN** Hinge reaches Discover and the automation flow is unchanged

### Requirement: Curated nonessential apps are uninstalled or disabled
The provisioning SHALL uninstall every package in the curated nonessential set for user 0, falling back to `disable-user` when uninstall is not possible or fails: Quick Search/Assistant, Wellbeing, Photos, YouTube, YouTube Music, Gmail, Maps, Drive/Docs, Calendar, Contacts, Dialer, Messaging, SafetyHub, Android Auto, TalkBack/Switch Access/Voice Access, Chrome, Camera2, print services, Egg/Traceur, Dreams, Feedback, Partner Setup, TTS, and safe setup/restore helpers.

#### Scenario: Nonessential packages are removed from the active runtime
- **WHEN** the tuned AVD package state is inspected
- **THEN** each package in the curated nonessential set is uninstalled for user 0 or, when uninstall failed or was impossible, disabled with `disable-user`

#### Scenario: Nonessential packages are reversible
- **WHEN** validation fails or an operator needs to restore a disabled or uninstalled package
- **THEN** the documented `pm enable` or `cmd package install-existing --user 0` procedure restores it without recreating the AVD volume

### Requirement: Core Hinge and platform packages remain intact
The runtime SHALL keep enabled and installed: Hinge (`co.hinge.app`), ADBKeyboard, GMS (`com.google.android.gms`), GSF (`com.google.android.gsf`), Play Store (`com.android.vending`), the Play Integrity checker used for validation, WebView, network/Wi-Fi stacks, permission controller, media/download providers, and telephony/SMS core packages. Hinge login state and Play Integrity validation SHALL continue to pass.

#### Scenario: Core packages remain enabled
- **WHEN** the tuned AVD package state is inspected
- **THEN** every required core package remains installed and enabled

#### Scenario: Hinge session and integrity still pass
- **WHEN** the trimmed AVD is cold-booted and Hinge plus the Play Integrity checker are launched
- **THEN** Hinge remains logged in and reaches Discover and the integrity check passes

### Requirement: Idle background activity is trimmed at boot
Shared emulator preparation used by both the scheduled runner and login helper SHALL idempotently reapply runtime trim before Hinge launch: animations off, Wi-Fi and BLE background scanning off, default ADBKeyboard active, and cached background apps cleared. Preparation SHALL log the applied display, IME, and trim status without failing a run solely because a cosmetic trim step is unavailable.

#### Scenario: Preparation runs on every boot
- **WHEN** either the scheduled runner or the login helper starts a fresh emulator
- **THEN** preparation applies the display/IME/trim settings and logs the active default IME and trim result before Hinge launches

#### Scenario: Preparation is idempotent
- **WHEN** preparation runs again against an already trimmed AVD
- **THEN** it succeeds without duplicating or corrupting settings and the run continues normally

### Requirement: Safe staged rollout and rollback
The change SHALL be rolled out on a backed-up or cloned AVD volume in stages, with validation after each stage: cold boot, default IME, display resolution/density, `uiautomator dump`, Hinge Discover/login session, Play Integrity, read-only dry-run/inspection, and a controlled live like. Before-and-after measurements SHALL be recorded. Any failed validation SHALL roll back to the backup or the previous stage before further changes.

#### Scenario: Backup exists before tuning
- **WHEN** AVD tuning begins
- **THEN** a restorable backup or clone of the AVD volume exists and the restore procedure is documented

#### Scenario: Validation gate passes before keeping changes
- **WHEN** each tuning stage completes
- **THEN** the stage is kept only after cold-boot, IME, display, UI dump, Hinge Discover/login, Play Integrity, and mode smoke checks pass, with guest/host resource and timing measurements recorded

#### Scenario: Validation failure rolls back
- **WHEN** a stage breaks Hinge launch, login, Play Integrity, screen extraction, ranking/screenshots, or like targeting
- **THEN** the AVD is restored to the backup or previous stage and the regression is reported before retrying

### Requirement: Medium-impact resource tuning stays out of this change
Guest CPU core count and guest RAM size SHALL remain at their current values (`4` cores and `3072 MB`) during this change. Evaluation of lower core counts, lower guest RAM, VM RAM changes, and other Docker cleanup SHALL occur as a separate follow-up after the trimmed AVD is measured.

#### Scenario: Medium-impact settings are unchanged
- **WHEN** this change is implemented and validated
- **THEN** emulator core count and memory settings remain unchanged and any follow-up tuning is documented separately
