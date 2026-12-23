# Proposal

## Why

`add-hinge-discover-automation` builds the discover-outreach tool with placeholder selectors for the screens that have not been seen on the phone yet (like/comment composer, send confirmation, out-of-likes/subscription prompt). A live rollout cannot run safely until those selectors are proven against the real Hinge UI.

## What Changes

- Run a supervised live pass capped at one like (`--max 1`, user present) on the connected phone and capture dumps/screenshots of the like/comment composer, send confirmation, and limit prompt when reached.
- Fix the live-run gaps found during capture: make `AdbDriver.tap(node)` match the runner driver protocol, fail closed when `uiautomator dump` does not succeed instead of reading stale XML, and add a Unicode-safe `ui.type_text` path using the installed ADBKeyboard IME (switch, re-focus field, base64 broadcast, restore IME), with unit tests.
- Handle the observed send-confirmation upsell sheet (`Send a Rose instead?` / `Send Like anyway`): recognize it as `send_confirmation` and tap only the `Send Like anyway` control in the runner before waiting for the next profile, with runner tests.
- Replace the placeholder state-selector patterns in `hinge_auto/states.py` with patterns derived from the captured dumps, and replace placeholder fixtures in the test suite with fixtures shaped like the real dumps.
- Run the tool end-to-end until the free-like/subscription prompt or the configured cap, confirming no like is sent after the limit state appears.
- Update `README.md` with the supervised-run evidence and any selector-related notes.

Out of scope: changing behavior specified by `discover-outreach`, changing the opener pool, or touching profile qualification rules.

## Capabilities

### New Capabilities

None. This change finalizes implementation against the already-specified `discover-outreach` behavior and sets `skip_specs: true`.

### Modified Capabilities

None.

## Impact

- Depends on `add-hinge-discover-automation` being implemented and its dry-run verified.
- Touches `hinge_auto/states.py`, `hinge_auto/ui.py`, `hinge_auto/runner.py`, state/UI/runner fixtures and tests, and `README.md` once the base change exists.
- Sends one real like during the supervised pass and may send likes up to the free-like boundary in the end-to-end run; the Hinge Terms of Service / account-restriction risk noted in the base change applies.
- The phone must be unlocked with Hinge open on Discover; the user is present for the `--max 1` pass.
