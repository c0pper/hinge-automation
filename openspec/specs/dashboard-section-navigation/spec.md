# dashboard-section-navigation Specification

## Purpose

Provide responsive sidebar and mobile drawer navigation for jumping directly
to dashboard sections while keeping section URLs shareable and query state
intact.

## Requirements

### Requirement: Responsive navigation shell
The dashboard SHALL show a sticky left sidebar beside the content on viewports at least `1024px` wide. Below `1024px`, the sidebar SHALL be hidden until a header burger button opens an off-canvas drawer with a backdrop.

#### Scenario: Desktop shows sticky sidebar
- **WHEN** the dashboard is opened on a viewport at least `1024px` wide with rendered sections
- **THEN** the sidebar is visible beside the content and remains sticky while scrolling

#### Scenario: Narrow viewport uses burger drawer
- **WHEN** the dashboard is opened below `1024px` wide
- **THEN** the sidebar is not shown inline and a floating burger button stays fixed on screen while scrolling, opening the off-canvas drawer with a backdrop

### Requirement: Overview navigation entries
In the overview, the navigation SHALL list KPIs, Metric Breakdowns, Extraction, Profile Vitals, the nested Profile Vitals groups (Age, height & gender; Identity & intent; Lifestyle; Background & fun; Funnel by vital; Runs & comparisons; Coverage & data quality), and Runs.

#### Scenario: Overview menu includes top-level sections and nested vitals groups
- **WHEN** stats are loaded with profile vitals data
- **THEN** the navigation shows all top-level overview entries and the seven Profile Vitals group entries nested under Profile Vitals

#### Scenario: Empty vitals hides unavailable group targets
- **WHEN** profile vitals data is unavailable or has no profiles
- **THEN** navigation entries target only sections that are actually rendered and omit missing vitals group entries

### Requirement: Run detail adaptation
When a run detail view is open, the navigation SHALL replace the overview entries with that run's header/meta section, summary comparison, and Profiles section. Returning to the overview SHALL restore the overview entries.

#### Scenario: Run detail menu
- **WHEN** a run is selected from the Runs table or opened through `?run=<run_id>`
- **THEN** the navigation lists the run header/meta, run summary comparison, and Profiles sections for the displayed run

#### Scenario: Returning to overview restores menu
- **WHEN** the user returns from run detail to the overview
- **THEN** the navigation shows the overview entries again

### Requirement: Navigation only when targets exist
The navigation SHALL render only when at least one target section is present, and SHALL be hidden during initial loading, error states, and the no-runs empty state.

#### Scenario: Loading, error, and empty states hide navigation
- **WHEN** the dashboard is loading initial stats, showing an error state, or showing the no-runs empty state
- **THEN** no sidebar or burger navigation is displayed

### Requirement: Smooth scroll, scroll-spy, and hash links
Activating a navigation entry SHALL smooth-scroll to its section, highlight the currently visible section while scrolling, and update the URL `#section-id` while preserving `?run=`, `?redact=`, and other query parameters. Loading a URL with a section hash SHALL jump to that section once its content is rendered.

#### Scenario: Clicking an entry scrolls and updates hash
- **WHEN** the user activates a navigation entry for a rendered section
- **THEN** the page smooth-scrolls to that section, marks it active, and sets the URL hash to the section ID without removing existing query parameters

#### Scenario: Scroll-spy updates active entry
- **WHEN** the user scrolls through the dashboard manually
- **THEN** the navigation highlights the section currently in view

#### Scenario: Initial hash deep link
- **WHEN** the browser loads `?run=<run_id>&redact=1#profiles` or an overview hash URL
- **THEN** the dashboard preserves query parameters, renders the relevant view, and jumps to the matching section

#### Scenario: View change clears incompatible hash
- **WHEN** the user switches between overview and run detail, making the previous section hash invalid for the new view
- **THEN** the stale hash is removed or replaced with a valid section hash for the displayed view

### Requirement: Accessible drawer and active-state semantics
The burger button SHALL expose an accessible name, `aria-expanded`, and `aria-controls`. Navigation entries SHALL indicate the active section with `aria-current`. The mobile drawer SHALL close on item selection, backdrop click, or Escape, and Escape SHALL return focus to the burger button.

#### Scenario: Burger state and drawer dismissal
- **WHEN** the user opens and closes the mobile drawer via the burger button, backdrop, or Escape
- **THEN** `aria-expanded` reflects the open state and closing by Escape restores focus to the burger button

#### Scenario: Active section is announced
- **WHEN** a section is active due to navigation or scrolling
- **THEN** its navigation entry exposes `aria-current` while other entries do not
