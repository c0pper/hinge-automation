# Tasks

## 1. Chart foundation

- [x] 1.1 Add `echarts` to `web/package.json`, install it, and add a tree-shaken chart registry plus a React `Chart` wrapper with SVG rendering, resize observation, theme updates, reduced-motion handling, click dispatch, and disposal; verify with `npm run build` in `web`.
- [x] 1.2 Add pure chart data adapters and option-builder helpers for composition, ranked, histogram, funnel, heatmap, trend, and comparison data; verify with Node tests covering ordering, multi-select versus part-to-whole behaviour, empty inputs, and click metadata.
- [x] 1.3 Add shared chart-card and accessible data-table components with labels, exact values, low-sample markers, clickable links, and empty states; verify the component helpers through pure-data tests and a successful Vite build.

## 2. Overview charts

- [x] 2.1 Replace the Overview outcome breakdown bars with composition charts for profile outcomes, qualification verdicts, compatibility verdicts, compatibility sources, rose outcomes, and ranked lollipop charts for stop reasons and prompt kinds; verify the build and that each card renders/falls back on sample stats.
- [x] 2.2 Add the extraction completion gauge and the completed-run bubble scatter comparing profiles, duration, likes, and stop reason; verify empty-data handling and tooltip/click metadata with pure adapter tests.
- [x] 2.3 Preserve Overview redaction, summary-mismatch callout, section anchors, and existing loading/empty/error states; verify `npm run build` and inspect the rendered Overview with empty and populated data.

## 3. Vitals distributions and jobs

- [x] 3.1 Render age and height as numeric-order vertical histograms and replace small single-select distribution cards with donuts, keeping horizontal/ranked marks for multi-select and high-cardinality dimensions; verify scope changes and redaction omissions through adapter tests and the build.
- [x] 3.2 Render jobs and job keywords as treemaps while preserving profile-filter links and exact values in the accessible table; verify with pure data tests and the build.

## 4. Vitals relationships and rates

- [x] 4.1 Add the seen-to-qualified-to-sent funnel and retain the selectable vital bucket breakdown with counts and qualification/send rates; verify the funnel uses aggregate outcome counts and the bucket view honours the selected vital.
- [x] 4.2 Add the co-occurrence heatmap with pair selection, labelled rows/columns, tooltips, and accessible tables; verify multiple pairs and empty co-occurrence through adapter tests and the build.
- [x] 4.3 Add ordered drift trend charts, the diverging sender age-gap chart, shared-language and intent-overlap gauges, ranked radial coverage marks, and the completeness distribution chart while keeping the existing exact-value tables/lists; verify unavailable sender, empty drift, and low-sample cases.
- [x] 4.4 Preserve vitals scope switching without refetching, profile click-through/keyboard links, redaction omission messaging, and low-sample indicators across all new charts; verify with adapter tests and the build.

## 5. Integration verification and documentation

- [x] 5.1 Update `README.md` dashboard documentation for the chart-based presentation and local ECharts dependency; verify the documented build command succeeds.
- [x] 5.2 Run the web Node tests and `npm run build`, then inspect the Overview and Profile Vitals in light/dark themes, reduced motion, narrow viewport, populated data, and empty data to confirm no overflow, broken charts, or missing accessible alternatives.
- [x] 5.3 Run the repository test suite relevant to dashboard fixtures and confirm no backend/API/stats behavior changed; verify `git diff --check` and review the final diff for unrelated files.

## Workflow follow-up

- Archive the change after review and verification are complete.
