# Tasks

## 1. Model opener prompt, validation, and configuration

- [x] 1.1 Replace `config.json` `openers` entries with complete proven opener examples from the README table and update config loading in `hinge_auto/runner.py` to require a non-empty list of non-empty strings without placeholder-template validation; update `tests/test_config_openers.py` for inspiration-list semantics and verify `python3 -m unittest tests.test_config_openers` passes
- [x] 1.2 Replace template rendering and rotation in `hinge_auto/openers.py` with selected-prompt opener prompt building (profile name, prompt kind/topic/answer/options, photo visual description, inspiration examples, strict JSON `{"opener": "..."}` instruction) and strict parser validation (trimmed non-empty string, reject malformed/empty/placeholder syntax); add `tests/test_openers.py` and update obsolete opener-pool tests in `tests/test_signals.py`/`tests/test_ranking.py`, verifying those test modules pass
- [x] 1.3 Add `ProfileRanker.write_opener` in `hinge_auto/ranker.py` to call the existing `CompletionClient` with the configured model/timeout and parse the opener via `hinge_auto.openers`; add tests covering valid generation, prompt contents, and unavailable/invalid response errors, and verify `python3 -m unittest tests.test_ranking` passes

## 2. Runner, dry-run, CLI, and documentation

- [x] 2.1 Wire model opener generation into `Runner` and `runner.dry_run`, remove the static `OpenerPool` path, replace `no_eligible_opener` with `opener_generation_failed`, and fail closed with no like or fallback on writer errors; update `tests/fixtures.py` (`FakeRanker.write_opener`) plus `tests/test_runner.py` and `tests/test_cli.py` for generated openers and failure paths, verifying both modules pass
- [x] 2.2 Update CLI help text and `README.md` to document model-generated openers, config `openers` as inspiration examples (matching `config.json`), strict response/failure behavior, `opener_generation_failed`, and updated module descriptions; verify `python3 -m hinge_auto --help` and every README example matches `config.json`/code

## 3. Integration verification

- [x] 3.1 Run the full suite with `python3 -m unittest discover -s tests` and verify all tests pass
- [x] 3.2 Run `--dry-run` on the connected phone with Hinge on Discover; verify it prints `Opener:` with a fresh generated line (not a verbatim configured inspiration example), issues no tap/type/send input, and the phone stays on the same profile; verify unit tests already cover `opener_generation_failed`

## Workflow follow-up

- Archive this change after review and acceptance of the generated-opener behavior.
