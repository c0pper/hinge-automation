# opener-replay Specification

## Purpose

Provide a local read-only offline replay that compares fresh challenger openers against previously sent openers on stored profiles, producing blind pairs for manual single-choice review without device actions or source database changes.

## Requirements

### Requirement: Read-only local replay command
The system SHALL provide a local offline replay command that reads a caller-supplied SQLite artifact database snapshot in read-only mode and writes review artifacts only to an output directory under the configured artifacts area. It SHALL NOT open adb, perform device input, send likes, or modify the source snapshot, live audit records, or model cache.

#### Scenario: Replay uses only the supplied snapshot
- **WHEN** the operator runs the offline replay command with a local SQLite snapshot path
- **THEN** the command reads profile records from that snapshot without contacting a device or the VM and leaves the source snapshot and model cache unchanged

#### Scenario: Replay writes only local review artifacts
- **WHEN** offline replay completes
- **THEN** it writes review files only under a local output directory and no run, profile, or cache records are added to the source database

### Requirement: Latest complete sent profile selection
Offline replay SHALL select up to seven newest eligible confirmed-sent profile records by default, ordered by run start time then sequence descending. An eligible record SHALL have status `sent`, a non-empty recorded opener, non-empty prompts, and a selected prompt resolvable from those prompts.

#### Scenario: Latest complete sent profiles selected
- **WHEN** the snapshot contains more than seven eligible sent profiles plus incomplete and skipped records
- **THEN** replay selects the seven newest eligible sent profiles and excludes the incomplete, skipped, and older records

#### Scenario: Fewer than requested eligible profiles
- **WHEN** fewer than seven eligible sent profiles exist in the snapshot
- **THEN** replay selects all available eligible profiles and reports the shortfall

### Requirement: Empty eligible profile set fails early
When no eligible confirmed-sent profile record exists in the snapshot, offline replay SHALL fail with a clear error before making any opener model call and SHALL write no missing-record review pairs.

#### Scenario: No eligible sent profiles
- **WHEN** the snapshot has no complete confirmed-sent profile records
- **THEN** replay exits with an error before calling the opener model and writes no review pair for missing records

### Requirement: Challenger generation from recorded context
For each selected profile, offline replay SHALL generate one fresh challenger opener from the recorded profile context, selected prompt, photo description when applicable, ranking reason, and current configured sender hooks and opener examples under the updated opener policy, using the configured model and timeout.

#### Scenario: Challenger sees full recorded context
- **WHEN** replay generates a challenger opener for a selected profile
- **THEN** the writer receives the recorded vitals, all prompts with the selected prompt marked, selected prompt details, photo description when present, ranking reason, sender persona including hooks, and opener examples

### Requirement: Replay isolation from history and cache
Offline replay SHALL validate each challenger response with existing opener validation rules and SHALL NOT include the historical sent opener as model input or use or write the production model cache. On invalid or overlong challenger output, replay SHALL fail with a clear error and fabricate no substitute opener.

#### Scenario: Historical opener is withheld from the writer
- **WHEN** replay generates a challenger opener for a profile with a historical sent opener
- **THEN** the historical opener is not included in the model request and is only used later in the blind review pair

#### Scenario: Challenger response validation failure
- **WHEN** the model returns an invalid or overlong challenger opener for a selected profile
- **THEN** replay fails with a clear error and does not fabricate or substitute an opener

### Requirement: Blind pair output
Offline replay SHALL write a review sheet containing profile context and one pair per profile with the historical sent opener and challenger opener randomly assigned neutral labels A and B. Each pair SHALL provide one forced-choice pick and optional one-line reason without indicating which opener is historical or challenger. Replay SHALL NOT compute a win threshold or automatically promote the challenger.

#### Scenario: Each pair is blind and randomized
- **WHEN** replay writes review pairs for the selected profiles
- **THEN** each pair shows neutral labels A and B with the historical and challenger openers in randomly assigned order and no indication of which is historical

#### Scenario: Review result is manual and threshold-free
- **WHEN** the operator reviews all pairs
- **THEN** the review sheet records one forced choice per pair with an optional reason and no automatic threshold, winner, or promotion decision is produced

### Requirement: Separate answer key
Offline replay SHALL write a separate answer key recording each pair's side assignment, source run and sequence identifiers, and both opener texts so the blind review mapping is verifiable after choices are recorded.

#### Scenario: Answer key records the hidden mapping
- **WHEN** replay completes the review sheet
- **THEN** a separate answer key contains each pair's side assignment, source run and sequence identifiers, and historical and challenger opener text

### Requirement: Hook overlap diagnostic
Offline replay SHALL compute a contiguous-token hook overlap score for each challenger opener against configured sender hooks, flag near-verbatim reuse above a fixed threshold, and include per-pair flags plus a flagged count in the answer key only, never in the blind review sheet.

#### Scenario: Pasted hook is flagged
- **WHEN** a challenger opener copies a hook verbatim or near-verbatim above the threshold
- **THEN** the answer key marks the pair flagged and increments the summary hook-copy flag count

#### Scenario: Rewritten hook is not flagged
- **WHEN** a challenger opener rewrites the hook fact without contiguous near-verbatim reuse
- **THEN** the answer key does not flag that pair
