# Proposal

## Why

On the Profiles page, active filters can target fields that are not visible on a profile card: a filtered vital such as `Drinking` is outside the four headline vitals, and a `not_reached` verdict has no pill. Even when the relevant pill is shown, it sits among unrelated metadata with no indication that it is why the profile matched. Promoting and highlighting those pills makes the result list explain itself at a glance.

## What Changes

- When filters are active on the Profiles page, render a promoted matched-pills row near the top of each `ProfileListCard` containing the pills that satisfy the active filters.
- Move matching pills into that row rather than duplicating them; unmatched pills stay in their existing title, meta, and headline-vital rows, and rows that become empty are omitted.
- Order matched pills consistently with the active filter chips, deduplicating overlapping filters such as minimum/maximum age or a gender filter plus a `Gender` vital filter.
- Ensure active filter targets are displayed even when outside the normal headline set: include the filtered vital, `Gender`, and `Age` as needed, canonicalize vital label aliases, use the effective `not_reached` verdict, and show the profile's actual value for band filters.
- Highlight matched pills with the same primary-container/primary color vocabulary as active filter chips, plus a non-color marker and accessible wording, in both light and dark themes.
- Leave cards unchanged when no filters are active and leave run-detail profile cards unchanged. No backend or API changes are required.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `profiles-browser`: Profile cards on the Profiles page must surface and highlight the pills that correspond to active filters, including filter-target vitals outside the headline set.

## Impact

- Frontend: `web/src/Profiles.jsx`, `web/src/profileFilters.js`, `web/src/ui.jsx`, `web/src/styles.css`, and helper tests in `web/src/profileFilters.test.js`.
- Documentation: `README.md` Profiles page description.
- No backend API, stored data, or run-detail profile card changes.
