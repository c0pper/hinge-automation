# Spec Delta

## MODIFIED Requirements

### Requirement: Read-only profile inspection
The system SHALL provide a read-only inspection command that performs scroll-only extraction and prints all extracted prompts, photo prompts, vitals, location qualification verdict, cues/evidence, and qualification without taps, keys, typed input, or sends. Inspection SHALL use the same qualifier as live runs, including model adjudication for ambiguous profiles, and SHALL report `qualification_failed` if adjudication fails. Deterministically clear profiles SHALL require no OpenCode call.

#### Scenario: Inspection scrolls without actions
- **WHEN** the inspection command runs on a Discover profile with content below the fold
- **THEN** it scrolls to extract the full profile and prints the results while issuing no taps, keys, text input, or like/send actions

#### Scenario: Inspection reports location qualification
- **WHEN** inspection extracts a profile with clear Campania residence cues
- **THEN** it reports the location qualification verdict and matched cues without calling the qualification model

#### Scenario: Inspection adjudicates ambiguous profile
- **WHEN** inspection extracts a profile whose Campania cues are ambiguous
- **THEN** it uses the qualification model to report the location verdict and evidence

#### Scenario: Inspection qualification model failure
- **WHEN** inspection requires model adjudication and the service fails or returns an invalid verdict
- **THEN** it reports `qualification_failed` without tapping, typing, keys, or sending
