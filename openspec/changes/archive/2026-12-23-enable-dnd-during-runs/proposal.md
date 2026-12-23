# Proposal

## Why

Heads-up notifications, notification sounds, and vibration can interrupt the
automation while it scrolls and reads Hinge profiles: they overlay or shift
accessibility nodes, perturb scroll gestures, and can cause an unexpected
screen classification or failed extraction. The connected Android phone
exposes Do Not Disturb control through adb, so the tool can temporarily put
the phone into total-silence Do Not Disturb for the duration of a run and
restore the previous interruption filter afterward.

## What Changes

- After preflight succeeds and before the first scroll or Hinge action in any
  device mode (live run, `--dry-run`, and `--inspect-profile`), the tool SHALL
  read the phone's current interruption filter, save it, and enable
  total-silence Do Not Disturb (Android `none` filter).
- When the mode finishes, whether through a normal stop, classified failure,
  model failure, or unexpected exception, the tool SHALL restore the saved
  interruption filter. A phone that was already in total-silence Do Not
  Disturb is left unchanged (still enabled, no redundant restore).
- A new optional `config.json` boolean key `enable_dnd` (default `true`) lets
  the user opt out; when `false`, no Do Not Disturb commands are issued.
- If the current filter cannot be read or Do Not Disturb cannot be enabled
  (unsupported/unknown state or adb failure), the run SHALL stop with a clear
  error and non-zero exit before any scroll or action is issued. A failed
  restore SHALL be reported to stderr and exit non-zero so the user knows the
  phone may be left in Do Not Disturb.
- README documents the behavior, the `enable_dnd` key, the restore semantics,
  and the manual restore command for a killed process.
- No new permissions or dependencies; uses adb shell `settings` and
  `cmd notification set_dnd`.

## Capabilities

### New Capabilities

- `notification-suppression`: temporary Do Not Disturb management around
  device runs, covering scope across modes, saving and restoring the prior
  interruption filter, configuration opt-out, and failure handling.

### Modified Capabilities

## Impact

- `hinge_auto/ui.py`: `AdbDriver` methods to read and set the interruption
  filter through adb shell.
- `hinge_auto/runner.py` and/or `hinge_auto/cli.py`: Do Not Disturb session
  guard around the live, dry-run, and inspect mode executions; config parsing
  for `enable_dnd`.
- `tests/fixtures.py` fake driver plus unit tests for enable/restore,
  already-enabled state, opt-out, read/set failures, restore failures, and
  coverage of all three modes.
- `README.md`: document behavior, config key, and manual restore command.
- No changes to extraction, qualification, ranking, opener generation, like
  sending, selectors, audit log format, or other configuration semantics.
