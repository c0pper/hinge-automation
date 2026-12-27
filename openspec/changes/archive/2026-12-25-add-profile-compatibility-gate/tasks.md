# Tasks

## 1. Compatibility module and configuration

- [x] 1.1 Add `hinge_auto/compatibility.py` with pure hard-rule evaluation for `Drugs`/`Marijuana` (`Yes` skips, `No`/`Sometimes`/missing/other pass) and unit tests in `tests/test_compatibility.py` covering both vitals, allowed values, missing vitals, and case/whitespace normalization; verify with `python3 -m unittest tests.test_compatibility`.
- [x] 1.2 Implement compatibility prompt building (profile name, all vitals, non-video prompts, sender persona payload, soft criteria, untrusted-data framing, no images/paths) and strict verdict parsing (`verdict`/`evidence`/`reason` exact JSON schema) with unit tests in `tests/test_compatibility.py`; verify with the module test suite.
- [x] 1.3 Implement `ProfileCompatibilityEvaluator` with injectable completion client and model/timeout settings, mapping validated verdicts to continue/skip/fail-closed errors and unit tests using fake clients for `compatible`, `incompatible`, `unclear`, malformed response, timeout, and unavailable errors; verify with `tests.test_compatibility`.
- [x] 1.4 Add required `compatibility` config parsing and validation (`model`, `timeout_sec`, optional-empty `soft`) in `hinge_auto/runner.py` or a dedicated config helper, update test fixtures/config tests, and verify invalid/missing/unknown fields fail startup before device interaction with `tests.test_runner` config tests.
- [x] 1.5 Add the required `compatibility` block with initial soft criteria to `config.json` and document configuration/validation in `README.md`; verify the shipped config loads in tests and the README config table/example matches the implementation.

## 2. Compatibility model caching

- [x] 2.1 Extend `hinge_auto/result_cache.py` with compatibility cache key inputs (schema/template version, model, canonical profile fingerprint, sender payload, soft criteria) and read/write/delete helpers; add tests in `tests/test_result_cache.py` verifying identical configuration hits and changed soft/sender/model/profile content misses.
- [x] 2.2 Add strict validation on cached compatibility reads, failed-model-call non-caching, atomic/best-effort behavior, and confirmed-send cleanup for compatibility entries; verify corruption/miss/failure/cleanup scenarios with `tests.test_result_cache` and document cache behavior in `README.md`.

## 3. Runner, audit, and dry-run integration

- [x] 3.1 Add nullable `compatibility` state, `set_compatibility`, and serialization to `ProfileAuditRecord` in `hinge_auto/audit_log.py`; verify hard-rule, model, and unreached null records with `tests/test_audit_log.py`.
- [x] 3.2 Insert the compatibility gate into live-run processing after location qualification and before ranking, using the existing skip flow for hard/incompatible verdicts, continuing on `unclear`/`compatible`, stopping with `compatibility_failed` on model failure, and avoiding ranking/opener calls on skip; add `STOP_COMPATIBILITY_FAILED` handling and verify with `tests/test_runner.py` covering each verdict, skip confirmation/failure, stop reason, counters, and audit records.
- [x] 3.3 Wire the same compatibility gate into `--dry-run` reporting (`source`/verdict/evidence/reason, no ranking/opener on rejection, `unclear` continues, `compatibility_failed` non-zero) and verify dry-run reporting scenarios in `tests/test_runner.py`; leave `--inspect-profile` unchanged.
- [x] 3.4 Update `README.md` run/pipeline, dry-run, audit-log fields, stop reasons, privacy disclosure, and cache documentation for compatibility; verify documentation examples/fields match implemented behavior via the test suite and a review of README sections.

## 4. Integration verification

- [x] 4.1 Run the full unit suite (`python3 -m unittest discover -s tests`) and fix any regressions; verify all relevant tests pass and the new compatibility/config/cache/runner/audit coverage is exercised.

## Workflow follow-up

- Run `openspec validate add-profile-compatibility-gate --strict` before archiving.
- Archive the change after review and implementation verification.
