# Spec Delta

## ADDED Requirements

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
