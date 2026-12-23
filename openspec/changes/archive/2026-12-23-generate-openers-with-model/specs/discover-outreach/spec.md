# Spec Delta

## REMOVED Requirements

### Requirement: Configurable opener pool
**Reason**: Replaced by model-generated openers produced from each profile's selected prompt and configured inspiration examples.
**Migration**: Move proven opener wording into the configured inspiration examples; comments are no longer rendered from static templates or placeholders.

### Requirement: Opener rotation
**Reason**: A fresh model-generated opener is produced for every qualified profile, so rotation over a static pool no longer applies.
**Migration**: Remove rotation expectations; opener generation failures now stop the run with `opener_generation_failed`.

## MODIFIED Requirements

### Requirement: Like-with-comment delivery
For each qualified profile, the system SHALL open the like flow from Discover, enter exactly one generated opener as the comment, submit it, and confirm that the app advanced to another profile before counting the like as sent.

#### Scenario: Qualified profile receives like with comment
- **WHEN** the current Discover profile is qualified
- **THEN** the system submits one like containing the generated opener and advances to the next profile

#### Scenario: Unconfirmed send is not counted
- **WHEN** the app does not advance to a new profile after submitting the like
- **THEN** the like is not counted as sent and the run stops with an error

### Requirement: Dry-run mode
The system SHALL support a dry-run mode that reads the current profile, reports qualification with matched signals, and reports the generated opener without tapping, typing, keys, sends, or otherwise changing profile data. Dry-run MAY use scroll-only gestures to read the full profile.

#### Scenario: Dry run performs no device input
- **WHEN** the system is run in dry-run mode on a Discover profile
- **THEN** it prints the qualification result and generated opener and issues no tap, key, or text input commands

#### Scenario: Dry run scrolls for full profile
- **WHEN** the profile has content below the fold
- **THEN** dry-run may scroll to extract the full profile and prints the complete qualification, prompt selection, and generated opener without tapping, typing, keys, or sending

#### Scenario: Dry run scrolls without actions
- **WHEN** dry-run scrolling encounters the limit prompt, composer, or confirmation overlay
- **THEN** it stops without tapping any action control and reports the overlay state
