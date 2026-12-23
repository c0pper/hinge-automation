# Tasks

## 1. Structured examples and sender persona configuration

- [x] 1.1 Define structured opener-example and sender-persona data models and strict config parsing in `hinge_auto/openers.py` / `hinge_auto/runner.py`, rejecting empty lists/entries, unsupported kinds, extra/missing keys, and malformed field types; verify with `python3 -m unittest tests.test_config_openers`.
- [x] 1.2 Migrate `config.json` `openers` from the old 19 strings to the 13 curated structured entries from `README.md` (keeping `Bel maglione bro` as `kind: photo`, no videos, `My proudest moment` without an answer) and add the required `sender` object with the supplied persona, English `use_my_details` default, and default `never_mention` list; verify `runner.load_config("config.json")` succeeds and tests confirm the shipped examples match the curated provenance.
- [x] 1.3 Update `tests/test_config_openers.py` and shared config builders in tests for structured examples and `sender`, adding rejection cases for malformed examples, malformed/missing persona, and unknown keys; verify `python3 -m unittest tests.test_config_openers` passes.
- [x] 1.4 Update `README.md` configuration table, proven-example schema/JSON block, and `sender` persona documentation (including privacy note that persona/config context is sent to the local OpenCode model); verify the README examples match `config.json` and the documented keys match validation.

## 2. Opener writer payload, rules, and validation

- [x] 2.1 Update `openers.build_opener_prompt` to accept structured examples, sender persona, ranking reason, and selected photo description, and emit the richer payload (all non-video prompts with a selected marker, all vitals, selected prompt, ranking reason, sender, examples); verify `tests/test_openers.py` asserts the full prompt context.
- [x] 2.2 Add writer instructions and guardrails for always-Italian output, recipient gender agreement from the profile `Gender` vital with neutral fallback, sender first-person gender agreement, untrusted profile data, no invented facts/shared history, optional sender details used at most once when relevant, no-go topics, sensitive-vital avoidance, emoji policy, no copying examples, no placeholders, and 255-character limit; verify prompt tests assert each rule and the selected-prompt/photo-description payload.
- [x] 2.3 Enforce trimmed opener length <= 255 characters in `openers.parse_opener_response`, rejecting longer results via `InvalidOpenerResponse`; verify tests cover 255 accepted, 256 rejected, and existing JSON/placeholder cases still pass with `python3 -m unittest tests.test_openers`.
- [x] 2.4 Update prompt-building tests in `tests/test_ranking.py` and `tests/test_runner.py` for structured examples and sender persona, and update README opener-generation rules to document the new payload, language/gender behavior, and length cap; verify the updated prompt-building assertions and `python3 -m unittest tests.test_openers` pass.

## 3. Ranker and runner integration

- [x] 3.1 Update `ranker.ProfileRanker.write_opener` and `build_opener_prompt` calls to require/forward sender persona, structured examples, ranking reason, and an optional selected photo path, attaching only the selected photo-prompt screenshot through the client's `images` argument while keeping the validated description in the payload; verify `tests/test_ranking.py` write_opener tests assert forwarded images, reason, sender, and structured examples, with `python3 -m unittest tests.test_ranking`.
- [x] 3.2 Update `runner._run` and `runner.dry_run` to pass `config.sender`, structured `config.openers`, `ranked.result.reason`, and the selected prompt's screenshot path; restructure live cleanup so temporary captures survive through `write_opener` and are removed on all exits (including skipped profiles and errors); update `tests/fixtures.py` and `tests/test_cli.py` configs, add integration coverage that the selected photo screenshot reaches the opener request and is deleted afterward, and verify `python3 -m unittest tests.test_runner tests.test_cli`.
- [x] 3.3 Update README behavior sections for selected-photo screenshot handoff/cleanup, audit-log non-recording of paths, and sender/profile privacy; verify documented behavior matches tests and code paths.

## 4. Integration verification

- [x] 4.1 Run the full unit suite with `python3 -m unittest discover -s tests` and verify all tests pass.
- [x] 4.2 Run `openspec validate improve-generated-openers --strict` and verify the change validates with no errors or warnings.

## Workflow follow-up

- After review and implementation, run a supervised `--dry-run` on the connected phone for a text prompt and a photo prompt to confirm the opener stays within 255 characters, uses Italian/gender correctly, and attaches the selected photo screenshot.
- Archive the change when the project's review requirements are satisfied.
