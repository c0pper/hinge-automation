# Tasks

## 1. Shared vital normalization foundation

- [x] 1.1 Extract the canonical vital label mapping into a stdlib-only shared module and update `hinge_auto/profile.py` to use it; verify existing extraction/profile tests pass with `python3 -m unittest tests.test_profile tests.test_extraction`
- [x] 1.2 Implement canonical labeling, age/height parsing, multi-select splitting, and job keyword tokenization in `hinge_auto/vitals.py`; verify unit tests in `tests/test_vitals.py` cover aliases, malformed numbers, multi-select values, and comma-containing jobs and pass with `python3 -m unittest tests.test_vitals`

## 2. Vitals aggregation

- [x] 2.1 Implement pool distributions with `{seen, qualified, sent}` bucket counts, age/height histograms and summaries, top jobs, coverage, data-quality diagnostics, completeness distribution, and per-run coverage in `hinge_auto/vitals.py`; verify tests cover missing vitals, unknown labels, and empty profile sets and pass
- [x] 2.2 Implement co-occurrence grids and per-run drift summaries in `hinge_auto/vitals.py`; verify tests cover pair counts, multi-select options, and median-age/top-intent drift and pass
- [x] 2.3 Implement optional sender-relative comparisons (age gap, shared language, intent overlap) with graceful unavailable behavior; verify tests cover valid sender context and missing/invalid context and pass
- [x] 2.4 Implement redaction mode in the pure stats layer that omits sensitive dimensions and hides buckets under three profiles while reporting suppression; verify tests cover default and redacted aggregates

## 3. Stats scanner and API integration

- [x] 3.1 Extend `StatsScanner.get_stats()` to accept optional sender context and redact flag and embed the `vitals` object without altering existing fields; verify `tests/test_stats.py` covers populated vitals, logs without vitals, malformed lines, cache behavior, and redaction with `python3 -m unittest tests.test_stats`
- [x] 3.2 Add Pydantic vitals response models and wire `/api/stats?redact=true` plus optional sender config loading from `HINGE_CONFIG`/`config.json` with graceful fallback; verify API contract tests in `tests/test_web.py` pass with `uv run python -m unittest tests.test_web`
- [x] 3.3 Document vitals stats, redaction behavior, and optional sender comparison config in `README.md`; verify the documented usage matches the implemented endpoints and env vars

## 4. Dashboard vitals UI

- [x] 4.1 Build `web/src/Vitals.jsx` with scope selector, distribution/histogram cards, identity/intent/lifestyle/background/fun cards, funnel rates, co-occurrence grid, coverage/quality cards, per-run drift, sender comparison cards, low-sample indicators, and empty states; verify `npm run build` succeeds in `web/`
- [x] 4.2 Render the vitals section in `Overview` and add supporting histogram/heatmap/control styles in `web/src/styles.css`; verify `npm run build` succeeds in `web/`

## 5. Integration verification

- [x] 5.1 Run the full Python suite (`uv run python -m unittest discover -s tests`), confirm the frontend production build succeeds with `cd web && npm run build`, and smoke-check `/api/stats` against the sample artifacts for the new `vitals` payload and existing field compatibility
