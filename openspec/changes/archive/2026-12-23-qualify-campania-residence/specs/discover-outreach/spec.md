# Spec Delta

## REMOVED Requirements

### Requirement: Italian-signal qualification
**Reason**: Qualification is now based solely on current Campania residence, not Italian-language signals.

**Migration**: Use the location-qualification settings and behavior. Italian words, Italy references, Italian cities, and flags no longer qualify profiles.

## MODIFIED Requirements

### Requirement: Dry-run mode
The system SHALL support a dry-run mode that reads the current profile, reports location qualification with its verdict, cues/evidence, and source, and reports the generated opener without tapping, typing, keys, sends, or otherwise changing profile data. Dry-run MAY use scroll-only gestures to read the full profile. If model adjudication fails during qualification, dry-run SHALL report `qualification_failed` and exit non-zero without sending.

#### Scenario: Dry run performs no device input
- **WHEN** the system is run in dry-run mode on a Discover profile
- **THEN** it prints the location qualification result and generated opener and issues no tap, key, or text input commands

#### Scenario: Dry run scrolls for full profile
- **WHEN** the profile has content below the fold
- **THEN** dry-run may scroll to extract the full profile and prints the complete qualification, prompt selection, and generated opener without tapping, typing, keys, or sending

#### Scenario: Dry run scrolls without actions
- **WHEN** dry-run scrolling encounters the limit prompt, composer, or confirmation overlay
- **THEN** it stops without tapping any action control and reports the overlay state

#### Scenario: Dry run qualification model failure
- **WHEN** dry-run qualification requires model adjudication and the service fails or returns an invalid verdict
- **THEN** it reports `qualification_failed`, exits non-zero, and performs no like or send action
