# Tasks

## 1. Filter presentation helpers

- [x] 1.1 Create `web/src/profileFilters.js` with canonical vital-label mapping (including the aliases in `hinge_auto/vital_labels.py`) and an active-filter plan covering run, status, verdict, gender, age, extraction, and vital filters in filter-chip order; add `web/src/profileFilters.test.js` and verify with `node --test web/src/profileFilters.test.js` that aliases map correctly and overlapping filters deduplicate to one requirement
- [x] 1.2 Extend the helper with filter-aware vital selection and matched/remaining pill partitioning: required filter-target vitals take priority within the headline budget, band filters carry the profile's actual value, active `not_reached` verdicts render an effective verdict, and empty remaining groups are omitted; add tests for filtered vital outside the headline set, alias display, min/max age dedupe, gender overlap, `not_reached`, and unchanged no-filter output, and verify with `node --test web/src/profileFilters.test.js`

## 2. Profile card integration and styling

- [x] 2.1 Pass a memoized filter plan from `ProfilesPage` to `ProfileListCard` and render matched pills in a promoted row above the existing groups, moving rather than duplicating them and omitting emptied rows; verify `cd web && npm run build` succeeds and a browser check with active status and vital filters shows the promoted row, removes matched pills from their old groups, and restores the original card layout when filters are cleared
- [x] 2.2 Add the filter-match class and non-color marker (`filter_list` icon plus visually hidden "matches active filter" wording) to matched pills, including `StatusPill` support, while ensuring filtered vital targets, actual age values, and `not_reached` verdict pills appear in the promoted row; verify `cd web && npm run build` and browser checks for a non-headline vital, a `Lives in`/Location alias, an age range, a `not_reached` verdict filter, redacted mode, and unchanged run-detail cards
- [x] 2.3 Style the promoted row and matched pills with the active-filter primary tokens and outline/ring, responsive wrapping, and an adjusted `content-visibility` intrinsic size if needed; verify `cd web && npm run build` and browser checks that matched pills are visually distinct with readable contrast in light and dark themes and wrap cleanly on mobile widths
- [x] 2.4 Update `README.md` Profiles page description to document the promoted matched-pill row, guaranteed filter-target vitals, and highlight behavior; verify the documented behavior matches the built UI and `cd web && npm run build` still succeeds

## 3. Integration verification

- [x] 3.1 Run `node --test web/src/profileFilters.test.js`, `cd web && npm run build`, and `uv run python -m unittest tests.test_profile_browser tests.test_web`; verify helper tests pass, the production build succeeds, and existing profile browser/API tests remain green
- [x] 3.2 Exercise the Profiles page with combined filters, Clear all, Load more/live refresh, and redaction in a browser; verify matched rows update with active filters, persist across loaded pages/refresh, and leave unfiltered and run-detail cards unchanged
