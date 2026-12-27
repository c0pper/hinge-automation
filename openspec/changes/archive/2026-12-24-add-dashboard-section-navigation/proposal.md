# Proposal

## Why

The dashboard overview is a long single-column page, especially with the full
Profile Vitals section, and run detail pages can grow long with many profiles.
There is no navigation aid, so moving between KPIs, breakdowns, extraction,
vitals groups, runs, or detail sections requires manual scrolling. A responsive
sidebar with a mobile burger drawer gives quick section access on both desktop
and phone-sized screens.

## What Changes

- Add a responsive section-navigation shell:
  - A sticky left sidebar beside the content on screens at least `1024px`
    wide, with a slightly wider app shell to accommodate it.
  - Below that width, a burger button in the header opens an off-canvas drawer
    with a backdrop; the drawer closes on item selection, backdrop click, or
    Escape.
- Populate the menu from available sections:
  - Overview: KPIs, Metric Breakdowns, Extraction, Profile Vitals, nested
    Profile Vitals groups (Age/height/gender, Identity & intent, Lifestyle,
    Background & fun, Funnel by vital, Runs & comparisons, Coverage & data
    quality), and Runs.
  - Run detail: run header/meta, summary comparison, and Profiles.
- Clicking a navigation item smooth-scrolls to the section, highlights the
  active section while scrolling, and updates the `#section-id` hash while
  preserving `?run=` and `?redact=`. Loading a URL with a hash jumps to that
  section. The drawer closes after selection.
- Hide the navigation when no target sections are rendered (initial loading,
  empty state, or error state).
- Add accessible control semantics and focus/keyboard behavior, rebuild
  `web/dist`, and document the navigation and hash links.

## Capabilities

### New Capabilities

- `dashboard-section-navigation`: Responsive section navigation for the stats
  dashboard, covering desktop sidebar/mobile drawer behavior, overview and run
  detail menus, scroll-spy/hash synchronization, and accessibility.

### Modified Capabilities

None.

## Impact

- `web/src/App.jsx`: navigation state, sidebar/drawer rendering, burger control,
  section targets, scroll-spy and hash synchronization, icons.
- `web/src/Vitals.jsx`: stable section IDs on Profile Vitals groups and targets.
- `web/src/styles.css`: sidebar, drawer, backdrop, active-state, sticky and
  responsive layout styles.
- Rebuilt `web/dist/assets/*` (gitignored, needs rebuild/redeploy on the VM).
- `README.md`: navigation behavior, hash links, and rebuild note.
- No backend API, audit-log schema, Python CLI, or dependency changes.
- Verification via Vite production build, Python unit suite, and headless
  browser checks for desktop sidebar, mobile drawer, scroll-spy/hash, run
  detail navigation, and preserved query parameters.
