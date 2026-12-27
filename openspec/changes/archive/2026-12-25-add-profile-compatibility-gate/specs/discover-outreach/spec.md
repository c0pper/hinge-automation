# Spec Delta

## MODIFIED Requirements

### Requirement: Skip non-qualifying profiles
For a profile that is not qualified or is rejected by the compatibility gate, the system SHALL advance past it without sending a like or comment and continue with the next profile.

#### Scenario: Non-qualifying profile is skipped
- **WHEN** the current Discover profile is not qualified
- **THEN** the system sends nothing to that profile and moves to the next profile

#### Scenario: Compatibility-rejected profile is skipped
- **WHEN** the current Discover profile passes location qualification but the compatibility gate rejects it
- **THEN** the system sends nothing to that profile and moves to the next profile

### Requirement: Profile audit record contents
Each profile audit record SHALL include its sequence number, profile name, vitals, qualification fields (source, verdict, cues, evidence, reason), compatibility fields when reached (source, verdict, evidence, reason), extraction completeness, selected prompt, ranking order and reason, generated opener, and status. The selected prompt SHALL record kind, topic, answer, options, or validated photo description. Ranking order entries SHALL record candidate id, kind, and topic.

#### Scenario: Sent profile records all reached fields
- **WHEN** a qualified profile receives a confirmed like
- **THEN** its audit record contains the profile name and vitals, qualification fields, compatibility fields, extraction completeness, selected prompt, ranking order and reason, generated opener, and status `sent`

#### Scenario: Skipped profile records only reached fields
- **WHEN** a profile is not qualified and is skipped
- **THEN** its audit record contains the sequence number, profile name, vitals, extraction completeness, qualification fields, and status `skipped`, without selected prompt, ranking, or opener fields

#### Scenario: Compatibility-skipped profile records compatibility decision
- **WHEN** a profile is skipped by the compatibility gate
- **THEN** its audit record contains the sequence number, profile name, vitals, qualification fields, compatibility source/verdict/evidence/reason, extraction completeness, and status `skipped`, without selected prompt, ranking, or opener fields

#### Scenario: Photo prompt uses validated description
- **WHEN** a photo prompt is selected for a qualified profile
- **THEN** the selected prompt records its kind, topic, and validated photo description rather than a temporary screenshot path

### Requirement: Profile audit terminal outcome
The system SHALL write a profile's audit record exactly once when that profile reaches a terminal outcome: a confirmed sent like (`sent`), a confirmed skip (`skipped`), or a run-stopping failure with status equal to that profile's stop reason. A failure stop SHALL record the fields from all stages reached before the stop.

#### Scenario: Skip failure uses stop reason as status
- **WHEN** a skip tap cannot be confirmed and the run stops with `skip_unconfirmed`
- **THEN** the profile's audit record has status `skip_unconfirmed`

#### Scenario: Ranking failure records reached fields
- **WHEN** prompt ranking fails and the run stops with `ranking_failed`
- **THEN** the profile's audit record contains profile, qualification, and extraction fields with status `ranking_failed`, and has no selected prompt or opener

#### Scenario: Compatibility failure records reached fields
- **WHEN** compatibility evaluation fails and the run stops with `compatibility_failed`
- **THEN** the profile's audit record contains profile, qualification, and extraction fields with status `compatibility_failed`, and has no selected prompt, ranking, or opener fields

#### Scenario: Unconfirmed send is not logged as sent
- **WHEN** an opener is generated and typed but the like is not confirmed and the run stops with `unconfirmed_send`
- **THEN** the profile's audit record contains the selected prompt and generated opener with status `unconfirmed_send`
