# Spec Delta

## Purpose

Define how dashboard statistics are visualized so each data shape uses an appropriate chart, exact values remain accessible, and charts preserve the dashboard's existing privacy, filtering, and refresh behavior.

## ADDED Requirements

### Requirement: Overview composition and ranked charts
The Overview SHALL present part-to-whole outcome mixes as proportion charts, SHALL use a distinct ranked form for non-composition category counts, and SHALL NOT use a pie or donut for values that do not sum to a whole.

#### Scenario: Outcome composition renders as proportions
- **WHEN** the Overview receives profile outcome, rose outcome, or compatibility verdict counts
- **THEN** those mixes are shown as proportion charts with their category counts available

#### Scenario: Non-composition counts are not drawn as slices
- **WHEN** the Overview displays stop reasons or prompt kinds, whose categories are not parts of one whole
- **THEN** they are shown without pie or donut slices

### Requirement: Run performance comparison
The Overview SHALL include a run comparison chart for completed runs that relates duration to profile count and encodes likes and stop reason, in addition to the run table.

#### Scenario: Completed runs are compared
- **WHEN** stats contain completed runs with duration, profile count, and likes values
- **THEN** the chart displays one comparable run mark with duration, profiles, likes, and stop reason available

#### Scenario: No timed completed runs
- **WHEN** no completed run has duration and profile-count values
- **THEN** the comparison chart shows an empty state rather than an empty plot

### Requirement: Vital distribution chart selection
Vital distributions SHALL use numeric-order histograms for age and height, proportion charts for small single-select dimensions, ranked non-composition marks for multi-select or high-cardinality dimensions, and a treemap for top jobs and job keywords.

#### Scenario: Numeric histograms preserve order
- **WHEN** age or height buckets include non-monotonic input order
- **THEN** the chart renders buckets in numeric order and reflects the active scope

#### Scenario: Multi-select dimension avoids pie slices
- **WHEN** a vital is marked multi-select or has more than four buckets
- **THEN** it is rendered without pie or donut slices

#### Scenario: Jobs render as area comparison
- **WHEN** top job values or job keywords are available
- **THEN** they are shown in a treemap whose tile size represents count with exact values in the chart data

### Requirement: Vital relationship and rate charts
The Profile Vitals section SHALL render seen-to-qualified-to-sent as a funnel, co-occurrence as a heatmap, per-run drift as trend charts, sender comparisons as a diverging age-gap chart plus overlap gauges, and coverage as a radial ranked chart.

#### Scenario: Funnel displays stage conversion
- **WHEN** vital outcome counts are available
- **THEN** the funnel displays seen, qualified, and sent stages and the bucket view retains raw counts and qualification and send rates

#### Scenario: Co-occurrence uses a matrix
- **WHEN** at least one vital pair has co-occurrence cells
- **THEN** the pair is shown as a heatmap with both row and column values labelled and exact counts on hover

#### Scenario: Drift and sender comparisons use trends or gauges
- **WHEN** per-run drift entries or available sender comparisons are present
- **THEN** drift renders ordered trend charts and sender comparisons render an age-gap distribution and overlap gauges without removing the existing exact-value tables or lists

#### Scenario: Coverage uses ranked radial marks
- **WHEN** coverage data contains dimensions with recorded values
- **THEN** coverage renders as radially arranged ranked marks with coverage values available

### Requirement: Interactive chart values and navigation
Charts SHALL show exact counts and rates on hover or focus, SHALL update in place when the vitals scope changes without another stats request, and SHALL preserve profile-navigation links for chart categories that previously linked to filtered profiles.

#### Scenario: Hover reveals exact values
- **WHEN** a user hovers or focuses a chart mark
- **THEN** the chart shows the category name and its exact displayed counts and rates

#### Scenario: Scope change reuses loaded data
- **WHEN** the user switches the vitals scope
- **THEN** all scope-aware charts update from the loaded stats without fetching stats again

#### Scenario: Chart category opens profiles
- **WHEN** a vital category that has a profile-filter target is selected
- **THEN** the dashboard navigates to the same filtered profile list as the previous list link

### Requirement: Accessible chart alternatives
Every chart SHALL have an accessible name and a keyboard-accessible textual alternative that exposes the same categories and exact values, including a data table or expandable summary, so information is not available only through colour or pointer hover.

#### Scenario: Screen reader reaches chart data
- **WHEN** a chart renders with data
- **THEN** its heading names the chart and an expandable data table or textual summary lists every plotted category and value

#### Scenario: Chart status is not colour-only
- **WHEN** a chart distinguishes outcomes, scopes, or low-sample values
- **THEN** each distinction also has text, shape, or pattern rather than colour alone

### Requirement: Chart theme, motion, and responsive behavior
Charts SHALL follow the dashboard light and dark themes, resize within their cards without horizontal page overflow, and disable non-essential animation when the user requests reduced motion.

#### Scenario: Theme changes
- **WHEN** the dashboard switches between light and dark mode
- **THEN** chart text, axes, marks, and tooltips update to theme-appropriate colours without a page reload

#### Scenario: Reduced motion is requested
- **WHEN** the browser reports a reduced-motion preference
- **THEN** charts render without draw or transition animation

### Requirement: Chart privacy, sample, and state behavior
Charts SHALL honour redaction and low-sample rules, SHALL avoid plotting omitted or suppressed data, and SHALL show clear empty states instead of broken marks when data is absent.

#### Scenario: Redaction omits chart categories
- **WHEN** stats identify a dimension as omitted or buckets as suppressed for redaction
- **THEN** the corresponding chart does not plot those categories and indicates the omission

#### Scenario: Empty data does not render axes
- **WHEN** a chart's data is empty after filtering for the active scope
- **THEN** the card shows an empty-state message and no chart axes

#### Scenario: Low-sample buckets remain identified
- **WHEN** a plotted bucket falls below the small-sample threshold
- **THEN** the chart and its accessible data alternative identify it as low sample
