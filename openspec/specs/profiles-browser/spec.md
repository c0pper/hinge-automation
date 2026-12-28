# profiles-browser Specification

## Purpose

Let operators browse, search, filter, sort, and inspect every profile recorded
across all runs from one lazy-loaded dashboard page without opening runs one
by one, while keeping large artifacts fast and preserving privacy controls.

## Requirements

### Requirement: Profiles page route and navigation

The dashboard SHALL serve a Profiles view at `/profiles` and provide a
top-level switch between Overview and Profiles. Run detail SHALL remain at
`/?run=<run_id>`, and `?redact` SHALL carry across views. Search, sort,
direction, and filter controls SHALL be reflected in the URL so reloading or
sharing restores the same view.

#### Scenario: Open Profiles page and return to overview

- **WHEN** a user navigates to `/profiles` and selects Overview
- **THEN** the Profiles view renders and the Overview view opens at `/`

#### Scenario: Shareable controls and preserved redaction

- **WHEN** a user sets search, sort, and filters while redaction is enabled and reloads the page
- **THEN** the controls and redacted display are restored from the URL

#### Scenario: Open a run from Profiles

- **WHEN** a user activates Go to run on a profile card with redaction enabled
- **THEN** the run detail view opens at `/?run=<run_id>` with redaction still enabled

### Requirement: Cross-run profile list API

The backend SHALL expose `GET /api/profiles` returning a page of lightweight
profile summaries across all stored runs, including the owning run metadata,
profile identity, status, qualification verdict, extraction summary, and
headline vitals. The response SHALL include the total match count, the next
cursor when more rows exist, and filter options derived from the available
data rather than hardcoded values.

#### Scenario: Summaries across runs

- **WHEN** multiple runs contain stored profile records
- **THEN** `/api/profiles` lists profile occurrences from all of them with run context and summary fields only

#### Scenario: Data-derived filter options

- **WHEN** recorded profiles contain the observed status and verdict values
- **THEN** the response exposes those values as filter options without requiring a separate request

#### Scenario: Malformed and empty artifacts

- **WHEN** the artifact database is empty or malformed legacy records were skipped during import
- **THEN** the endpoint succeeds with valid rows or an empty list and total of zero

### Requirement: Profile search and filters

The list API and Profiles view SHALL support free-text search matching profile
name and run ID, plus filters for run, profile status, qualification verdict,
gender, age range, and extraction completeness. Active filters SHALL combine
with AND, be shown as removable chips, and provide a clear-all action that
updates the result total.

#### Scenario: Search by name or run identifier

- **WHEN** a user searches for part of a profile name or run ID
- **THEN** only matching profiles are returned and counted, including matches outside the currently loaded page

#### Scenario: Combined filters

- **WHEN** a user selects a run and a status and sets an age range
- **THEN** only profiles satisfying all selected criteria are returned

#### Scenario: Clear accumulated filters

- **WHEN** a user activates clear all
- **THEN** all filters are removed while search, sort, and direction remain unchanged

### Requirement: Profile field sorting

The list API SHALL sort the full result set by newest, run, name, status,
extraction completeness, or vitals count with an ascending or descending
direction. Missing values SHALL sort after present values regardless of
direction, and ties SHALL be broken deterministically by run start time and
profile sequence so ordering stays stable across pages.

#### Scenario: Sort by name with missing values

- **WHEN** a user sorts by name with missing or unnamed profiles in descending order
- **THEN** named profiles appear in reverse alphabetical order and unnamed profiles appear after them

#### Scenario: Stable tie ordering

- **WHEN** multiple profiles share the same sort value across runs
- **THEN** they are ordered consistently by run start time and sequence on every page

### Requirement: Vital-aware sorting

The list API SHALL sort by canonical vitals using comparators suited to each
vital: numeric age and height; ordered frequency scales for drinking, smoking,
drugs, and marijuana; ordered scales for education, children, and family
plans; language count then alphabetical for languages; zodiac calendar order;
and alphabetical grouping for remaining categorical and text vitals.
Unrecognized vital values SHALL sort after known values and missing vital
values last regardless of direction.

#### Scenario: Numeric vital sort

- **WHEN** a user sorts by height descending
- **THEN** profiles with parseable heights are ordered tallest first and profiles without height appear last

#### Scenario: Ordered frequency sort

- **WHEN** a user sorts by drinking ascending
- **THEN** profiles are ordered from never/no through sometimes to often/yes, followed by unrecognized and missing values

#### Scenario: Alphabetical vital grouping

- **WHEN** a user sorts by location or job
- **THEN** profiles are grouped alphabetically by that vital value and missing values appear last

### Requirement: Cursor pagination with Load more

The Profiles view SHALL request results in pages of 50 rows using a cursor
that encodes the sort position and stable tie-breakers. It SHALL display a
"Showing X of Y" count and append the next page only when the user activates
Load more, without duplicates or skipped rows while new profiles are recorded.

#### Scenario: Load additional profiles

- **WHEN** more profiles match than are currently displayed and the user activates Load more
- **THEN** the next 50 rows are appended and the displayed count updates

#### Scenario: Live arrivals do not shift pages

- **WHEN** new profiles arrive while a user is viewing loaded pages and then activates Load more
- **THEN** already displayed profiles are not duplicated and no matching profiles between pages are skipped

#### Scenario: Final page

- **WHEN** the last matching profile is displayed
- **THEN** the Load more control is unavailable and the count shows all matching profiles

### Requirement: Lightweight cards and lazy profile details API

Profile cards SHALL show a compact summary with links or buttons for Go to run
and Details. The full profile details SHALL be loaded on demand through
`GET /api/profiles/{run_id}/{sequence}` and cached in the client until the next
refresh. Unknown profile identifiers SHALL return not found rather than data
from another profile.

#### Scenario: Open details for a profile

- **WHEN** a user activates Details on a profile card
- **THEN** the full profile is requested once and displayed without navigating away from Profiles

#### Scenario: Unknown profile request

- **WHEN** a client requests a run/sequence pair that does not exist
- **THEN** the backend responds with not found

### Requirement: Profile details prompt list

The shared profile details view SHALL display every profile prompt recorded
for the profile with its kind, topic, and answer or options, including for
profiles skipped before ranking (for example by the compatibility gate).
Photo prompts SHALL display their kind and topic without requiring an answer.
Legacy profile details without recorded prompts SHALL omit the prompt list
without error, and redacted mode MAY keep prompt content consistent with
selected prompt and ranking details.

#### Scenario: Compatibility-skipped profile shows prompts and answers

- **WHEN** a user opens details for a profile skipped by the compatibility gate
- **THEN** the details show every recorded profile prompt with its answer or options even though no ranking or selected prompt exists

#### Scenario: Legacy profile without recorded prompts

- **WHEN** a user opens details for a legacy profile record without a prompts field
- **THEN** the details render without a prompt list or error

### Requirement: Responsive accessible details sheet

The Details action SHALL open a modal sheet that slides in from the right on
desktop and from the bottom on mobile, showing complete vitals, qualification
reason with cues and evidence, all recorded profile prompts, selected prompt,
full ranking, opener, and run context. The sheet SHALL trap focus, restore focus to its triggering control
on close, close via Escape, backdrop click, or close button, lock background
scroll while open, and respect reduced-motion preferences.

#### Scenario: Desktop sheet placement

- **WHEN** a user opens Details in a desktop-width viewport
- **THEN** the sheet appears anchored to the right edge and can be closed with Escape, backdrop, or the close button

#### Scenario: Mobile bottom sheet

- **WHEN** a user opens Details in a narrow viewport
- **THEN** the sheet appears from the bottom, remains internally scrollable, and returns focus to Details when closed

### Requirement: Redaction on profile browsing endpoints

Requests with `redact=true` or `redact=1` SHALL mask profile names consistently
with the existing run detail redaction and SHALL omit opener text from
summaries and detail responses. Redacted search and sorting SHALL NOT reveal
unredacted names or openers through matching or ordering behavior.

#### Scenario: Redacted profile list

- **WHEN** `/api/profiles?redact=true` is requested
- **THEN** profile names are masked, summaries do not include opener text, and counts and totals remain accurate

#### Scenario: Redacted profile detail

- **WHEN** a redacted profile detail is requested
- **THEN** the name is masked and opener text is absent while vitals and ranking details remain available

### Requirement: Live refresh preserves browsing state

The Profiles view SHALL refresh automatically while the tab is visible and
SHALL preserve the loaded page count, active search, sort, direction, filters,
scroll position, and any open details sheet. A refresh SHALL NOT reset the list
to the first page or close the sheet.

#### Scenario: Refresh while browsing

- **WHEN** the automatic refresh runs after a user has loaded multiple pages, filtered the list, and opened a sheet
- **THEN** the controls and loaded rows remain in place and the open sheet still shows its profile

#### Scenario: Failure keeps existing results

- **WHEN** a refresh request fails
- **THEN** the previously loaded profiles remain visible with an error indication instead of an empty page

### Requirement: Promoted filter-matched profile pills

When filters are active on the Profiles page, each profile card SHALL render a promoted matched-pills row before its other pill groups containing the pills that correspond to the active filters. Matching pills SHALL be moved from their normal groups rather than duplicated, deduplicated across overlapping filters, and ordered to follow the active filter chips. Cards SHALL be unchanged when no filters are active.

#### Scenario: Active filters promote matching pills

- **WHEN** a user filters Profiles by status and by a vital value
- **THEN** each matching card shows the matching status and vital pills in a promoted row above the remaining pills, and those pills no longer appear in their original groups

#### Scenario: Multiple matched pills follow filter order

- **WHEN** a user activates run, verdict, and gender filters together
- **THEN** the matched run, verdict, and gender pills appear in the promoted row in the same order as the active filter chips

#### Scenario: Overlapping filters produce one pill

- **WHEN** minimum and maximum age filters or both the gender filter and a Gender vital filter are active
- **THEN** the matched row shows a single Age or Gender pill rather than duplicate pills

#### Scenario: No active filters

- **WHEN** no filters are active on the Profiles page
- **THEN** profile cards render their existing pill groups without a promoted matched row or filter highlight

### Requirement: Filter targets represented on profile cards

Profile cards on the Profiles page SHALL display a pill for every active filter target present in the profile summary, even when that target is outside the default headline vitals. Vital label aliases SHALL map to their canonical filter label, band filters SHALL show the profile's actual value rather than the filter band, and an active `not_reached` verdict filter SHALL show a Not reached pill.

#### Scenario: Filtered vital outside the headline set

- **WHEN** a user filters by a vital such as Drinking that is not one of the default headline vitals
- **THEN** the matched card includes a Drinking pill showing the profile's value in the promoted row

#### Scenario: Filtered vital uses an alias label

- **WHEN** a user filters by Location and the profile vital is labelled Lives in
- **THEN** the card shows a Location pill with that value in the promoted row

#### Scenario: Age range filter shows actual age

- **WHEN** a user filters by minimum or maximum age
- **THEN** the card shows a matched Age pill containing the profile's actual age

#### Scenario: Not-reached verdict filter

- **WHEN** a user filters by the not_reached qualification verdict
- **THEN** matching cards show a Not reached pill in the promoted row

### Requirement: Accessible filter-match highlight

Pills in the promoted matched row SHALL be visually distinguished from ordinary card pills using the same primary match palette as active filter chips in light and dark themes, and SHALL include a non-color indicator and accessible wording identifying them as matching an active filter.

#### Scenario: Matched pill highlight

- **WHEN** a pill is displayed in the promoted matched row
- **THEN** it uses the filter-match highlight treatment, includes a non-color marker, and exposes accessible text indicating it matches an active filter

#### Scenario: Theme consistency

- **WHEN** the dashboard is viewed in light or dark theme
- **THEN** matched pills remain visually distinct with readable contrast in both themes

### Requirement: Compatibility profile summaries and options
The `/api/profiles` summary SHALL include compatibility verdict and source fields, null when unreached or absent, and filter options SHALL expose observed compatibility verdicts and sources plus `not_reached`.

#### Scenario: Compatibility summary fields and derived options
- **WHEN** `/api/profiles` reads profiles with compatibility verdicts and sources plus legacy records without the field
- **THEN** each summary includes its compatibility verdict/source or null when unreached and the options include observed values plus `not_reached`

### Requirement: Compatibility profile filters
List requests SHALL support compatibility verdict and source filters combined with existing filters, treat `not_reached` as unreached or missing compatibility, and preserve compatibility filters in cursor and fingerprint state.

#### Scenario: Combined compatibility filters
- **WHEN** a client requests `/api/profiles` with compatibility verdict and source filters alongside another existing filter
- **THEN** only profiles satisfying all selected filters are returned and pagination remains stable across pages

#### Scenario: Filter unreached compatibility
- **WHEN** a client filters profiles by compatibility verdict `not_reached`
- **THEN** profiles with missing or unreached compatibility are returned and profiles with reached compatibility are excluded

### Requirement: Compatibility pills and filter controls
Profile cards on the Profiles view SHALL show compatibility pills. The view SHALL expose compatibility verdict/source filter controls with URL persistence, active filter chips, and matched-pill highlighting when compatibility filters are active.

#### Scenario: Compatibility pills and matched highlighting
- **WHEN** compatibility filters are active on the Profiles page
- **THEN** matching profile cards promote and highlight their compatibility pills and URL reload restores the compatibility filter controls

#### Scenario: Compatibility filter controls update results
- **WHEN** a user selects a compatibility verdict or source filter
- **THEN** the list requests the filtered profiles and shows removable active filter chips

### Requirement: Profile details compatibility section
The shared profile details sheet SHALL display compatibility source and verdict, reason, and collapsible evidence when available, show not reached when compatibility is absent or unreached, and explain compatibility-skipped profiles with status `skipped`. In redacted mode the sheet SHALL keep compatibility source and verdict visible while omitting evidence and reason and indicating those details are hidden.

#### Scenario: Details show compatibility information
- **WHEN** a user opens profile details for a profile with compatibility data
- **THEN** the sheet shows the source, verdict, reason, and an expandable evidence list

#### Scenario: Details show unreached compatibility
- **WHEN** a user opens profile details for a legacy profile with null or missing compatibility
- **THEN** the sheet reports compatibility as not reached without errors

#### Scenario: Redacted profile details compatibility
- **WHEN** a user opens profile details while redaction is active
- **THEN** compatibility source and verdict remain visible, evidence and reason are not displayed, and the sheet indicates those prose details are hidden
