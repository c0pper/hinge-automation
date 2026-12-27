# Proposal

## Why

Profiles are only browsable inside the individual run that processed them, so
finding, sorting, or comparing profiles across runs means opening runs one by
one. As the number of runs and profiles grows this becomes impractical and
would not scale if every profile were loaded and rendered at once.

## What Changes

- Add a top-level **Profiles** page at `/profiles` with an Overview / Profiles
  navigation switch, keeping existing run detail at `/?run=<run_id>` and
  preserving the `?redact` setting across views. List controls (search, sort,
  direction, filters) are URL-synced so views are shareable and survive reload.
- Add server-side profile browsing APIs backed by the existing cached
  `StatsScanner`:
  - `GET /api/profiles` returns a page of lightweight profile summaries across
    all runs with `total`, `next_cursor`, and data-derived filter options.
  - `GET /api/profiles/{run_id}/{sequence}` returns full details for one
    profile occurrence for the details sheet.
  - Both honor redaction consistently with the existing run detail endpoint.
- Support server-side search, filtering, and sorting over the full dataset:
  - Search matches profile name and run ID.
  - Filters cover run, profile status, qualification verdict, gender, age
    range, and extraction completeness, combined with AND and removable chips.
  - Sort keys cover profile fields (newest, run, name, status, extraction
    completeness, vitals count) and vitals sorted with comparators suited to
    each vital: numeric age and height; ordered frequency scales for drinking,
    smoking, drugs, and marijuana; ordered scales for education, children, and
    family plans; language count then alphabetical for languages; zodiac
    calendar order; alphabetical grouping for remaining categorical/text
    vitals. Missing or unrecognized values sort last regardless of direction.
- Add cursor-based **Load more** pagination in 50-row pages with a "Showing X of
  Y" counter, keyed on the sort value plus `(run_id, sequence)` so profiles
  arriving during live refresh do not duplicate or skip rows. Auto-refresh
  preserves loaded pages, controls, scroll position, and an open sheet.
- Add compact profile cards showing name/sequence, run, status and verdict,
  headline vitals, a **Go to run** action opening the run detail, and a
  **Details** action opening an accessible sheet that shows the full profile
  (vitals, qualification with cues/evidence, selected prompt, ranking, opener).
  The sheet slides from the right on desktop and from the bottom on mobile,
  closes via Escape, backdrop, or close button, traps and restores focus, and
  lazily loads full details on open.
- Add backend tests, frontend build, documentation, and deployment notes.

## Capabilities

### New Capabilities

- `profiles-browser`: Cross-run profile browsing API and `/profiles` page,
  covering server-side search/filter/sort semantics (including vital-aware
  comparators), cursor pagination, live refresh behavior, redaction, profile
  cards, run navigation, and the responsive accessible details sheet.

### Modified Capabilities

None.

## Impact

- `hinge_auto/web/models.py`: add profile summary, list response, filter
  options, and profile detail models.
- `hinge_auto/web/app.py`: add `/api/profiles` and
  `/api/profiles/{run_id}/{sequence}` endpoints with redaction support.
- `hinge_auto/stats.py` (or a new helper module): build cached flat profile
  index, vital normalization/sort comparators, search/filter queries, and
  cursor pagination over scanned runs.
- `web/src/App.jsx`, `web/src/navigation.js`, new profile-page/sheet
  components, and `web/src/styles.css`: path-based view routing, Profiles
  page controls/cards, details sheet, and responsive styles.
- `web/dist` rebuild/redeploy and `README.md` documentation updates.
- Python unit tests for sorting/filtering/pagination/redaction and new
  endpoint behavior; Vite build plus headless browser checks of the page,
  Load more, sorting/filtering, run links, and sheet behavior.
- No audit-log schema, runner, CLI, or required-dependency changes.
