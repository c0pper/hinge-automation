# Design

## Context

See `proposal.md` for motivation. `ProfileListCard` in `web/src/Profiles.jsx` receives a `ProfileSummary` plus `redact` and two callbacks; it does not currently receive the filter controls. The card renders three pill groups: status and verdict in the title row, run and extraction in the meta row, and up to four headline vitals from a fixed label priority list. `ProfilesPage` already derives `activeFilters` from `controls` and renders removable active-filter chips in a fixed order: run, status, verdict, gender, minimum age, maximum age, extraction, and vital filter.

The list API already filters server-side and returns the profile's full raw vitals array in each summary, so presentation can stay client-side without changing query semantics or the response model. The backend exposes filter options using effective values that can differ from the summary fields: `judgment` verdicts include `not_reached` while `qualification_verdict` is `null` for profiles without a qualification record, and filters use canonical vital labels while summaries keep raw labels such as `Lives in` and `Work`.

## Goals / Non-Goals

**Goals:**

- Explain on each card why it matched active filters by showing matching pills in a promoted row first.
- Keep the filter-to-pill mapping aligned with the active filter chips and backend filter order.
- Show filter-target vitals even when they fall outside the normal headline selection.
- Distinguish matched pills with the existing primary filter color vocabulary and a non-color/accessible cue.
- Keep the run-detail profile card, API, sorting, pagination, and unfiltered Profiles layout unchanged.

**Non-Goals:**

- No backend, API response, cache fingerprint, or filtering-semantics changes.
- No free-text search highlight in profile names or run IDs; `q` remains represented only by its existing controls and chips.
- No redesign of the Details sheet or changes to run-detail `ProfileCard`.
- No attempt to solve or display elusive/missing filter targets that are not present in the profile summary.

## Decisions

- **Build a filter plan in `ProfilesPage`, not on the server.** Derive a memoized descriptor from `controls` once and pass it to each `ProfileListCard`. It identifies which pill fields are active and their order. This avoids touching the API contract and keeps the UI in sync with the active filter chips. Server-provided match metadata was rejected as redundant because the client already has the controls and the server guarantees every returned card matches.
- **Put pure presentation logic in a small helper module.** Canonical label mapping, active-filter plan construction, vital selection, and matched/remaining pill partitioning belong in `web/src/profileFilters.js`, with `web/src/profileFilters.test.js` run through Node's built-in test runner. This keeps `Profiles.jsx` focused on rendering and makes ordering, deduplication, aliases, and band-value behavior testable without adding a frontend test framework.
- **Trust server filtering for matching values; do not reimplement value matching.** A card is in the list only because it passed the active filters. The client maps each active filter field to its corresponding pill (e.g. vital filter `Drinking` to the `Drinking` vital, age filters to `Age`) rather than checking age bands, height bands, or multi-select values. This prevents client/server drift for rules like `Age=30-34` or `Languages Spoken=italian`.
- **Promote by moving, not duplicating.** Split card pills into matched and unmatched sets. Render matched pills in a new row directly under the title row in filter-chip order, then render only unmatched pills in their existing groups. Omit any group whose pills were all promoted. A duplicate summary row was rejected because repeating the same value in two places adds noise.
- **Normalize and deduplicate pill identities.** Map raw vital labels to canonical labels with a small frontend helper mirroring `hinge_auto/vital_labels.py` (e.g. `Lives in` to `Location`, `Work` to `Job`, `Languages` to `Languages Spoken`, `Star sign` to `Zodiac Sign`). Build the matched list in filter order and dedupe by pill identity so minimum and maximum age share one `Age` pill and overlapping gender/vital filters share one `Gender` pill. An API-provided canonical map was considered but rejected to avoid model and cache changes for a presentation concern.
- **Reserve vital slots for filter targets.** When filter targets include vitals outside the default headline selection, include them first and fill remaining slots from the existing headline priority up to the four-pill budget. Filter targets always take precedence over non-required headline fillers. Show the profile's raw value for band filters (`Age: 30`, not `Age: 30-34`).
- **Handle `not_reached` on demand.** When the verdict filter is active and `qualification_verdict` is null, render the existing verdict pill with an effective `not_reached` label in the matched row. When no verdict filter is active, preserve the current behavior of omitting an absent verdict pill.
- **Reuse the active filter chip palette for matched pills.** Apply the existing `primary-container` / `on-primary-container` pair and a primary outline/ring to matched pills across status, meta, and vital pill types, matching the removable filter chips. Add a small `filter_list` icon and visually hidden "matches active filter" wording per matched pill so color is not the only cue. Keeping semantic status colors and only adding a ring was considered, but a single match tint makes the filter relation consistent across neutral and semantic pills; status meaning remains in the pill text and re-themes when filters clear.
- **Keep highlight only in the promoted row.** Unmatched pills in their original groups keep their existing tone and visual weight; there is no card-level background change.

## Risks / Trade-offs

- **Repeated highlights for equality filters**: every returned card satisfies every active filter, so an equality filter such as status produces the same highlighted pill on every row. The promoted row stays compact and only appears for active filters, which keeps it as a quick confirmation; if it proves noisy later, the presentation can be tuned without changing filtering behavior.
- **Alias map drift**: the frontend canonical label map duplicates a small part of `vital_labels.py`. Keep it in one helper near the existing headline label map with a reference to the backend source, and cover representative aliases in verification.
- **Layout shift with `content-visibility`**: adding a row can increase card height beyond the current `contain-intrinsic-size` estimate and cause scroll-size adjustment while browsing. Validate wrapped layouts at desktop and mobile widths and adjust the intrinsic-size estimate if needed.
- **Status color semantics during filtering**: matched status and verdict pills switch to the primary match tint while filters are active. The visible text still states the status/verdict, and clearing filters restores semantic tones.
- **No filter-target pill for missing data**: if a summary unexpectedly lacks a target vital, no pill is fabricated. Backend filtering generally guarantees the target exists for matchable filters, except for effective verdicts handled above.
