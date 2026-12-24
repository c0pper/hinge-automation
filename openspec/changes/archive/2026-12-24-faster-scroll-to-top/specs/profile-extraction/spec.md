# Spec Delta

## ADDED Requirements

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
