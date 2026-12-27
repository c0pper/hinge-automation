# Emulator Footprint Rollout Report

## Backup

- Archive: `/home/simo/hinge-emulator-backups/hinge_pixel-20261225-130513.tar.gz`
- Size: `2,986,546,043` bytes (~2.8 GiB)
- SHA256: `ac00ba48512aa9ef4fd5ca59c030927b4c029878c39ff80661f2f52953e1395e`
- Checksum file: `/home/simo/hinge-emulator-backups/hinge_pixel-20261225-130513.tar.gz.sha256`
- Restore command: `./scripts/backup_emulator_avd.sh --restore /home/simo/hinge-emulator-backups/hinge_pixel-20261225-130513.tar.gz`
- Verified with `sha256sum -c` and `tar -tzf` listing.

## Baseline (original 1080×2400@420, before trim)

Timestamp: 2026-12-25 ~13:08–13:12 UTC; timer paused.

- Emulator container start to adb device: 39 s (13:08:52 → 13:09:31)
- Boot wait (`sys.boot_completed`): 69 s (13:09:31 → 13:10:40)
- Total start → Hinge Discover: ~193 s (startup ANR/Discover wait included)
- Default IME: `com.android.adbkeyboard/.AdbIME`
- Display: `1080×2400`, density `420`
- Host load average: `10.92` (1 min), `5.21` (5 min), `3.38` (15 min)
- Host memory: `7903 MB` total, `6994 MB` used, `908 MB` available; swap `4095/4095 MB` used
- Emulator container: CPU ~`312–315%`, memory ~`3.79–3.84 GiB`
- Guest memory: `MemTotal=3047932 kB`, `MemFree=118068 kB`, `MemAvailable=1680784 kB`
- `uiautomator dump` latency: `4606 ms`, `5605 ms`, `6058 ms` (3 runs)
- Top guest processes (approx RSS): system_server 499 MB, co.hinge.app 320 MB, Pixel Launcher 280 MB, SystemUI 232 MB, zygote64 195 MB, Wellbeing 185 MB, QuickSearchBox 185 MB, Photos 180 MB, Settings 167 MB, phone 155 MB, `com.google.android.as` 145 MB, Bluetooth 144 MB, settings.intelligence 141 MB, ADBKeyboard 139 MB, permissioncontroller 138 MB, media provider 136 MB, networkstack 133 MB, cellbroadcastreceiver 126 MB, media 125 MB, acore 124 MB.
- Baseline extraction from the 12:27 live run on the same untrimmed AVD: `204.51 s`, 25 scrolls, `extraction=incomplete` (profile Nasim).
- Read-only dry-run baseline attempt failed preflight after 6 s with `screen classified as unknown_screen` during early post-Discover settling; extraction timing above is used as the usable baseline.

## Play Integrity note

The Play Integrity API Checker reports `Fail` for basic/device/strong integrity on
the trimmed AVD; the operator confirmed this failure is pre-existing on the
original AVD. This is recorded as a non-regression check; core GMS/GSF/Play Store
packages remain installed and Hinge remains logged in and reaches Discover.

## After trim (aggressive display + hardware + software/package trim + minimal launcher)

Measured 2026-12-25 ~14:34–14:56 UTC across two cold boots with timer paused.

- Display: `540×1200 @ 210dpi` (physical) — same ~411×914 dp layout; 3.25M px → ~0.65M px
- Default IME: `com.android.adbkeyboard/.AdbIME`; Gboard disabled; Pixel Launcher and
  minimal launcher state verified persistent across both cold boots
- HOME resolution/foreground: `com.hingeauto.minimallauncher/.LauncherActivity`
- Hardware sensors: `dumpsys sensorservice` reports none of accelerometer/gyroscope/
  proximity/light/pressure/humidity/temperature/magnetic/orientation; camera/audio
  disabled in config; sensors/audio/camera services absent from active sensor list
- Packages: 27 uninstalled apps, 13 disabled packages (Gboard, Bluetooth/NFC,
  Pixel Launcher, and 4 system helpers that revert if uninstalled), protected core
  installed/enabled; `PACKAGE_PROBLEMS= []`
- Boot + prepare elapsed: `157 s` / `155 s` (includes fixed 30 s settle and double
  prepare check; emulator device appeared after ~39–47 s, boot_completed ~59–64 s)
- Hinge Discover from launch: `29 s` (previous baseline live run reached Discover
  after ~193 s from emulator start; Hinge launch-to-Discover in validation ~16–35 s)
- `uiautomator dump` latency: `3797 ms` (baseline: `4606–6058 ms`)
- Host: load `8.97` (baseline `10.92`), memory used `~7024 MB` / available `879 MB`
  (baseline `6994/908 MB`), swap still full `4095/4095 MB`
- Emulator container: CPU `42.04%` and memory `3.647 GiB` at idle after Discover
  (baseline startup/idle sample `312–315%`, `3.79–3.84 GiB`; CPU varies with activity)
- Guest: `MemAvailable=1802596 kB` (baseline `1680784 kB`); top processes no longer
  include Quick Search/Assistant, Wellbeing, Photos, Chrome, Camera2, TTS, Dialer,
  etc.; top RSS: GMS ~401 MB, system_server ~374 MB, Hinge ~294 MB, SystemUI ~277 MB,
  Play Store ~241 MB, minimal launcher ~130 MB (Pixel Launcher baseline ~280 MB)
- Read-only validation:
  - Pre-fix `--inspect-profile` rc `0` and `--dry-run` rc `0` (profile `Valentina`).
  - Post-fix `--inspect-profile` extracted 19 scrolls / 13 vitals / 9 prompts
    (scroll-coordinate scaling bug fixed; see Notes).
  - Final `--dry-run` on profile `Chiara`: rc `0`, `126.79 s`, 22 scrolls,
    qualified `in_campania`, selected prompt, generated opener, no device input.
- Controlled live like (`HINGE_MAX_LIKES=1`): rc `0`, `max_likes_reached`,
  profiles seen `2`, qualified `1`, skipped `1`, likes sent `1`, `keys=0`;
  profile `Mara` (Aversa) sent and new profile confirmed; run log
  `artifacts/run-20261225-152532-097681.jsonl`; profile thumbnails saved at
  `artifacts/profile-photos/run-20261225-152532-097681/{1,2}.png`.
  Previous live-run baseline at 12:27 took 204.5 s extraction + like-target
  failure; trimmed run processed 2 profiles and sent 1 like in ~173 s.
- Profile `Alessia` (`Royal Naples`) was skipped with model verdict `unclear`;
  profile `Mara` (`Aversa`) qualified deterministically.
- Play Integrity: trimmed AVD reports `Fail` for basic/device/strong; a temporary
  clone of the original backup reported `NETWORK_ERROR (-3)` and the operator
  confirmed the Pre-existing failure; not treated as a trim regression.

Medium-impact options (cores/RAM/VM memory cleanup) intentionally not changed;
`hw.cpu.ncore=4` and `hw.ramSize = 3072M` remain unchanged.

## Notes / regressions fixed during rollout

- The aggressive `540×1200` display exposed hard-coded scroll coordinates in
  `runner.py` (`x=540`, `y=1700→700` from `1080×2400`), which caused profiles to
  stop after ~3 scrolls and skip without vitals/location. Gestures now scale
  from `AdbDriver.screen_size()` (`wm size`), preserving the original relative
  coordinates (540p: `x=270`, `850→350`; 720p/1080p scaled similarly). Covered
  by `tests/test_extraction.py` and `tests/test_runner.py`.
- A transient empty `uiautomator dump` response after Send aborted a run while
  the pre-send Rose confirmation sheet was visible. `AdbDriver.dump()` now
  retries empty/no-output dumps up to 3 times (non-empty errors still fail
  closed), covered by `tests/test_ui.py`; the controlled live like then
  confirmed `Send Like anyway` successfully.
- The scheduled 19:00 UTC run failed `like_target_not_found` on `Fabrizia`
  because quick scroll-to-top compared only visible label lists; a partial
  swipe that shifted content without changing visible labels looked stable and
  stopped mid-profile, so `_locate_like_target` then scanned downward away from
  the target card. The top-reset stability signature now includes label
  vertical positions (`_top_signature`), covered by `tests/test_extraction.py`;
  read-only VM validation found the target `Like prompt` from a scrolled-bottom
  start (`(469, 298)`, state `discover_profile`).
- `emulator_cleanup` now runs a guest `sync`, waits for graceful emulator
  container exit (default 25 s) before `docker rm -f`, and provisioning stages
  pause/sync so package/launcher/IME changes persist across cold boots; some
  burner system packages (`partnersetup`, `tts`, `apps.restore`,
  `onetimeinitializer`) are disable-target fallback because uninstall reverts
  after reboot.
