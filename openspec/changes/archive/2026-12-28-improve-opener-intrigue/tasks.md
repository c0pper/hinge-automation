# Tasks

## 1. Sender hooks configuration

- [x] 1.1 Add `hooks` to the sender persona model, exact-key validation, non-empty string-list validation, and persona payload in `hinge_auto/openers.py`; update sender fixtures and tests. Verify `python3 -m unittest tests.test_openers tests.test_config_openers` passes and covers missing, empty, and malformed hooks rejection plus hook inclusion in the payload.
- [x] 1.2 Add the eleven confirmed Italian hooks from `design.md` to `config.json`, update the sender `use_my_details` policy text, and document the required `hooks` key in `README.md`. Verify `python3 -m unittest tests.test_config_openers` passes and the shipped config loads with all hooks preserved.

## 2. Opener policy and cache versioning

- [x] 2.1 Update `hinge_auto/openers.py` prompt instructions for the anchor-plus-two-detail budget, warm cheeky banter ceiling, one-hook limit, form and soft-length limits, no profile-text repetition, template/joke-explanation bans, and minimal punctuation. Verify `python3 -m unittest tests.test_openers tests.test_ranking` passes with prompt assertions covering each rule, existing guardrails, and hooks in the prompt payload.
- [x] 2.2 Add a separate `OPENER_PROMPT_TEMPLATE_VERSION` in `hinge_auto/result_cache.py`, use it in `opener_key`, and update prompt/cache documentation in `README.md`. Verify `python3 -m unittest tests.test_result_cache` passes and tests show opener-version or hook changes alter opener keys while opener-version changes leave ranking keys unchanged.
- [x] 2.3 Refine the opener prompt after server-sample replay: prefer a fitting sender hook with `preferred_sender_hooks`, require selected-prompt content engagement, and default to statements over questions; bump opener template version and verify prompt/cache tests plus regenerated server-snapshot comparison.
- [x] 2.4 Keep the hook-preference tuning but treat hooks as raw notes: forbid verbatim/near-verbatim copying, require fresh natural phrasing integrated into the selected-prompt reaction, bump the opener template version, and verify updated prompt tests.

## 3. Offline replay command

- [x] 3.1 Create `hinge_auto/replay.py` with read-only SQLite snapshot opening and eligible profile selection: newest first by run start and sequence, default seven, status `sent`, non-empty opener, non-empty prompts, resolvable selected prompt; verify tests cover latest-seven filtering, incomplete/skipped/unsent exclusion, fewer-than-requested shortfall, no-eligible error before model calls, and unchanged source snapshot bytes.
- [x] 3.2 Add recorded-context profile reconstruction and challenger generation without cache, device, screenshot, or historical-opener model input; verify tests cover full context, photo-description fallback, hook/example payloads, and invalid-response failure with no fabricated opener.
- [x] 3.3 Add blind review sheet and separate answer-key writers with injectable side randomization, neutral A/B labels, single forced-choice fields with optional notes, local output under the artifacts tree, and no threshold/winner logic; verify tests cover blind labels, mapping in the key, output privacy path, and source database unchanged.
- [x] 3.4 Wire `replay-openers` into `hinge_auto/cli.py` before device preflight with required `--db-path`, optional `--count` defaulting to 7, optional `--output-dir`, and config loading; document the command and local personal-data warning in `README.md`. Verify `python3 -m unittest tests.test_cli tests.test_replay` passes and a fixture run performs no adb/preflight calls or source-database writes.
- [x] 3.5 Add a contiguous-token hook-overlap diagnostic to offline replay answer-key output, with per-pair flags and summary count kept off the blind review sheet; verify overlap and answer-key tests pass.

## 4. Integration verification

- [x] 4.1 Run the full Python test suite documented in `README.md` and verify no regressions in config loading, opener generation, result cache, or CLI behavior.
- [x] 4.2 Verify the README replay and sender-hooks examples match the implemented CLI/config and that `python3 -m unittest tests.test_config_openers tests.test_replay tests.test_cli` passes against the final files.

## Workflow follow-up

- Do not sync or deploy to the VM while the active run is still in progress; wait for the operator to confirm it is safe.
- After the run is safely finished, obtain a local read-only copy of the server artifact SQLite database and run `python3 -m hinge_auto replay-openers --config config.json --db-path <snapshot.db>`; review `review.md` with one forced choice per pair and treat the result as manual qualitative input with no fixed threshold.
- Decide whether to revise the challenger policy or deploy/sync it; archive the OpenSpec change after implementation and review are accepted.
