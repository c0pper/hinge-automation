# Tasks

## 1. Capture real screens (supervised)

- [x] 1.1 Confirm the base change is implemented, its unit suite passes, and `--dry-run` on the connected phone reports a qualified Discover profile with a selected opener while leaving the phone unchanged; record the output
- [x] 1.2 With the user present, run the tool with `--max 1` and save screenshots and node dumps of the like/comment composer, send/confirmation step, post-send Discover screen, and limit prompt if it appears under `artifacts/capture/`; verify exactly one like was sent and the expected captures exist
- [x] 1.3 Fix the non-ASCII input gap found during capture: make `ui.type_text` use the installed ADBKeyboard base64 broadcast for non-ASCII text with temporary IME switch/restore, add unit tests for both paths, and verify `python3 -m unittest discover -s tests` passes
- [x] 1.4 Fix the driver protocol gap found during capture: make `AdbDriver.tap(node)` match the runner interface, include the IME re-focus tap in the Unicode path tests, and verify `python3 -m unittest discover -s tests` passes
- [x] 1.5 Fix the stale-dump gap found during capture: verify `uiautomator dump` output before reading `/sdcard/ui.xml`, add unit tests for failed and successful dumps, and verify `python3 -m unittest discover -s tests` passes
- [x] 1.6 Add minimal send-confirmation handling for the observed `Send a Rose instead?` / `Send Like anyway` sheet in `hinge_auto/states.py` and `hinge_auto/runner.py` (confirm control matches only `Send Like anyway`), add runner tests, and verify `python3 -m unittest discover -s tests` passes

## 2. Finalize selectors and fixtures

- [x] 2.1 Update the like/comment composer, send, confirmation, and limit-state pattern tables in `hinge_auto/states.py` from the captured labels; verify tests classify each captured screen correctly and an unmatched screen still stops as unknown
- [x] 2.2 Replace the placeholder fixtures in the state tests with sanitized fixtures shaped like the captured dumps; verify tests pass and no real profile names or prompt text remain in committed test files
- [x] 2.3 Confirm the runner consumes the finalized states without logic changes and run `python3 -m unittest discover -s tests`; verify the suite passes or a documented gap is reported as a follow-up proposal instead of a silent behavior change

## 3. End-to-end limit run and documentation

- [x] 3.1 Run the tool end-to-end until the out-of-likes/subscription prompt appears (cap set above the expected remaining likes) and verify the summary reports the limit stop reason, seen/qualified/skipped/sent counts, screenshot path, and that no tap or type input occurs after the limit state is recognized
- [x] 3.2 Update `README.md` with the supervised capture outcome, observed UI states, and final selector notes; verify the documented commands match `python3 -m hinge_auto --help`
- [x] 3.3 Run the full unit suite and verify all tests pass after the documentation update

## Workflow follow-up

- Archive this change after the user accepts the end-to-end limit run result.
