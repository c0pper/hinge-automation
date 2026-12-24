# Proposal

## Why

Live-run audit logs already record structured profile vitals (age, gender,
sexuality, relationship type, lifestyle, religion, zodiac, languages, height,
and more), but the dashboard only renders them as raw chips inside a single
run detail. There is no way to see who is in the profile pool, how outcomes
differ across vitals, where extraction is missing fields, or how the pool is
shifting run over run. Aggregate vitals insights make the existing automation
legible without touching the runner or audit schema.

## What Changes

- Add a pure-stdlib vitals analytics module that canonicalizes vital labels
  through the existing `VITAL_DISPLAY` aliases, parses age and height, applies
  intentional multi-select splitting to comma-separated labels, and tolerates
  missing, malformed, or unknown vital entries.
- Extend `GET /api/stats` with an additive `vitals` block covering:
  - pool distributions for age (histogram + summary), gender, sexuality,
    relationship type, dating intentions, lifestyle fields, religion, ethnicity,
    languages, children/family plans, pets, height, zodiac, and top job values
    and job keywords;
  - per-bucket `seen`, `qualified`, and `sent` counts so the same data powers an
    all/qualified/sent scope toggle and funnel rates by vital;
  - vital coverage and data-quality diagnostics (coverage %, raw labels seen,
    unmapped labels, invalid values, completeness distribution, per-run
    coverage);
  - co-occurrence grids for low-cardinality vital pairs;
  - per-run drift summaries (median age, top intent, coverage) for trend views;
  - optional sender-relative comparisons (age gap, shared language, intent
    overlap) derived from configured `sender` context, degrading gracefully
    when no valid config is available.
- Add small-sample indicators in the UI and make `redact=true` meaningful for
  `/api/stats` by suppressing sensitive vital dimensions (sexuality, ethnicity,
  religion, politics) and hiding buckets with fewer than three profiles while
  reporting that suppression occurred.
- Add a Profile Vitals section to the dashboard Overview with scope selector,
  distribution/histogram cards, lifestyle and identity cards, co-occurrence
  matrix, funnel rates, data-quality cards, sender comparisons, per-run drift,
  and fun cards (zodiac, pets, languages, top jobs).
- Add backend unit tests, API contract tests, and frontend build verification.
  No runner behavior, audit record schema, or existing `/api/stats` fields
  change.

## Capabilities

### New Capabilities

- `profile-vitals-stats`: Aggregated vitals analytics over profile audit
  records, including normalization, pool distributions with qualification/send
  outcomes, coverage and data quality, co-occurrence, per-run drift, optional
  sender-relative comparisons, and redaction-aware API reporting plus dashboard
  presentation.

### Modified Capabilities

None.

## Impact

- New code: `hinge_auto/vitals.py` for pure stdlib aggregation; extensions to
  `hinge_auto/stats.py`, `hinge_auto/web/models.py`, `hinge_auto/web/app.py`;
  Overview UI and styling in `web/src/App.jsx` and `web/src/styles.css`.
- API: `GET /api/stats` response gains an additive `vitals` field; existing
  fields and endpoints remain compatible. `/api/stats?redact=true` now masks
  sensitive/small-count vital aggregates.
- Optional config read: the web app may read `HINGE_CONFIG`/`config.json` for
  sender-relative cards only; missing or invalid config never fails the API.
- Tests and docs updated; no new dependencies, no runner or JSONL schema
  changes, artifacts remain read-only.
