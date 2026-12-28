# discover-outreach Specification

## Purpose

Automate a single Hinge Discover run: qualify profiles by Italian text signals, send one like with a rotating opener comment per qualifying profile, and stop cleanly at the free-like or subscription boundary.

## Requirements

### Requirement: Skip non-qualifying profiles
For a profile that is not qualified or is rejected by the compatibility gate, the system SHALL advance past it without sending a like or comment and continue with the next profile.

#### Scenario: Non-qualifying profile is skipped
- **WHEN** the current Discover profile is not qualified
- **THEN** the system sends nothing to that profile and moves to the next profile

#### Scenario: Compatibility-rejected profile is skipped
- **WHEN** the current Discover profile passes location qualification but the compatibility gate rejects it
- **THEN** the system sends nothing to that profile and moves to the next profile

### Requirement: Like-with-comment delivery
For each qualified profile, the system SHALL open the like flow from Discover, enter exactly one generated opener as the comment, submit it, and confirm that the app advanced to another profile before counting the like as sent.

#### Scenario: Qualified profile receives like with comment
- **WHEN** the current Discover profile is qualified
- **THEN** the system submits one like containing the generated opener and advances to the next profile

#### Scenario: Unconfirmed send is not counted
- **WHEN** the app does not advance to a new profile after submitting the like
- **THEN** the like is not counted as sent and the run stops with an error

#### Scenario: Inline photo-prompt composer is scrolled into view
- **WHEN** tapping a prompt's like control opens the inline comment composer below the fold with its input or send control clipped or absent from the visible accessibility tree
- **THEN** the runner scrolls the profile content in the safe central zone until the comment input and send control are visible and tappable before typing the opener and submitting the like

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

### Requirement: Optional run cap
The system SHALL continue a live run until the free-like or subscription boundary by default, with no artificial like cap. A non-negative integer cap MAY be set via `config.max_likes` or `--max N`. When a configured cap is reached, the system SHALL stop after that many sent likes, before processing another profile, and report `max_likes_reached`.

#### Scenario: No cap configured continues to limit
- **WHEN** `max_likes` is `null` or omitted and no `--max` override is supplied
- **THEN** the system keeps processing profiles and sends likes until the free-like or subscription boundary stops the run

#### Scenario: Cap reached
- **WHEN** a cap is configured or `--max` is supplied and the number of sent likes equals the configured maximum
- **THEN** the system stops before processing another profile and reports the cap as the stop reason

#### Scenario: Explicit cap overrides no-cap config
- **WHEN** `config.max_likes` is `null` and `--max N` is supplied
- **THEN** the system stops after N sent likes and reports `max_likes_reached`

#### Scenario: Zero cap stops before any profile
- **WHEN** the effective cap is `0`
- **THEN** the system stops before processing any profile and reports `max_likes_reached`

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
At the end of every run, the system SHALL report the number of profiles seen, qualified, skipped, and likes sent, the stop reason, and the path of any saved screenshot. For a live run that persisted audit records, the summary SHALL also report the run ID and the artifact database location.

#### Scenario: Summary after limit stop
- **WHEN** a run stops at the out-of-likes boundary
- **THEN** it prints counts for seen, qualified, skipped, and sent likes, the stop reason, the screenshot path, and for a live run with persisted audit records the run ID and artifact database location

#### Scenario: Dry run summary has no run ID
- **WHEN** a dry run finishes without persisting audit records
- **THEN** the summary omits the run ID and audit database details

### Requirement: Live-run audit log
Every live run that passes preflight SHALL persist its profile and run audit records in the canonical artifact database under `artifacts_dir` with a unique run ID, without creating a new `run-*.jsonl` log file. Dry-run and profile-inspection modes SHALL NOT write audit records. Temporary photo-prompt screenshot paths SHALL NOT be recorded in audit records.

#### Scenario: Live run writes an audit log
- **WHEN** a live run starts processing profiles after preflight
- **THEN** its profile and run records are stored in the artifact database under `artifacts_dir` with a unique run ID and no new `run-*.jsonl` file is created

#### Scenario: Dry-run writes no audit log
- **WHEN** the system runs in dry-run mode
- **THEN** it writes no audit run or profile records to the artifact database

#### Scenario: Inspection writes no audit log
- **WHEN** the system runs in profile-inspection mode
- **THEN** it writes no audit run or profile records to the artifact database

#### Scenario: Temporary screenshot paths are omitted
- **WHEN** a profile with a photo prompt is processed and recorded
- **THEN** its audit record contains no temporary photo-prompt screenshot paths

### Requirement: Profile audit record contents
Each profile audit record SHALL include its sequence number, profile name, vitals, all extracted non-video profile prompts, qualification fields (source, verdict, cues, evidence, reason), compatibility fields when reached (source, verdict, evidence, reason), extraction completeness, selected prompt, ranking order and reason, generated opener, and status. The recording of extracted profile prompts SHALL happen for every profile regardless of compatibility verdict or later outcome, with each prompt recording kind, topic, answer when present, and options when present, and SHALL NOT include temporary photo-prompt screenshot paths. The selected prompt SHALL record kind, topic, answer, options, or validated photo description. Ranking order entries SHALL record candidate id, kind, and topic.

#### Scenario: Sent profile records all reached fields
- **WHEN** a qualified profile receives a confirmed like
- **THEN** its audit record contains the profile name and vitals, all extracted profile prompts, qualification fields, compatibility fields, extraction completeness, selected prompt, ranking order and reason, generated opener, and status `sent`

#### Scenario: Skipped profile records only reached fields
- **WHEN** a profile is not qualified and is skipped
- **THEN** its audit record contains the sequence number, profile name, vitals, all extracted profile prompts, extraction completeness, qualification fields, and status `skipped`, without selected prompt, ranking, or opener fields

#### Scenario: Compatibility-skipped profile records compatibility decision
- **WHEN** a profile is skipped by the compatibility gate
- **THEN** its audit record contains the sequence number, profile name, vitals, all extracted profile prompts with answers/options, qualification fields, compatibility source/verdict/evidence/reason, extraction completeness, and status `skipped`, without selected prompt, ranking, or opener fields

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

#### Scenario: Compatibility failure leaves verdict null and continues
- **WHEN** compatibility evaluation fails and the run continues to ranking and a terminal outcome
- **THEN** the profile's audit record contains profile, qualification, and extraction fields with `compatibility` null and status equal to the terminal outcome, such as `sent`

#### Scenario: Unconfirmed send is not logged as sent
- **WHEN** an opener is generated and typed but the like is not confirmed and the run stops with `unconfirmed_send`
- **THEN** the profile's audit record contains the selected prompt and generated opener with status `unconfirmed_send`

### Requirement: Run audit record
For every logged live run that reaches a stop condition, the system SHALL persist a final run audit record containing the run ID, profiles seen, qualified, skipped, likes sent, stop reason, and stop screenshot path. A run that stops before processing any profile SHALL still persist the run record.

#### Scenario: Finished run records counts and paths
- **WHEN** a logged live run stops at the like cap after sending likes
- **THEN** its stored run audit record contains the final counts, stop reason `max_likes_reached`, the stop screenshot path, and the run ID

#### Scenario: Early stop before any profile writes run record
- **WHEN** a logged live run stops at the limit prompt before processing any profile
- **THEN** its stored run audit record has zero profile and like counts, stop reason `limit_reached`, the stop screenshot path, and the run ID

### Requirement: Audit logging is best effort
Audit record persistence to the artifact database SHALL be best effort. If the database cannot be opened, initialized, or written, the system SHALL continue the run without raising, altering device actions, changing the stop reason, or changing like counts. The system MAY emit one warning to stderr when persistence fails.

#### Scenario: Unwritable log does not alter the run
- **WHEN** the artifact database location cannot be opened or written during a live run
- **THEN** the run still processes profiles, sends likes, and reports its normal stop reason and counts, and at most one warning is emitted

### Requirement: Profile audit thumbnail reference

When a thumbnail was saved for a processed profile, the profile audit record
SHALL include an optional `photo` path relative to `artifacts_dir`; records
with no saved thumbnail SHALL omit the field. Existing audit record fields
SHALL remain unchanged.

#### Scenario: Saved profile thumbnail is referenced

- **WHEN** a thumbnail was saved for a processed profile
- **THEN** its audit record contains the `photo` path relative to `artifacts_dir` and no absolute or temporary path

#### Scenario: Missing thumbnail reference is omitted

- **WHEN** no thumbnail was saved for a processed profile because no photo card was found or thumbnail capture failed
- **THEN** the audit record still records the profile's terminal outcome and omits the `photo` field

### Requirement: Rose activity in run audit records
Each live run's final audit record SHALL include rose-phase summary fields: `roses_sent`, `rose_status` (`not_attempted`, `unavailable`, `no_candidates`, `selection_failed`, `sent`, or `failed`), `rose_remaining` when observed, and scanned/eligible standout counts. Legacy records without these fields SHALL be treated as `not_attempted` with zero counts.

#### Scenario: Run record captures rose sent
- **WHEN** a live run scans Standouts with one available rose, selects a candidate, and confirms the rose send
- **THEN** its final run audit record reports `roses_sent` equal to 1, `rose_status` equal to `sent`, the observed remaining rose count, and scanned/eligible candidate counts

#### Scenario: Run record captures unavailable rose
- **WHEN** the rose phase opens Standouts and observes no positive remaining rose count
- **THEN** its final run audit record reports `roses_sent` equal to 0 and `rose_status` equal to `unavailable`

#### Scenario: Run record captures skipped or failed rose phase
- **WHEN** no qualified standout candidate is available, model selection fails, or the run stops after selection before a confirmed rose send
- **THEN** its final run audit record reports `roses_sent` equal to 0 and the matching `rose_status` of `no_candidates`, `selection_failed`, or `failed`

#### Scenario: Legacy run without rose fields
- **WHEN** an existing audit record has no rose-phase fields
- **THEN** reads treat it as `roses_sent` 0 and `rose_status` `not_attempted` without error

### Requirement: Terminal standout rose profile record
When the rose phase selects a standout profile, the run SHALL persist exactly one terminal rose profile record keyed to the run, written once at `sent` or the applicable run stop reason. The record SHALL include the standout name, card index, extraction summary, vitals, prompts, qualification, compatibility selection result, ranking, selected prompt, opener, and status.

#### Scenario: Sent standout rose record includes reached fields
- **WHEN** the selected standout receives a confirmed rose
- **THEN** its rose profile record contains the extracted profile, qualification, compatibility selection order/evidence/reason/candidate count, ranking order/reason, selected prompt, opener, card index, and status `sent`

#### Scenario: Failed standout rose record uses stop reason
- **WHEN** the selected standout is opened and the run stops before a confirmed rose send, such as `ranking_failed`, `opener_generation_failed`, `like_target_not_found`, `unconfirmed_send`, `like_flow_failed`, or `standout_target_not_found`
- **THEN** its rose profile record contains the fields reached before the stop and status equal to that stop reason

#### Scenario: No selected standout writes no rose profile record
- **WHEN** the rose phase is disabled, unavailable, has no eligible candidate, or fails selection before a standout is selected
- **THEN** no rose profile record is written for that run and only the run-level rose fields are recorded

### Requirement: Rose audit writes are best effort
Persisting the run rose summary or rose profile record SHALL be best-effort and SHALL NOT alter device actions, counts, stop reasons, or exit codes when the write fails.

#### Scenario: Rose audit write failure is isolated
- **WHEN** persisting the run rose summary or rose profile record fails
- **THEN** the live run continues with unchanged taps, sends, rose/like counts, stop reason, and exit code
