# location-qualification Specification

## Purpose

Qualify Discover profiles for outreach by current Campania residence using deterministic place cues and fail-closed model adjudication for ambiguous cues.

## Requirements

### Requirement: Sole Campania residence gate
The system SHALL qualify a Discover profile only when its extracted profile data indicates current residence in Campania (the Naples area). Italian words, Italy or Italian references, other Italian city names, and the Italian flag SHALL NOT qualify a profile on their own.

#### Scenario: Italian language outside Campania does not qualify
- **WHEN** a profile contains Italian words, an Italy reference, or the Italian flag but no current Campania residence evidence
- **THEN** the profile is reported as not qualified

#### Scenario: Campania residence qualifies without Italian words
- **WHEN** the profile's `Lives in` vital names a Campania town and the rest of the profile is English-only
- **THEN** the profile is reported as qualified with that location cue

#### Scenario: Video-only location cue does not qualify
- **WHEN** a Campania location cue appears only in an excluded video prompt or video card
- **THEN** the profile is reported as not qualified

### Requirement: Campania place coverage
The system SHALL match Campania locations using a bundled gazetteer covering every Campania comune (including small towns and villages), frazioni, Naples neighbourhoods/quartieri, province and region names, and common aliases. Matching SHALL be case-insensitive and accent-insensitive and SHALL NOT match a place name inside a longer unrelated word.

#### Scenario: Small village is recognised
- **WHEN** `Lives in` names a small Campania village or frazione such as Somma Vesuviana, Sant'Anastasia, or Pollena Trocchia
- **THEN** the location is recognised as Campania

#### Scenario: Naples neighbourhood is recognised
- **WHEN** profile data or `Lives in` names a Naples neighbourhood such as Vomero, Posillipo, Chiaia, or Fuorigrotta
- **THEN** the location is recognised as Campania

#### Scenario: Naples alias is recognised
- **WHEN** `Lives in` names the Naples alias `Royal Naples` (optionally with a `Naples` or `Napoli` suffix)
- **THEN** the location is recognised as Campania and qualifies deterministically

#### Scenario: Part of another word does not match
- **WHEN** a gazetteer place name appears only as part of a longer unrelated word or phrase
- **THEN** it does not count as a location cue

#### Scenario: Province or region name is recognised
- **WHEN** profile data names Campania or one of its provinces such as Napoli, Caserta, Salerno, Avellino, or Benevento as a location
- **THEN** the location is recognised as Campania

### Requirement: Deterministic residence verdicts
The system SHALL resolve clear location cases without calling a model: `Lives in` naming a Campania place or explicit current-residence phrasing with a Campania place qualifies; `Lives in` naming a recognised non-Campania place, or no Campania location cues at all, does not qualify.

#### Scenario: Lives in Campania qualifies deterministically
- **WHEN** the profile's `Lives in` vital resolves to a Campania gazetteer place
- **THEN** the profile is qualified without a model qualification call

#### Scenario: Explicit residence phrase qualifies deterministically
- **WHEN** profile text explicitly states living in a Campania place, with no conflicting residence cue
- **THEN** the profile is qualified without a model qualification call

#### Scenario: Recognised non-Campania residence does not qualify
- **WHEN** `Lives in` names a recognised place outside Campania and there is no conflicting Campania residence cue
- **THEN** the profile is not qualified without a model qualification call

#### Scenario: No Campania cue does not qualify
- **WHEN** the profile contains no Campania location, institution, landmark, or tie-only cue
- **THEN** the profile is not qualified without a model qualification call

### Requirement: Tie-only cues are insufficient
Hometown/origin, team or cultural affinity, visit or travel intent, past residence, and past study cues SHALL NOT qualify a profile on their own. They SHALL be treated as ambiguous only when combined with other Campania cues or conflicting residence information.

#### Scenario: Hometown only does not qualify
- **WHEN** the only Campania cue is a hometown or origin mention while current residence is elsewhere or unknown
- **THEN** the profile is not qualified

#### Scenario: Team affinity only does not qualify
- **WHEN** the only Campania cue is support for a Naples team or another affinity mention
- **THEN** the profile is not qualified

#### Scenario: Past study only does not qualify
- **WHEN** the only Campania cue is past study or graduation at a Campania institution
- **THEN** the profile is not qualified

### Requirement: Ambiguous-cue model adjudication
When deterministic cues are indirect, unknown, or conflicting (for example a Campania university, employer, landmark, neighbourhood mention without explicit residence, an unrecognised `Lives in` locality, or mixed Campania and non-Campania cues), the system SHALL request a small text-only verdict from the configured model through the local OpenCode service. Profile text SHALL be treated as untrusted data.

#### Scenario: Indirect Campania cue is adjudicated
- **WHEN** the profile contains a Campania university or employer cue but no deterministic current-residence verdict
- **THEN** the model receives the structured profile data and returns a location verdict

#### Scenario: Conflicting location cues are adjudicated
- **WHEN** deterministic extraction finds both Campania and non-Campania location cues without a clear residence verdict
- **THEN** the model adjudicates the profile

#### Scenario: Valid positive verdict qualifies
- **WHEN** the model returns a valid `in_campania` verdict
- **THEN** the profile is reported as qualified with the returned evidence

#### Scenario: Valid negative or unclear verdict skips normally
- **WHEN** the model returns a valid `not_campania` or `unclear` verdict
- **THEN** the profile is reported as not qualified and skipped normally without stopping the run

### Requirement: Strict model verdict validation
The model qualification response SHALL be strict JSON with exactly `verdict`, `evidence`, and `reason` fields. `verdict` MUST be one of `in_campania`, `not_campania`, or `unclear`; `evidence` MUST be a list of non-empty strings; `reason` MUST be a non-empty string. Malformed JSON, extra or missing fields, or invalid field values SHALL be rejected.

#### Scenario: Malformed verdict is rejected
- **WHEN** the model returns invalid JSON or an unexpected field
- **THEN** the response is rejected as a qualification failure

#### Scenario: Invalid verdict value is rejected
- **WHEN** the model returns a verdict outside the allowed values or an empty reason
- **THEN** the response is rejected as a qualification failure

### Requirement: Qualification failure is fail-closed
When model adjudication is required and the OpenCode service is unavailable, times out, or returns an invalid verdict response, the system SHALL stop the run with a non-clean `qualification_failed` stop reason and send no like.

#### Scenario: Service unavailable during qualification
- **WHEN** an ambiguous profile requires model adjudication and the OpenCode service cannot be reached
- **THEN** the run stops with `qualification_failed` and sends no like

#### Scenario: Timeout or invalid qualification response
- **WHEN** model adjudication times out or returns an invalid response
- **THEN** the run stops with `qualification_failed` and sends no like

### Requirement: Qualification configuration
The system SHALL replace the Italian text signal configuration with validated location-qualification settings, including the qualifier model and timeout and optional additional place or cue entries. Missing or invalid location-qualification settings SHALL fail startup with a configuration error.

#### Scenario: Invalid qualification settings fail startup
- **WHEN** configuration has an invalid qualifier timeout, non-string cue entry, or missing required qualification settings
- **THEN** startup fails with a configuration error before any device interaction

#### Scenario: Legacy signals no longer qualify
- **WHEN** configuration contains legacy Italian signal entries
- **THEN** those entries do not affect qualification
