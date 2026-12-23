# Tasks

## 1. Project scaffold and configuration

- [x] 1.1 Create the `hinge_auto/` package skeleton, `config.json` (Italian signal groups, eight invented openers, `max_likes`, settle delay, timeouts), and `.gitignore` for `__pycache__/` and `artifacts/`; verify `python3 -c "import json; json.load(open('config.json')); import hinge_auto"` succeeds
- [x] 1.2 Add a `tests/` package with a shared fixture helper for synthetic accessibility node lists; verify `python3 -m unittest discover -s tests` runs and reports zero tests discovered without error

## 2. adb UI layer and screen recognition

- [x] 2.1 Implement the uiautomator XML dump parser and node model (text, content-desc, bounds centre) in `hinge_auto/ui.py` and verify tests in `tests/test_ui.py` cover entities, empty nodes, and bounds centres
- [x] 2.2 Implement adb device resolution (`ANDROID_SERIAL` or exactly one online device), foreground-package check, tap-by-label, text input, and screenshot capture; verify preflight resolution logic with mocked subprocess tests and a read-only `texts` smoke call against the connected phone
- [x] 2.3 Implement the screen-state classifier in `hinge_auto/states.py` for Discover profile, limit/subscription prompt, and unknown screens, using the observed Discover labels (`Like photo`, `Skip <Name>`, prompt `Answer:`) and configured limit markers; verify tests cover Discover, limit, and unknown fixtures
- [x] 2.4 Add placeholder selector patterns and state recognition for the like/comment composer, send control, and send-confirmation screen, to be finalized from real dumps in `finalize-hinge-discover-selectors`; verify tests cover the placeholder fixtures and that an unmatched screen classifies as unknown

## 3. Profile qualification and opener pool

- [x] 3.1 Implement text normalization and whole-word Italian-signal matching in `hinge_auto/signals.py`; verify tests cover accent/case normalization, Italian stopword match, Italy reference/flag match, English-only rejection, and substring-only rejection (`per` inside `super`)
- [x] 3.2 Implement extraction of profile text and fields (`name`, `topic`, `detail`) from node lists, excluding chrome labels (tabs, filters, nav, action buttons); verify tests with a Mariana-like Discover fixture produce the expected visible text and fields
- [x] 3.3 Implement opener eligibility, placeholder rendering, and cursor rotation in `hinge_auto/openers.py`; verify tests cover filled placeholders, skipping an unfillable opener, no immediate reuse until the pool cycles, and failure when no opener is eligible

## 4. Run loop and CLI

- [x] 4.1 Implement the run loop in `hinge_auto/runner.py` with stop checks before every action (limit prompt, run cap, unknown screen), skip of non-qualifying profiles, like-with-comment send, advance verification, counters, stop reason, summary, and screenshot on stop; verify fake-driver tests cover limit stop, cap stop, skip, unconfirmed send, and unknown-screen abort with screenshot
- [x] 4.2 Implement `hinge_auto/cli.py` (`python3 -m hinge_auto [--dry-run] [--max N] --config PATH`) with preflight, dry-run reporting, and summary output; verify mocked-driver tests prove `--dry-run` issues zero tap/key/type calls and preflight failures exit non-zero without device input
- [x] 4.3 Write `README.md` documenting setup, config fields, dry-run usage, the Hinge ToS/account risk, and artifact output; verify `python3 -m hinge_auto --help` and the documented commands match the implementation, and that the README states live runs require the selector-finalization follow-up

## 5. Device dry-run verification

- [x] 5.1 Run the full unit suite (`python3 -m unittest discover -s tests`) and verify all tests pass
- [x] 5.2 Run `--dry-run` with Hinge on Discover on the connected phone and verify the report shows qualification, matched signals, and a rendered opener while the phone stays on the same profile and no tap/type input is issued

## Workflow follow-up

- Archive this change after the user accepts the unit suite and phone dry-run result; live rollout continues in `finalize-hinge-discover-selectors`, and the opener pool is replaced in `adopt-proven-opener-sample`.
