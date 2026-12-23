# discover-outreach Specification

## Purpose

Automate a single Hinge Discover run: qualify profiles by Italian text signals, send one like with a rotating opener comment per qualifying profile, and stop cleanly at the free-like or subscription boundary.

## Requirements

### Requirement: Skip non-qualifying profiles
For a profile that is not qualified, the system SHALL advance past it without sending a like or comment and continue with the next profile.

#### Scenario: Non-qualifying profile is skipped
- **WHEN** the current Discover profile is not qualified
- **THEN** the system sends nothing to that profile and moves to the next profile

### Requirement: Like-with-comment delivery
For each qualified profile, the system SHALL open the like flow from Discover, enter exactly one generated opener as the comment, submit it, and confirm that the app advanced to another profile before counting the like as sent.

#### Scenario: Qualified profile receives like with comment
- **WHEN** the current Discover profile is qualified
- **THEN** the system submits one like containing the generated opener and advances to the next profile

#### Scenario: Unconfirmed send is not counted
- **WHEN** the app does not advance to a new profile after submitting the like
- **THEN** the like is not counted as sent and the run stops with an error

### Requirement: Stop at free-like or subscription boundary
The system SHALL check for the out-of-likes or subscription prompt before acting on a profile and SHALL stop the run when that state is visible, without sending another like.

#### Scenario: Out-of-likes prompt ends run
- **WHEN** Discover shows an out-of-likes or subscription prompt
- **THEN** the system stops, sends nothing further, and reports that the limit was reached

### Requirement: Stop on unexpected screen
When the expected Discover profile content or controls are missing, or an unrecognized dialog appears, the system SHALL stop without tapping arbitrary elements and save a screenshot of the screen.

#### Scenario: Unknown dialog aborts run
- **WHEN** the screen shows content that is neither a Discover profile, a known sending step, nor the limit prompt
- **THEN** the system stops, saves a screenshot, and reports the screen

### Requirement: Preflight check
Before interacting with the app, the system SHALL confirm that exactly one online adb device is available and that Hinge is in the foreground on Discover; otherwise it SHALL exit without tapping.

#### Scenario: No device connected
- **WHEN** no online adb device is available
- **THEN** the system exits with an error and performs no device actions

#### Scenario: Hinge not on Discover
- **WHEN** Hinge is not the foreground app or Discover controls are not visible
- **THEN** the system exits with an error and performs no taps

### Requirement: Configurable run cap
The system SHALL stop after sending a configured maximum number of likes in a run, if that cap is reached before the free-like boundary.

#### Scenario: Cap reached
- **WHEN** the number of sent likes equals the configured maximum
- **THEN** the system stops before processing another profile and reports the cap as the stop reason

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

### Requirement: Run summary
At the end of every run, the system SHALL report the number of profiles seen, qualified, skipped, and likes sent, the stop reason, and the path of any saved screenshot.

#### Scenario: Summary after limit stop
- **WHEN** a run stops at the out-of-likes boundary
- **THEN** it prints counts for seen, qualified, skipped, and sent likes, the stop reason, and the screenshot path
