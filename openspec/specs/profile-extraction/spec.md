# profile-extraction Specification

## Purpose

Extract complete Discover profile information across the full scrollable profile, classifying text prompts, option prompts, photo prompts, and vitals while excluding videos.

## Requirements

### Requirement: Full-profile scroll extraction
The system SHALL collect profile content across the full vertically scrollable profile by taking ordered snapshots and stitching overlapping content into a complete profile.

#### Scenario: Prompts below the fold are extracted
- **WHEN** a profile has prompts or vitals below the first visible viewport
- **THEN** scrolling extraction includes all of them in their profile order

#### Scenario: Split cards are stitched
- **WHEN** a card's label is visible in one snapshot and its answer or options appear in a later snapshot
- **THEN** the stitched profile groups that label and its content as one card

### Requirement: Card classification
The system SHALL classify extracted content into text prompts with answers, option prompts with options, photo prompts, vitals, and media cards.

#### Scenario: Option prompt is classified
- **WHEN** the profile shows a prompt followed by multiple `Option:` labels
- **THEN** it is extracted as one option prompt containing all option texts

#### Scenario: Photo prompt is classified
- **WHEN** the profile shows a `Photo prompt:` heading with an attached photo
- **THEN** it is extracted as a photo prompt with its title and an association to its photo card

#### Scenario: Vitals are extracted
- **WHEN** profile vitals such as age, job, school, religion, or relationship type are visible
- **THEN** they are extracted as structured vital fields

### Requirement: Video exclusion
The system SHALL exclude video cards, video prompts, and volatile video controls from extracted profile text, qualification text, and ranking candidates.

#### Scenario: Video prompt is ignored
- **WHEN** a profile contains a `Video prompt:` card or playable video card
- **THEN** its content is not present in extracted prompts, profile text, or ranking candidates

#### Scenario: Volatile media controls do not affect extraction
- **WHEN** a playing video exposes changing labels such as elapsed time or mute state
- **THEN** those labels are ignored and do not alter the extracted profile content or stop detection

### Requirement: Scroll bottom detection
The system SHALL stop scrolling only when two consecutive scrolls add no new stable content, ignoring volatile media labels, and SHALL also stop at a configured maximum scroll count.

#### Scenario: Bottom with a trailing video
- **WHEN** the last profile card is a video and its playback labels change between scrolls
- **THEN** scrolling stops after two scrolls with no new stable content rather than continuing indefinitely

#### Scenario: Scroll cap reached
- **WHEN** the scroll count reaches the configured maximum before stable-content exhaustion
- **THEN** extraction stops and reports the incomplete extraction

### Requirement: Safe extraction gestures
The system SHALL use only scroll gestures in a safe content region during extraction, SHALL check for limit, composer, and confirmation overlays before each scroll, and SHALL NOT tap like, skip, or send controls while extracting.

#### Scenario: Overlay interrupts extraction
- **WHEN** the limit prompt, composer, or send-confirmation sheet appears during scrolling
- **THEN** extraction stops without tapping any action control and reports the overlay state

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

### Requirement: Quick scroll-to-top preparation

The system SHALL scroll a Discover profile back to its top before extraction or inspection using quick fling-style downward swipe gestures in the safe content zone, and SHALL confirm stable top content with fewer gestures than repeated small incremental scroll steps. The system SHALL use the same quick reset when returning to the top before locating a selected prompt's Like control.

#### Scenario: Scrolled profile reaches top with fewer quick gestures

- **WHEN** extraction or a Like-target lookup starts on a Discover profile scrolled well below its first cards
- **THEN** quick downward safe-zone swipe gestures return the profile to a confirmed stable top with fewer scroll gestures than repeated small incremental steps

#### Scenario: Already-at-top profile is confirmed

- **WHEN** extraction or inspection starts on a Discover profile already at its top
- **THEN** stability is confirmed while the stable top content remains unchanged and extraction reads from the first card

#### Scenario: Quick reset cannot confirm top

- **WHEN** repeated quick top-reset gestures do not stabilize at the top
- **THEN** the run reports `profile_top_failed` without ranking or tapping action controls

#### Scenario: Overlay during quick reset aborts safely

- **WHEN** the limit prompt, composer, or send-confirmation overlay appears during quick top-reset scrolling
- **THEN** scrolling stops with that overlay state and no taps, keys, typed input, or sends are issued
