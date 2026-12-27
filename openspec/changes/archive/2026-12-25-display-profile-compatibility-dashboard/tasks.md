# Tasks

## 1. Backend stats normalization, models, and aggregates

- [x] 1.1 Add `_normalize_compatibility` and preserve `compatibility` in `_normalize_profile` in `hinge_auto/stats.py`; update `redact_profile` to omit compatibility `evidence`/`reason` while retaining `source`/`verdict`; add tests in `tests/test_stats.py` for full/partial/missing compatibility and redaction, verifying with `python3 -m unittest tests.test_stats`.
- [x] 1.2 Extend `hinge_auto/web/models.py` with compatibility fields (`Compatibility`, `ProfileRecord.compatibility`, `ProfileSummary.compatibility_verdict`/`compatibility_source`, filter option lists, and `Breakdowns.compatibility_verdicts`/`compatibility_sources`) and add `/api/stats` compatibility verdict/source counts (counting missing as `not_reached`) in `stats.get_stats`; add tests in `tests/test_stats.py` and `tests/test_web.py` for schema validation and mixed/legacy counts, verifying with those modules.

## 2. Profile browser compatibility browsing and API

- [x] 2.1 Extend `hinge_auto/profile_browser.py` rows, options, summaries, filters, and fingerprint/cursor state for `compatibility_verdict` and `compatibility_source`, including `not_reached` matching, null summary values for legacy rows, and redacted detail handling; add tests in `tests/test_profile_browser.py` covering fields, combined filters, `not_reached`, pagination consistency, matched options, and redaction, verifying with `python3 -m unittest tests.test_profile_browser`.
- [x] 2.2 Expose compatibility query parameters and filter options through `hinge_auto/web/app.py` `/api/profiles` and response models, and add `/api` tests in `tests/test_web.py` for compatibility summaries, filters, run detail compatibility fields, `/api/stats` breakdowns, and redacted responses; verify with `python3 -m unittest tests.test_web`.

## 3. Frontend compatibility display

- [x] 3.1 Update `web/src/ProfileDetails.jsx` with the Compatibility section (source/verdict badge, reason, collapsible evidence, not-reached and redacted-hidden states) and update `web/src/App.jsx`/`web/src/ui.jsx` run-detail profile cards with compatibility badges and compatibility status tones; verify with existing frontend tests plus `cd web && npm run build`.
- [x] 3.2 Update `web/src/App.jsx` Overview with compatibility verdict/source breakdown cards and a compatibility-allowed KPI that excludes `not_reached` and handles empty data; verify with frontend tests and `cd web && npm run build`.
- [x] 3.3 Update `web/src/Profiles.jsx` and `web/src/profileFilters.js` with compatibility filter controls, URL persistence/chips, compatibility pills on list cards, matched-pill promotion/highlighting, and filter options; add/update `web/src/profileFilters.test.js`, update `README.md` dashboard/API documentation for all compatibility surfaces and redaction, and verify frontend tests plus `cd web && npm run build`.

## 4. Integration verification

- [x] 4.1 Run the full Python unit suite (`python3 -m unittest discover -s tests`), the frontend test command, and `cd web && npm run build`; fix regressions and confirm all compatibility dashboard coverage passes.

## Workflow follow-up

- Run `openspec validate display-profile-compatibility-dashboard --strict` before archiving.
- Archive the change after review and implementation verification.
