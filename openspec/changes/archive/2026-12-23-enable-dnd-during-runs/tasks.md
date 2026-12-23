# Tasks

## 1. Adb interruption-filter commands

- [x] 1.1 Add `get_zen_mode()` and `set_zen_mode()` to `AdbDriver` in
  `hinge_auto/ui.py` using `settings get global zen_mode` and `cmd notification
  set_dnd <off|priority|none|alarms>`, treating `null`/empty read output as `0`
  and raising `AdbError` for unknown values or failed commands.
- [x] 1.2 Add `tests/test_ui.py` cases for reading each supported value plus
  `null`/empty/invalid output, mapping each mode to the expected `set_dnd`
  argument, and command failure raising `AdbError`; run `python3 -m unittest
  tests.test_ui` and verify all pass.

## 2. DND guard, config, and CLI integration

- [x] 2.1 Add a Do Not Disturb session guard (for example `hinge_auto/dnd.py`)
  that saves the prior zen mode, enables total silence (`2`/`none`) unless
  already enabled, restores only when it changed the mode, and raises clear
  errors on read/set/restore failures.
- [x] 2.2 Extend `FakeDriver` in `tests/fixtures.py` with zen-mode state,
  recorded DND changes, and failure injection, then add `tests/test_dnd.py`
  covering enable, restore, already-enabled no-op, read failure, set failure,
  and restore failure; run `python3 -m unittest tests.test_dnd` and verify all
  pass.
- [x] 2.3 Add `enable_dnd: bool = True` to `Config` and `config_from_dict` in
  `hinge_auto/runner.py`, rejecting non-booleans with `ConfigError`, add
  `"enable_dnd": true` to `config.json`, and add config tests verifying
  default true, explicit false, and invalid values; run the relevant tests and
  verify they pass.
- [x] 2.4 Wrap the live, `--dry-run`, and `--inspect-profile` dispatch in
  `hinge_auto/cli.py` with the guard after preflight when `enable_dnd` is true,
  ensuring setup failure exits non-zero before any scroll/action, restore
  failures print to stderr and exit non-zero, and `enable_dnd: false` issues no
  DND commands.
- [x] 2.5 Add CLI tests in `tests/test_cli.py` covering all three modes enabling
  and restoring DND, already-enabled preservation, opt-out, setup failure with
  zero scrolls/taps, restore failure reporting/non-zero exit, and preflight
  failure leaving DND untouched; run `python3 -m unittest tests.test_cli` and
  verify all pass.
- [x] 2.6 Document `enable_dnd`, covered modes, save/restore behavior, failure
  handling, and manual restore commands in `README.md`; verify the README config
  table and usage notes match the implemented behavior.

## 3. Integration verification

- [x] 3.1 Run the full unit test suite `python3 -m unittest discover -s tests`
  and verify all tests pass.
- [x] 3.2 With the connected phone on Hinge Discover and `zen_mode` starting
  `0`, run `python3 -m hinge_auto --inspect-profile --config config.json` and
  verify no Do Not Disturb commands or zen-mode changes are left behind
  (`adb shell settings get global zen_mode` returns `0` afterward); if the phone
  is unavailable, verify via the CLI tests instead and note the limitation.

## Workflow follow-up

- Archive the change after review and verification succeed.
