# Tasks

## 1. Campania gazetteer and deterministic qualification

- [x] 1.1 Add bundled `hinge_auto/data/campania_places.json` covering all Campania comuni across the five provinces, frazioni, Naples quartieri/neighbourhoods, province/region names and aliases, institutions, landmarks, and tie-only cues; add data tests verifying province coverage, representative small villages (Somma Vesuviana, Sant'Anastasia, Pollena Trocchia), neighbourhoods (Vomero, Posillipo, Chiaia, Fuorigrotta), and alias lookups, and verify `python3 -m unittest tests.test_location_data` passes
- [x] 1.2 Implement normalization, gazetteer phrase/locality matching, cue classification (strong positive, strong negative, indirect, tie-only, unknown), and deterministic verdict rules in the location qualifier module; add `tests/test_location.py` covering small-village/neighbourhood `Lives in`, explicit residence phrasing, recognised outside location, no cues, tie-only-only cues, part-of-word rejection, and conflicting cues, and verify `python3 -m unittest tests.test_location` passes

## 2. Model adjudication and validation

- [x] 2.1 Implement the text-only qualification prompt builder and strict JSON verdict parser for exactly `verdict`, `evidence`, and `reason` with enum/list/non-empty validation; add tests for prompt data framing as untrusted profile data and parser rejection of malformed JSON, extra/missing keys, invalid verdicts, and empty evidence/reason, verifying `python3 -m unittest tests.test_location_model` passes
- [x] 2.2 Implement model qualification through an injectable completion client wired to the existing OpenCode client/model/timeout settings; add tests with a fake client verifying no call for deterministically clear profiles, call for ambiguous/indirect/conflicting cues, `in_campania` qualification, `not_campania`/`unclear` normal skip, and unavailable/timeout/invalid errors, verifying `python3 -m unittest tests.test_location_model` passes

## 3. Config, runtime integration, reporting, and documentation

- [x] 3.1 Replace `config.json`'s `signals` block with the validated `qualification` block (model, timeout, optional extra places/institutions/tie-only cues), update `runner.config_from_dict`/`load_config` validation and tests, and remove legacy signal-based qualification usage; verify `python3 -m unittest tests.test_config_openers tests.test_runner` passes with missing/invalid qualification settings failing startup
- [x] 3.2 Wire location qualification into `Runner.run`, `runner.dry_run`, and `runner.inspect_profile`; add fail-closed `qualification_failed` stop reason/exit handling and inspect reporting; decouple `ranker.rank_if_qualified` from `matched_signals`; replace matched-signal reporting with location verdict, source, cues/evidence, and reason; add/update tests across `tests/test_runner.py`, `tests/test_cli.py`, `tests/test_ranking.py`, `tests/test_profile.py`, and signaling tests for deterministic qualification, ambiguous model calls, model failures, no device input in dry-run/inspect, and skip behavior, verifying those modules pass
- [x] 3.3 Update CLI help and `README.md` for Campania residence qualification, gazetteer coverage, tie-only rules, qualification configuration, model-adjudication privacy/behavior, `qualification_failed`, and inspect model usage; verify `python3 -m hinge_auto --help` and README examples match `config.json` and code

## 4. Integration verification

- [x] 4.1 Run the full suite with `python3 -m unittest discover -s tests` and verify all tests pass
- [x] 4.2 Run `--inspect-profile` and `--dry-run` on the connected phone with Hinge on Discover; verify reports show location qualification verdict/cues/source, issue no tap/type/send input, and ambiguous profiles follow the model path (or fail closed with `qualification_failed`)

## Workflow follow-up

- Archive this change after review and acceptance of the Campania residence qualification behavior.
