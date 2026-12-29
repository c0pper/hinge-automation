# Proposal

## Why

Every dashboard breakdown currently renders through the same horizontal bar list, so histograms lose their shape, co-occurrence looks like unrelated rows, drift reads as a table, and runs cannot be compared by duration and output at a glance. The loaded stats already contain distributions, matrices, time-ordered run records, and comparisons; a dedicated chart library can show those relationships while making the local dashboard more engaging to review.

## What Changes

- Add Apache ECharts as the dashboard charting dependency, using tree-shaken chart registration, SVG rendering, and a small local React wrapper that handles resize, theme changes, cleanup, and click events.
- Replace plain bar lists as the primary presentation with charts chosen for each stat: donuts and composition bars for outcome mixes, lollipops for ranked categories, vertical gradient histograms for age and height, a true funnel for seen-to-qualified-to-sent, a co-occurrence heatmap, treemaps for jobs and keywords, run-drift area/line charts, a diverging sender age-gap chart, gauges for sender overlap and extraction completion, radial bars for coverage, and a run bubble scatter for profiles, duration, and likes.
- Keep horizontal bars or tables where they stay the honest or clearest form: multi-select vital distributions whose buckets do not sum to a whole, exact run and drift tables, and accessible data summaries.
- Style charts from the existing light/dark theme tokens with gradients, subtle glow, hover emphasis, and animated transitions while disabling non-essential motion for users who prefer reduced motion.
- Preserve existing dashboard behavior: vital click-through to Profiles, scope switching without an extra request, low-sample indicators, redaction omissions, empty and error states, and read-only local data handling.
- Add keyboard-accessible summaries and a data-table fallback for each chart so meaning and exact values are not available only through hover or colour.
- No backend endpoints, stats payloads, artifact formats, or runner behavior change.

## Capabilities

### New Capabilities

- `dashboard-charts`: interactive, theme-aware dashboard visualizations, including data-shape-appropriate chart selection, chart lifecycle and motion behavior, exact-value tooltips and click-through, and accessible non-chart fallbacks.

### Modified Capabilities

None. Existing overview and profile-vitals requirements continue to define which data and cards are shown; the new capability defines how those stats are visualized and interacted with.

## Impact

- `web/package.json` and `web/package-lock.json`: add the ECharts dependency.
- New chart wrapper, theme adapter, and option builders under `web/src/charts/`, with pure helper tests.
- `web/src/App.jsx`, `web/src/Vitals.jsx`, and `web/src/styles.css`: overview and vitals cards move from the shared bar-list components to chart cards, with accessible summaries and tables.
- `README.md`: describe the chart-based dashboard presentation and local dependency.
- No changes to FastAPI routes, stats aggregation, stored artifacts, redaction rules, profile browsing, or the runner.
