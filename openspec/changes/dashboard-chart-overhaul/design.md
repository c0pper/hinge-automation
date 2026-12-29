# Design

## Context

The dashboard is a React 19/Vite SPA with hand-written CSS and no charting dependency. Both the Overview and Profile Vitals get all data from the existing `/api/stats` response; no endpoint change is needed. Existing presentation components (`BreakdownCard` in `App.jsx` and `BucketBars` in `Vitals.jsx`) flatten every data shape into horizontal bars.

The dashboard already has light/dark theme tokens on `[data-theme]`, a `theme` state in the app shell, a reduced-motion check, redaction/low-sample rules, click-through from vital buckets to `/profiles`, and a scope toggle that updates cards from loaded data. Charts must fit into those contracts rather than introduce parallel state or data fetching.

## Goals / Non-Goals

**Goals:**
- Introduce one charting dependency and a reusable, accessible chart layer.
- Give distributions, part-to-whole mixes, relationships, and trends chart forms that match their data shape.
- Keep exact values and navigation available without a pointer.
- Preserve theme switching, reduced motion, redaction, low-sample flags, scope switching, and empty/error states.

**Non-Goals:**
- Backend, stats payload, artifact, runner, or profile-browser changes.
- Changing KPI formulas, data definitions, redaction rules, or low-sample thresholds.
- Real-time streaming charts or client-side recomputation of stats aggregates.
- Removing exact-value tables where they are the operational reference (runs, drift, sender lists).

## Decisions

### Use Apache ECharts with a thin React wrapper

ECharts covers the required vocabulary (histograms, donuts, stacked composition, heatmaps, funnels, treemaps, gauges, polar bars, scatter) in one dependency. Recharts lacks native heatmap/gauge/funnel forms; Nivo is React-native but requires many packages and more per-chart plumbing.

Use `echarts/core` with explicit registration of only the used charts/components and the SVG renderer. A local `Chart` component owns `init`, `setOption`, resize observation, cleanup, and click dispatch. Avoid `echarts-for-react` so React 19 compatibility and lifecycle behavior stay under our control. Option builders live in pure modules so they can be tested with Node's test runner.

The SVG renderer is selected because the data volumes are small, labels stay crisp, and SVG is easier to inspect and theme than canvas. Each chart card still provides a DOM table/summary for assistive technology; charts are not the only representation.

Alternatives considered:
- Recharts: familiar React API, but no good answer for heatmaps, gauges, and funnels without extra plugins/custom SVG.
- Nivo: attractive React components, but many dependencies and less consistent availability of gauges/funnels.
- visx: maximum control, but too much bespoke chart code for this scope.

### Chart mapping by data shape

Overview:
- Profile outcomes, qualification verdicts, compatibility verdicts: donut charts with total in the centre.
- Compatibility sources, rose outcomes: 100% stacked composition bars with legends.
- Stop reasons and prompt kinds: lollipop charts (ranked marks), not pie charts.
- Extraction completion: radial gauge alongside existing tiles.
- New run comparison: bubble scatter of completed runs, x = profiles, y = duration, bubble size = likes, colour = stop reason; tooltip includes run ID and values.

Vitals:
- Age and height: vertical gradient histograms, numeric bucket order preserved.
- Gender and single-select dimensions with four or fewer active buckets: donut.
- Multi-select dimensions and dimensions with more than four buckets: ranked lollipop/bars. Multi-select values do not sum to a whole, so pie/donut is forbidden.
- Top jobs and job keywords: treemap.
- Funnel by vital: aggregate seen → qualified → sent funnel (from outcome counts when available) plus a selectable-vital bucket breakdown using paired rate marks; raw counts and rates stay visible. Use the selected dimension's buckets for the breakdown; do not pretend overlapping multi-select counts are a sequential funnel.
- Co-occurrence: heatmap with pair selector when more than one pair exists, labelled rows/columns, and exact counts in tooltip.
- Per-run drift: small-multiple trend charts (median age line and coverage area) ordered by existing drift order, followed by the current exact-value table.
- Sender comparisons: diverging age-gap histogram parsed from younger/same/older bands, plus gauges for shared-language and intent-overlap rates; existing matched-language/intent details remain.
- Coverage: ranked radial bar chart; exact values remain in the accessible data table.
- Data quality: completeness distribution donut plus existing diagnostic values.

All chart categories with existing profile links keep those links. ECharts click handlers call the same navigation helper as the current anchors; the accessible table also contains equivalent links.

### Chart lifecycle and theming

`Chart` receives `option`, `theme`, `ariaLabel`, and an optional click handler. On mount it initialises ECharts with the SVG renderer; a `ResizeObserver` calls `resize`; effects dispose the instance on unmount. `setOption(option, { notMerge: true })` is used when stats or theme change so stale series do not linger.

Colours, text, axis lines, split lines, and tooltip backgrounds are read from the document's CSS custom properties after the theme attribute is applied. The `theme` prop triggers re-reading, so light/dark switching updates charts without reloading. Palette colours derive from existing primary/secondary/tertiary/success/error/surface tokens; a small fixed categorical palette avoids random colours.

A reduced-motion helper controls `animation` and tooltip transition options. Charts pass a stable ARIA label and ECharts `aria` configuration, but the primary accessibility contract is the DOM alternative next to each chart.

### Accessible and exact-value fallback

Every chart card renders a collapsed `<details>` element with a `<table>` (or definition list for single-value gauges) containing the plotted labels and values. The summary is keyboard focusable, so screen-reader and keyboard users can reach exact data. The table includes low-sample markers and navigation links where applicable. Tooltips show the same names, counts, rates, and units; charts do not use colour as the only encoding (labels/legends/tooltip text carry meaning).

For charts with no data after scope/redaction filtering, render the existing card-level empty message and do not mount ECharts.

### Interaction mapping

The vitals scope state stays in `ProfileVitals`; every scope-aware chart receives the active scope and rebuilds from already loaded `stats.vitals`. No callback fetches stats. Hover/focus tooltips show the category name plus `seen`, `qualified`, and `sent` as relevant. Clicking a category invokes the existing `handleVitalLinkClick` navigation path; for keyboard users the fallback table provides anchor links.

`Chart` calls `getZr().on('click', ...)` or ECharts `on('click')` and forwards `params.data.link`/category metadata. Event handlers are removed when the instance is disposed. Chart click targets are pointer affordances only; equivalent DOM links ensure keyboard parity.

### Compatibility constraints

- Existing cards keep their section IDs, headings, notes, redaction callouts, and low-sample pills.
- Keep tables: Runs, per-run drift, and sender matched lists are not replaced.
- No additional network requests. All data comes from the 5-second stats poll already used by the page.
- No external CDN/font/script. ECharts is bundled by Vite into the local build.
- Chart modules are tree-shaken via `echarts/core`; bundle increase is accepted for the local dashboard.

## Risks / Trade-offs

- **Bundle size grows** → register only used charts/components/renderers and keep option builders small; verify the Vite build succeeds.
- **SVG chart labels overflow on narrow cards** → constrain chart height/aspect, rotate or truncate long labels, and keep horizontal scrolling in the card's accessible data table rather than the page.
- **Canvas/SVG charts are not screen-reader friendly** → always render the DOM data table/summary; provide ARIA labels and keyboard-accessible links.
- **Colour contrast in dark mode** → read theme CSS tokens and give light/dark palettes; verify both themes manually.
- **Multi-select buckets look like parts of a whole** → never render those dimensions as donut/pie; use ranked marks and label counts as occurrences.
- **Funnel misrepresents overlapping vital buckets** → funnel uses aggregate outcome counts and bucket breakdown is explicitly a separate rate view.
- **Heavy animations can distract or cause motion issues** → disable animation/transitions when `prefers-reduced-motion` is set and keep draw-in short.
- **ECharts tooltip DOM escapes card clipping** → configure `confine: true` and high z-index within the chart container.

## Migration Plan

1. Add ECharts to the web dependency graph and build the registered chart wrapper/theme helpers.
2. Add pure chart data adapters and tests, then chart card primitives with accessible tables and empty states.
3. Migrate Overview breakdown/extraction cards and add the run comparison chart.
4. Migrate Profile Vitals distributions, funnel, co-occurrence, drift, sender, coverage, and quality cards.
5. Update README and verify build/tests in light and dark themes, reduced motion, redaction, and narrow viewports.

Rollback is limited to reverting the frontend commit and removing ECharts from `web/package.json`; no persisted data or API compatibility concerns.

## Open Questions

None.
