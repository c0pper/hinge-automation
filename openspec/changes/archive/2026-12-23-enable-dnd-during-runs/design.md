# Design

## Context

See `proposal.md` for motivation and the `notification-suppression` spec for
required behavior. Today `cli.main` resolves one device, runs
`runner.preflight`, and dispatches to `runner.inspect_profile`, `runner.dry_run`,
or `runner.run`. All three modes scroll the Discover profile with
`AdbDriver.swipe` and dump accessibility nodes; live runs also tap and type.
The driver wraps adb shell commands and already temporarily switches the IME
during Unicode input, restoring it in a `finally` block.

The connected test phone is a OnePlus 9 Pro on Android 13. On it,
`adb shell settings get global zen_mode` reports the current interruption
filter (`0` = off/normal, `1` = priority, `2` = none/total silence, `3` =
alarms only; `null`/empty means the default `0`), and `adb shell cmd notification
set_dnd <on|none|priority|alarms|all|off>` changes it through Android's
notification service (`on`/`none` = total silence, `off`/`all` = normal).
The tool currently has no notification or DND handling.

## Goals / Non-Goals

**Goals:**

- Suppress heads-up notifications and sound/vibration for the full duration of
  any scrolling mode by putting the phone in total-silence Do Not Disturb.
- Always restore the phone's exact prior interruption filter when the tool
  changed it, across normal stops, classified failures, model failures, and
  exceptions.
- Fail clearly before scrolling when DND state cannot be managed, and tell the
  user when a restore fails.
- Keep the feature easy to disable (`enable_dnd: false`) and testable without a
  phone.

**Non-Goals:**

- Per-notification filtering, muting individual apps, or changing Hinge
  notification settings.
- Handling process kill (`SIGKILL`), crash, or power loss where no cleanup code
  can run; README documents manual restore.
- Suppressing notifications during preflight or between runs.
- Managing other phone settings such as screen timeout, auto-rotate, or
  connectivity.

## Decisions

### Use `settings get global zen_mode` plus `cmd notification set_dnd`

Reading the current filter from `settings get global zen_mode` gives the exact
prior mode to restore. Setting uses `cmd notification set_dnd`, which goes
through Android's notification service rather than writing the settings value
directly. The tool maps `0 -> off`, `1 -> priority`, `2 -> none`, `3 -> alarms`.
`null` or empty output from the read is treated as `0` (off). Any other read
value or a failed read/write raises an error instead of guessing a mode;
`cmd notification set_dnd` is documented for adb shell and verified available
on the connected phone. Alternative of posting taps through the quick-settings
shade was rejected because it is fragile across OEM layouts and would itself
interfere with the Hinge screen.

### Total silence as the active DND mode

If the prior filter is not already `2` (none), the tool saves it and sets
`none` (total silence) rather than keeping `priority` or `alarms`. Priority and
alarms filters still allow some notifications or sounds and would not reliably
prevent heads-up banners from disturbing scrolling. If the prior filter is
already `2`, the tool makes no change and issues no restore command; the phone
stays in total silence after the run as the user left it.

### Guard lives at the CLI session boundary

`cli.main` applies a small context manager around the mode dispatch, after
preflight has succeeded and before any scroll or action. This keeps the guard in
one place for live, dry-run, and inspect modes, leaves the runner functions free
of session concerns, and guarantees preflight failures never touch DND.
Entering the guard reads and saves the prior filter and enables total silence;
exiting restores the saved filter if the tool changed it. The restore runs in a
`finally` path so classified failures, model failures, `AdbError`, and other
exceptions all restore before the command reports its result. Restore failure is
caught, reported to stderr, and forces a non-zero exit even if the run itself
would have exited cleanly; setup failure before any scroll/action reports an
error and non-zero exit without issuing Hinge input.

### Driver and guard responsibilities

`AdbDriver` gains `get_zen_mode() -> int` and `set_zen_mode(int) -> None` using
the shell commands above so command construction is tested alongside the other
driver commands in `tests/test_ui.py`. A small `dnd` helper module (or
equivalent context manager) owns save/change/restore logic and is injectable or
usable with any driver exposing those two methods, so tests can use the shared
in-memory fake driver. The fake driver records saved/restored values, exposes
its current zen-mode state, and can simulate read/set/restore failures.

### Configuration and documentation

`Config` gains `enable_dnd: bool = True`. `config_from_dict` treats a missing
key as `true` and rejects any non-boolean value with a `ConfigError` before the
driver is created. When `false`, the CLI bypasses the guard entirely and issues
no DND reads or writes. `config.json` includes `enable_dnd: true` for
discoverability and `README.md` documents the key, the modes covered, the
restore semantics, and the manual restore commands
(`adb -s <serial> shell cmd notification set_dnd off` or the prior mode) for a
hard-killed run.

## Risks / Trade-offs

- [Process kill or power loss leaves the phone in DND] → `finally` covers normal
  exits and Python exceptions; README documents the one-line adb manual restore
  and notes the limitation.
- [OEM `cmd notification` or `zen_mode` quirks] → Read/set failures and unknown
  values fail before scrolling; the command is verified on the connected
  Android 13 phone; users can disable with `enable_dnd: false`.
- [Enabling DND briefly changes system UI/status bar] → Enable after preflight
  and before the first post-setup dump/scroll, so extraction sees a stable
  screen.
- [Restore failure would otherwise be silent] → Always report restore failure to
  stderr and exit non-zero.
- [Read-only modes now change a system setting temporarily] → The change is
  limited to Do Not Disturb, restored before exit, and can be disabled; no Hinge
  input is added and existing read-only Hinge guarantees remain.
- [Existing tests using fake drivers] → Extend the shared `FakeDriver` with
  zen-mode state and update tests that assert device side effects, keeping
  offline tests deterministic.

## Migration Plan

No data or configuration migration. Shipped config adds `enable_dnd: true`,
which is also the default when the key is absent. To roll back, remove the guard
wiring and driver/config additions; users can opt out immediately with
`enable_dnd: false`.

## Open Questions

None.
