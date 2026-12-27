# Tasks

## 1. Backend profile index, API models, and endpoints

- [x] 1.1 Add profile browsing response models (summary, list response with revision/total/next_cursor/options, detail response with run context and full profile) and a cached flat profile index built from `StatsScanner` runs, storing canonical vital lookups, normalized sort keys, and stable `(run_id, sequence)` identities; verify unit tests cover malformed logs, empty artifacts, index reuse until file state changes, and summary fields excluding ranking/qualification detail/opener.

- [x] 1.2 Implement vital comparator registry and profile-field sort keys (`recent`, `run`, `name`, `status`, `extraction`, `vitals_count`, `vital=<label>`) including numeric age/height, frequency scales, ordered education/children/family plans, language count, zodiac order, alphabetical grouping, unknown-before-missing ordering, and deterministic tie-breakers; verify unit tests cover every comparator, ascending/descending, missing/unrecognized values, and aliases.

- [x] 1.3 Implement `GET /api/profiles` search (`q` over name/run id), AND-combined filters (`run_id`, `status`, `verdict`, `gender`, `min_age`, `max_age`, `extraction`), data-derived `options`, keyset `cursor` pagination with 50-row default, and validation errors for unsupported sort/vital/cursor; verify FastAPI tests cover combined filters, option facets, complete traversal without duplicates when new profiles are added between pages, and malformed query rejection.

- [x] 1.4 Implement `GET /api/profiles/{run_id}/{sequence}` full detail with 404 for unknown pairs, and apply run-detail-equivalent redaction before search/sort/cursor generation and detail responses when `redact` is enabled; verify tests confirm masked names, absent openers, accurate counts, no name/opener leakage through redacted search or ordering, and unchanged existing `/api/runs` redaction behavior.

- [x] 1.5 Document the new endpoints, query parameters, sorting semantics, cursor pagination, revision field, and redaction behavior in `README.md`; verify documented examples match implementation and existing README/API tests still pass.

## 2. Path routing and Profiles page shell

- [x] 2.1 Add pathname-based view resolution for `/profiles`, `/` Overview, and `/?run=<run_id>` run detail, plus a top-level Overview/Profiles switch, `popstate` handling, redaction preservation, and hiding section navigation on Profiles; verify browser checks cover direct `/profiles` and `/profiles?redact=1` loads, switching views, run detail back navigation, existing `?run=`/hash deep links, and browser back/forward.

- [x] 2.2 Implement URL-synced Profiles query state (search, sort, vital, direction, filters) with `replaceState` updates and parsing/validation on load, and add a profiles API client for list/detail requests parameterized by redaction, cursor, and query controls; verify reload and pasted URLs restore controls/results, invalid URL values recover safely, and API requests carry the expected parameters.

- [x] 2.3 Document the `/profiles` route, Overview/Profiles switch, preserved redaction and run links, and URL-synced controls in `README.md`; verify the README route examples match the implemented navigation and existing documentation tests pass.

## 3. Profiles toolbar, filters, cards, and Load more

- [x] 3.1 Build the Profiles toolbar with search input, grouped Sort select (profile fields and vital dimensions), direction toggle, filter panel/sheet, active filter chips, Clear all, and data-derived run/status/verdict/gender options plus age range and extraction controls; verify headless browser checks cover search, each filter, combined AND filtering, chip removal, clear-all preserving search/sort/direction, and mobile presentation.

- [x] 3.2 Build compact profile cards with sequence, name, run/date, status and verdict pills, headline vitals, and Go to run / Details buttons, plus distinct loading, error-with-retry, no-match, and empty states; verify headless checks confirm card content, redacted card display, Go to run navigating to `/?run=<id>` with redaction preserved, and each state rendering.

- [x] 3.3 Implement 50-row Load more with "Showing X of Y" count, cursor chaining, end-of-list handling, and content-visibility styling for rendered cards; verify headless checks and a seeded multi-hundred/2000-profile fixture confirm 50 rows initially, 50 appended per activation, no duplicates/skips, final-page behavior, and bounded DOM rendering.

- [x] 3.4 Implement live refresh that detects revision/total changes, refetches the loaded range via cursors, preserves controls, loaded count, scroll position, open sheet, and previous rows on request failure; verify headless checks with simulated appended profiles, revision changes, unchanged polling, and failed refreshes confirm state preservation without duplicates or resets.

- [x] 3.5 Document Profiles search, filters, sort keys, Load more behavior, live refresh preservation, and performance/scale notes in `README.md`; verify documented controls and examples match the UI/API and existing tests pass.

## 4. Shared details view and responsive accessible sheet

- [x] 4.1 Extract the read-only profile detail body from `ProfileCard` into a reusable `ProfileDetails` component used by both run detail and the new sheet, preserving existing run-detail rendering and redaction display; verify `npm run build` succeeds and run-detail headless checks confirm existing profile cards and content remain intact.

- [x] 4.2 Build the details sheet with lazy per-profile detail fetching and client caching keyed by identity/revision, loading/error/retry states, run context, Go to run action, and full vitals/qualification/selected prompt/ranking/opener content; verify headless checks confirm one detail request on first open, cache reuse until refresh, error/retry rendering, and correct content for the selected occurrence.

- [x] 4.3 Implement desktop right-side and mobile bottom-sheet layouts with transitions, backdrop, body scroll lock, focus trap, Escape/backdrop/close handling, focus return to the triggering Details button, and reduced-motion support; verify portrait/desktop and narrow viewport headless checks confirm sheet placement, internal scrolling, focus containment/return, closing paths, and no background scroll.

- [x] 4.4 Document the Details sheet behavior, lazy loading, responsive placement, and accessibility behavior in `README.md`; verify the documented behavior matches headless checks and existing docs tests pass.

## 5. Styling and integration verification

- [x] 5.1 Add Material 3 styling for the Profiles toolbar, filter panel/chips, compact cards, counters, Load more, and sheet variants consistent with existing theme tokens and light/dark modes; verify `cd web && npm run build` succeeds and headless screenshots/checks at desktop and mobile widths confirm readable layout in both themes without horizontal overflow.

- [x] 5.2 Run the full Python unit suite, `cd web && npm run build`, and `openspec validate add-profiles-page --strict`; verify all pass without errors or warnings and record integration check results for routing, filtering/sorting, pagination, live refresh, redaction, and sheet accessibility.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Rebuild and redeploy `web/dist` to the dashboard container/service after implementation.
