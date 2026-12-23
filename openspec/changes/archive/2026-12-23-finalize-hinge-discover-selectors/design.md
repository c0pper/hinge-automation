# Design

## Context

See `proposal.md` - Why. This change depends on `add-hinge-discover-automation` being implemented and its phone dry-run verified.

The base change leaves `hinge_auto/states.py` with placeholder selectors for the like/comment composer, send control, send confirmation, and out-of-likes/subscription prompt because those screens have not been observed on the connected phone. The Discover screen labels are already known from a live read-only dump.

## Goals / Non-Goals

**Goals:**
- Replace placeholder selectors with patterns confirmed against real Hinge screens.
- Prove the like → comment → send → advance loop and the limit stop on device.
- Keep captured personal profile data out of committed fixtures.

**Non-Goals:**
- No change to `discover-outreach` requirements or unrelated runner behavior. Runner behavior changes are limited to issues found on device and explicitly approved during capture (send-confirmation upsell handling).
- No change to the opener pool (`adopt-proven-opener-sample` owns that).
- No unattended first live run.

## Decisions

### Supervised single-like capture
- Run `--max 1` with the user present, after confirming the current profile is qualified by `--dry-run`.
- Before and after each action, save a screenshot and a node dump under `artifacts/capture/` (already gitignored). This yields the exact labels and screen transitions for the composer, send/confirmation step, next-profile state, and the limit prompt if it appears.
- Do not retry speculatively on an unknown screen; a stop with screenshot is itself capture data.

### Unicode-safe comment input and driver protocol (scope added during capture)
- Observed during the supervised capture: `adb shell input text` throws a `NullPointerException` for non-ASCII characters such as `ù` in the rendered opener on Android 13.
- Also observed: `AdbDriver.tap` took coordinates while the runner calls `driver.tap(node)`; align `AdbDriver.tap(node)` with the driver protocol used by the runner and tests.
- Also observed: `uiautomator dump` can print `ERROR: ...` with exit code 0 (for example when another accessibility service interferes), leaving the previous `/sdcard/ui.xml` in place; check the dump command output and raise `AdbError` instead of parsing stale XML.
- Keep the existing ASCII `input text` path unchanged; for non-ASCII text, switch temporarily to the installed `com.android.adbkeyboard/.AdbIME` (enabling it if needed), wait for the switch, dump the hierarchy again and tap the last tapped field by its current label/bounds (the field moves while the keyboard hides), send UTF-8 via base64 with the `ADB_INPUT_B64` broadcast, and restore the previous IME in a `finally` block.
- Fail closed with an `AdbError` if the current IME cannot be determined or no input node has been tapped; cover both paths and the re-focus sequence with mocked-driver unit tests.

### Send-confirmation upsell handling (scope added during capture)
- Observed on device: tapping `Send like with message` opens an upsell sheet with `Send a Rose instead?`, `Send a Rose`, `Close sheet`, and `Send Like anyway`. The like is only committed after tapping `Send Like anyway`; the base runner assumed Send advanced directly to the next profile and timed out as `unconfirmed_send`.
- Classify the sheet as `send_confirmation` from the captured labels and add a dedicated confirm-control pattern matching only `Send Like anyway` (never `Send a Rose` or `Close sheet`).
- After tapping Send, wait for either a new Discover profile or `send_confirmation`; on confirmation, tap `Send Like anyway`, settle, and wait for a new profile before counting the like. A missing confirm control or repeated confirmation sheet stops with `like_flow_failed`; a timeout stops with `unconfirmed_send`.
- Keep the rest of the runner state machine unchanged and add runner tests for the confirmation hop.

### Selector finalization
- Update pattern tables in `hinge_auto/states.py` only; the runner continues to consume classified states.
- Add test fixtures whose XML shape matches the captured dumps but with synthetic names and prompt text, so tests cover real label formats without committing real profile content.
- Keep multiple candidate labels per state where the UI could vary, still failing closed when none match.

### End-to-end limit proof
- Run without a cap below the daily limit (or with the cap above the expected remaining likes) until the out-of-likes/subscription prompt appears.
- Confirm the summary reports the limit stop reason and screenshot path, and that no tap/type occurs after the limit state is recognized.
- If the limit is unexpectedly not reachable in one sitting, record the observed state and stop; do not work around the limit.

### Documentation
- Add the supervised-run result and selector notes to `README.md`.

## Risks / Trade-offs

- **[Real like sent during capture]** → `--max 1` supervised run only; user present; `--dry-run` before capture.
- **[Captured dumps contain personal profile text]** → `artifacts/` stays gitignored; committed fixtures use synthetic content with identical labels.
- **[UI labels vary by experiment or app version]** → keep pattern lists multi-candidate and fail closed; note observed labels in `states.py`.
- **[Limit prompt may appear earlier than expected]** → it is a valid stop; record it and update the fixture; do not send more likes.

## Migration Plan

1. Base change applied, unit suite green, phone dry-run accepted.
2. Capture and finalize selectors; run unit suite.
3. Run end-to-end limit proof and update README.

Rollback: revert `hinge_auto/states.py` selector tables and fixtures to the placeholder versions; no data migration exists.
