# Spec Delta

## MODIFIED Requirements

### Requirement: Italian-signal qualification
The system SHALL qualify a Discover profile only when its visible profile text contains at least one whole-word match from the configured signal set: Italian stopwords/words, Italy or Italian references, Italian city names, or the Italian flag emoji. Matching SHALL be case-insensitive and accent-insensitive, and SHALL NOT match a signal inside a longer word.

#### Scenario: Italian stopword qualifies profile
- **WHEN** visible profile text contains the Italian word "sono" as a standalone word
- **THEN** the profile is reported as qualified with that matching signal

#### Scenario: Italy reference qualifies profile
- **WHEN** visible profile text contains "living in Italy" or the Italian flag emoji
- **THEN** the profile is reported as qualified with that matching signal

#### Scenario: English-only profile does not qualify
- **WHEN** visible profile text contains none of the configured signals
- **THEN** the profile is reported as not qualified

#### Scenario: Signal inside another word does not qualify
- **WHEN** the only occurrence of a signal is as part of a longer word, such as "per" inside "super"
- **THEN** the profile is reported as not qualified

#### Scenario: Signals in options, vitals, or photo prompts qualify
- **WHEN** a configured signal appears in a prompt option, a vital field, or a photo-prompt title
- **THEN** the profile is reported as qualified with that matching signal

#### Scenario: Signals in videos do not qualify
- **WHEN** a configured signal appears only in a video prompt, video card, or video media control
- **THEN** the profile is reported as not qualified

### Requirement: Dry-run mode
The system SHALL support a dry-run mode that reads the current profile, reports qualification with matched signals, and reports the selected opener without tapping, typing, keys, sends, or otherwise changing profile data. Dry-run MAY use scroll-only gestures to read the full profile.

#### Scenario: Dry run performs no device input
- **WHEN** the system is run in dry-run mode on a Discover profile
- **THEN** it prints the qualification result and selected opener and issues no tap, key, or text input commands

#### Scenario: Dry run scrolls for full profile
- **WHEN** the profile has content below the fold
- **THEN** dry-run may scroll to extract the full profile and prints the complete qualification and prompt selection without tapping, typing, keys, or sending

#### Scenario: Dry run scrolls without actions
- **WHEN** dry-run scrolling encounters the limit prompt, composer, or confirmation overlay
- **THEN** it stops without tapping any action control and reports the overlay state
