# Design

## Context

See `proposal.md` for motivation and
`specs/dashboard-section-navigation/spec.md` for requirements. The dashboard is
a Vite + React SPA (`web/src/App.jsx`, `web/src/Vitals.jsx`,
`web/src/styles.css`) with no router or JS test runner. URL state currently
consists of `run` and `redact` query parameters; `App.jsx` already uses
`history.replaceState` to keep `run` in sync. The CSS breakpoints are `640px`
and `1024px`, and the app shell is currently a single `72rem` column.

Overview sections are rendered inside `Overview` (KPI, breakdown, extraction,
vitals, runs), with Profile Vitals groups rendered conditionally inside
`ProfileVitals` when profile data exists. Run detail sections live in
`RunDetail`. The current layout has no stable section IDs or navigation chrome.

## Goals / Non-Goals

**Goals:**
- Add stable section IDs and a shared navigation model for overview and run
  detail views.
- Provide persistent desktop navigation and an accessible mobile drawer without
  adding a routing library or frontend dependency.
- Keep query state (`run`, `redact`) intact while synchronizing section hashes.

**Non-Goals:**
- No new SPA routes, server-side changes, or backend API changes.
- No per-vital-card navigation entries; only the seven named Vitals groups.
- No dashboard polling, data-fetching, or chart behavior changes.

## Decisions

### Shared section IDs with derived navigation items

Give each target a stable ID in the rendered markup:

- Overview: `overview-kpis`, `overview-breakdowns`, `overview-extraction`,
  `overview-vitals`, `overview-runs`.
- Vitals groups: `vitals-age-height-gender`, `vitals-identity-intent`,
  `vitals-lifestyle`, `vitals-background-fun`, `vitals-funnel`,
  `vitals-runs-comparisons`, `vitals-coverage-quality`.
- Run detail: `run-header`, `run-summary`, `run-profiles`.

Export or share the Vitals-availability condition (`available` and
`profile_count > 0`) with the navigation builder so group entries appear only
when `ProfileVitals` renders the groups. `App` computes a single `navItems`
array from the current view (`selectedRunId` / loaded detail vs overview) and
available data; the sidebar and drawer render the same list. When the list is
empty (loading, error, no runs, or no detail yet), the sidebar/burger are not
rendered.

Alternative: query DOM elements to build the menu. Rejected because it couples
rendering order to navigation and would briefly show stale entries before data
loads.

### Plain anchors plus DOM scrolling, no router dependency

Navigation entries render as `<a href="#<id>">` for native link semantics,
with an `onClick` handler that prevents the default jump, closes the mobile
drawer, marks the item active immediately, updates the URL hash via
`history.replaceState` while preserving the existing search string, and calls
`scrollIntoView` with smooth behavior unless the user prefers reduced motion.
CSS `scroll-margin-top` keeps target headings clear of the viewport edge.
Because `replaceState` is already used for `run`, section navigation does not
pollute browser history. On initial render (after stats or run detail appear),
an existing hash matching a rendered target triggers an automatic jump; hashes
that are unknown are left untouched unless the user changes view.

When switching between overview and run detail, handlers clear a hash that is
not valid for the destination view so a stale overview anchor does not remain
attached to a run detail URL (and vice versa). Valid hashes such as
`?run=<id>#run-profiles` survive the async detail load until the target exists
and then scroll to it.

Alternative: React Router or hash-router. Rejected as an unnecessary
dependency for one-page section links and would complicate the existing query
parameter handling.

### Deterministic scroll-spy with rAF-throttled positions

After the target list changes, a passive scroll/resize listener computes each
section's `getBoundingClientRect().top` with a small top offset (roughly 25% of
the viewport or a fixed header offset) and marks the last target above that
line active, falling back to the first target. Updates are throttled with
`requestAnimationFrame`. Clicking an item sets the active ID immediately so
feedback is instant even during smooth scrolling.

Alternative: `IntersectionObserver` with a narrow root margin. Rejected for
oversized Vitals groups where a narrow band can contain no section and cause
flicker or incorrect active states; position calculation is simple for this
small fixed list and deterministic across browsers.

### Single responsive aside styled as sidebar or drawer

Render one `<aside id="dashboard-sidebar">` inside a new `.app-layout` grid.
At `>=1024px`, `.app-shell` widens (about `86rem`) and `.app-layout` uses a
fixed-width left column plus `minmax(0, 1fr)` content column; the aside is
`position: sticky` with its own scroll area. Below `1024px`, the aside is
`position: fixed` off-canvas, translated out until the floating burger
toggles the open class, with a full-screen backdrop and body scroll lock while
open. The floating burger button is fixed to the bottom-right (respecting safe
area insets) so it stays visible while scrolling, is hidden at desktop widths
via CSS, and exposes `aria-label`, `aria-expanded`, and
`aria-controls="dashboard-sidebar"`. Add `menu` and `close` SVGs to the existing
`Icon` component.

The drawer closes on entry selection, backdrop click, or Escape; Escape
restores focus to the burger button via a ref. Anchors carry
`aria-current="location"` when active and nested Vitals entries render in an
indented sub-list. On transition to desktop width the drawer state is closed
so it cannot trap focus after resizing.

### Verification strategy

There is no existing JS test runner; verify with `cd web && npm run build`,
the Python unit suite, and headless Chromium checks against a locally served
app using existing artifacts: desktop sidebar layout, narrow burger/drawer
open-close and Escape, scroll-spy/hash updates, deep link hash restoration with
query params, conditional empty-vitals entries, and overview/run-detail menu
switching. Rebuild `web/dist`; note the build directory is gitignored and must
be rebuilt/redeployed on the VM.

## Risks / Trade-offs

- [Scroll-spy offset can pick the wrong section near section boundaries] ->
  Use the same click target set, update active immediately on click, and tune
  the offset/validation against headless checks.
- [Sticky sidebar on shorter viewports can overflow] -> Give the aside a
  `max-height` and allow internal vertical scrolling.
- [Mobile drawer can leave background scrolling or focus trapped] -> Lock body
  overflow while open, close on Escape/backdrop/selection, return focus to the
  burger, and reset drawer state above the desktop breakpoint.
- [Section IDs become public link contracts] -> Keep IDs explicit and stable
  in code, document hash links in README, and include them in browser checks.
- [New navigation may not cover future sections] -> Derive menu entries from a
  single data-driven list beside the rendered section IDs and skip entries
  whose targets are absent.
