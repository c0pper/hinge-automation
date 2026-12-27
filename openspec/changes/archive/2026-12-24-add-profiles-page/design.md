# Design

## Context

See `proposal.md` for motivation and `specs/profiles-browser/spec.md` for the
behavioral contract. The existing dashboard is a query-param-driven React SPA
served by FastAPI with an SPA fallback, backed by `StatsScanner`, which
caches parsed `run-*.jsonl` files by mtime/size and produces normalized run
and profile records. Vitals are stored as label/value lists; shared
normalization lives in `hinge_auto/vital_labels.py` and parsing helpers
(`parse_age`, `parse_height_cm`) in `hinge_auto/vitals.py`. Existing detail
redaction masks profile names and removes opener text without hiding vitals.

## Goals / Non-Goals

**Goals:**
- Serve the Profiles page at the `/profiles` path with URL-synced browsing
  controls and a top-level Overview/Profiles switch.
- Make search, filtering, and sorting correct across the whole dataset with
  bounded payloads and stable pagination for thousands of profiles.
- Reuse existing scanner caches, normalization, redaction, icons, Material 3
  styles, and profile detail presentation.

**Non-Goals:**
- Cross-run profile deduplication or identity resolution.
- Editing, deleting, or exporting profiles.
- Profile-to-profile comparison, charts, or saved views.
- URL-addressable open details sheets or server-sent streaming updates.
- Changes to audit logs, the runner, CLI, or authentication/local-only
  security model.

## Decisions

### Path-based Profiles view alongside existing query-param routing

The app will derive the active view from `window.location.pathname`
(`/profiles` is Profiles; `/` with `?run=` is Run detail; `/` otherwise is
Overview). Existing run links remain `/?run=<run_id>`, and `?redact` is
preserved on navigation. A top-level Overview/Profiles switch updates history
with `pushState`; a `popstate` listener restores the view, and list controls
are synchronized into the `/profiles` query string with `replaceState` so
typing/searching does not flood history.

- **Why**: the FastAPI SPA fallback and Vite dev server already serve unknown
  paths; this keeps existing `?run=` deep links and ntfy links intact while
  giving Profiles a clean path.
- **Alternative**: `/profiles` as a query param (`/?view=profiles`) — rejected
  because the user explicitly chose a path.
- **Alternative**: moving run detail to `/runs/<id>` — deferred to avoid
  breaking existing links and navigation behavior.

On the Profiles view the section navigation sidebar/drawer is hidden (it is a
per-page table of contents); the header switch remains available.

### Dedicated profile browsing API over a cached flat index

Add `GET /api/profiles` and `GET /api/profiles/{run_id}/{sequence}`. Extend the
stats layer with a flat profile index built from `StatsScanner`'s cached runs.
Each indexed entry stores the run context plus the normalized profile record,
canonical vital lookups, parsed sort keys (age, height, language count, ordered
rank, folded text), and a stable identity `(run_id, sequence)`. The index is
rebuilt only when the scanner's file-state cache changes.

`GET /api/profiles` parameters:
- `sort`: `recent` (default), `run`, `name`, `status`, `extraction`,
  `vitals_count`, or `vital` (requires `vital=<canonical label>`).
- `vital`: canonical vital label, validated against the comparator registry.
- `dir`: `asc` or `desc` (default depends on sort; newest defaults to desc).
- `q`: substring, case-insensitive, matching profile name or run id.
- Filters: `run_id`, `status`, `verdict`, `gender`, `min_age`, `max_age`,
  `extraction` (`complete` or `incomplete`), all AND-combined.
- `limit` (default 50, clamped to 1–100), `cursor`, `redact`.

Response includes `generated_at`, a `revision` token derived from the scanner's
file state, `total`, `limit`, `next_cursor`, data-derived `options` (`runs`,
`statuses`, `verdicts`, `genders`), and `profiles` summaries. Summaries include
run id/start time/state, sequence, name, status, qualification verdict/source,
extraction summary, and vitals — but omit qualification reason/cues/evidence,
selected prompt, ranking, and opener. A card can inline headline vitals while
the payload stays bounded.

`GET /api/profiles/{run_id}/{sequence}` returns the run summary plus the full
normalized `ProfileRecord` (including ranking, selected prompt, qualification
detail, and opener). Missing pairs return 404. Invalid `sort`, `vital`, or
cursor values return a validation error rather than silently falling back.

- **Why**: client-side aggregation would require N+1 `/api/runs/{id}` fetches
  and would break full-dataset sorting/filtering once paginated. Summary rows
  keep 50-row responses small; full details are fetched only on sheet open.
- **Alternative**: return full `ProfileRecord`s in the list — rejected because
  ranking text makes payloads large and unnecessary for cards.
- **Alternative**: reuse `GET /api/runs/{run_id}` for the sheet — rejected
  because it loads every profile in the run just to inspect one.

### Comparators and normalization reuse

Sort key definitions are centralized in a registry keyed by canonical vital
label. They reuse shared parsing/normalization helpers rather than duplicating
vital logic:
- Numeric: `Age` (integer via `parse_age`), `Height` (cm via
  `parse_height_cm`).
- Frequency scales (low to high): `Drinking`, `Smoking`, `Drugs`, `Marijuana`
  with `no/never` < `rarely` < `sometimes` < `yes/often` and aliases.
- Ordered scales: `Education` by education level (high school, trade/college,
  bachelor's, master's, doctorate); `Children` (`Don't have children` <
  `Have children`); `Family plans` (`Don't want children` <
  `Open to children` < `Not sure yet` < `Want children`).
- `Languages Spoken`: number of comma-separated languages, then alphabetical.
- `Zodiac Sign`: Aries through Pisces.
- Other canonical categorical/text vitals: case-folded alphabetical grouping,
  with free-text vitals left unsplit as existing normalization does.

Comparator key shapes are uniform: `(missing_flag, known_flag, value, tie...)`
where missing always sorts last and descending only reverses the value portion
among present values; tie-breakers remain deterministic (`run_start_time`,
`run_id`, `sequence`) in both directions. Unrecognized values sort after known
values but before missing ones.

- **Why**: vitals have mixed semantics; raw string sorting would put age `100`
  before `30` and frequency values in meaningless order.
- **Alternative**: client-side sorting of loaded rows — rejected because it
  only sorts the current page.

### Keyset cursor pagination and refresh behavior

Cursors are opaque base64-encoded JSON containing the last row's sort key and
tie-breaker values plus the query fingerprint (sort, vital, dir, filters,
search, redaction). The next page selects rows strictly after the cursor in
comparator order. This avoids offset drift when live runs append profiles.

For refresh, the client polls `/api/profiles` with its current query and first
limit; when `revision` and `total` are unchanged it skips work. When they
change it refetches the already loaded count by walking the cursor chain,
keeping loaded page count and scroll position. The open sheet refetches its
detail only when the revision changes, and the client caches details by
`(run_id, sequence, revision)`. If a request fails, the previous rows stay on
screen with the existing error-banner pattern.

- **Why**: load-more count and live polling both need stable row boundaries;
  offset pagination duplicates/skips rows when new profiles arrive.
- **Alternative**: numbered offset pages — rejected in favor of Load more;
  offsets are also unstable during live updates.
- **Trade-off**: refetching many loaded pages on every change can make several
  requests; only changes trigger it, pages are small and locally served, and
  the common case is one or two loaded pages.

### Redaction applied before search, sort, and pagination

For `redact=true`, each indexed profile is transformed with the same masking
rules as `redact_run` (name becomes `Profile <sequence>`, opener removed)
before filtering/sorting/cursor generation. Redacted name search and match
ordering therefore operate on masked names and never expose real names or
openers. Sensitive vital dimensions remain visible for per-profile detail as
on the existing run detail endpoint; this change does not alter aggregate
`/api/stats` redaction rules.

### Card, sheet, and shared profile presentation

Extract the read-only profile detail content from `ProfileCard` in
`web/src/App.jsx` into a reusable `ProfileDetails` component. Run detail keeps
its existing card layout; the sheet renders the same complete profile sections
(header/status, vitals, qualification, selected prompt, ranking, opener) plus
run context and a Go to run action.

Cards on `/profiles` are compact: sequence, name, run start/date, status and
verdict pills, a few headline vitals, and Go to run / Details buttons. Cards
use `content-visibility: auto` and stable React keys (`run_id-sequence`).

The sheet is one dialog component using a viewport media query:
- Desktop (`>= 768px`): right-anchored panel, full-height or near-full-height,
  slide-in transform.
- Mobile (`< 768px`): bottom sheet with `max-height` around 90dvh, rounded top
  corners, internal scroll, safe-area bottom padding.

Both variants use `role="dialog"`, `aria-modal="true"`, an accessible title,
backdrop, Escape/backdrop/close handling, focus trap, focus return to the
originating Details button, body scroll lock, loading/error/retry states, and
respect `prefers-reduced-motion` (already exposed by existing helpers). The
sheet is not URL-addressable in this change.

### Toolbar and filter UX

The Profiles view has a toolbar beneath the header: search input, Sort select
(grouped profile fields and vital dimensions), direction toggle, filter button
opening a collapsible filter panel on desktop / sheet or expandable panel on
mobile, and active filter chips with Clear all. Result count shows "Showing X
of Y". Load more appears at the bottom when `next_cursor` is present. Empty,
loading, error (with retry), and no-matching-results states are distinct.
Options for run/status/verdict/gender come from the API `options` object.

## Risks / Trade-offs

- **Large loaded lists accumulate DOM**: fixed 50-row pages still grow if a
  user loads many pages → use lightweight cards and `content-visibility: auto`;
  avoid full profile data in list responses.
- **Live refresh shifts rows when new profiles sort before the cursor**:
  loaded rows may change on refresh → preserve loaded count/scroll and keep the
  sheet keyed by identity; keyset pagination prevents duplicates/skips during
  Load more.
- **Ordered vital scales may meet new Hinge wording**: unknown values still
  sort deterministically after known ones → comparator tests cover aliases and
  unknown values; scales are centralized for easy extension.
- **Route handling regression for `?run=` links and hashes**: adding pathname
  routing could conflict with existing hash/nav logic → centralize view
  resolution and cover deep links, back/forward, run selection, and stale-hash
  clearing with browser checks.
- **Redaction leakage through search/sort**: sorting or searching unmasked
  values could leak names → redact before indexing/querying per request and
  test redacted search/sort behavior.

## Migration Plan

No data or schema migration. Deploy backend and rebuilt `web/dist` together;
existing endpoints and deep links remain compatible. Rollback is redeploying
the prior build/commit. Rebuild via `cd web && npm run build` and redeploy the
dashboard container/service as documented in `README.md`.
