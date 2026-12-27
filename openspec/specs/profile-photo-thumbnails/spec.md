# profile-photo-thumbnails Specification

## Purpose

Save one cheap representative thumbnail per processed profile during live runs and show it on the local stats dashboard so runs can be reviewed visually without model calls or new runtime dependencies.

## Requirements

### Requirement: Top-card photo selection

During live-run profile extraction, the system SHALL select the representative photo as the first top-down profile photo card labelled `"<Name>'s photo"`, excluding `"<Name>'s video"` cards and requiring no face detection, person classification, or model call.

#### Scenario: Top photo card is selected

- **WHEN** a profile's top media card is exposed as `"Mariana's photo"` with screen bounds
- **THEN** those card bounds are selected for the profile thumbnail

#### Scenario: Video card is ignored

- **WHEN** the first media card is `"Mariana's video"` and a later card is `"Mariana's photo"`
- **THEN** the photo card is selected rather than the video card

#### Scenario: Photo prompt image counts as a photo card

- **WHEN** the first `"<Name>'s photo"` card is attached to a `Photo prompt:` heading
- **THEN** that photo card is selected using its image bounds

#### Scenario: Profile has no photo card

- **WHEN** extraction finds no `"<Name>'s photo"` card
- **THEN** no thumbnail is saved and the profile is processed normally

### Requirement: Thumbnail capture and storage

For each selected profile photo card in a live run, the system SHALL capture a screenshot, crop the full photo card bounds including the Hinge like-heart overlay, downscale it to a square PNG no larger than 256×256 pixels without external runtime dependencies, and write it best-effort to `<artifacts_dir>/profile-photos/<run-id>/<sequence>.png`.

#### Scenario: Full card including overlay is saved

- **WHEN** the selected photo card bounds include the circular like-heart overlay in the bottom-right corner
- **THEN** the saved thumbnail contains the full card crop including that overlay

#### Scenario: One thumbnail per processed profile

- **WHEN** profile sequence 2 is processed during live run `run-20261224-120000-000000`
- **THEN** its thumbnail is written as `profile-photos/run-20261224-120000-000000/2.png` under `artifacts_dir`

#### Scenario: Read-only modes persist no thumbnail

- **WHEN** the system runs `--dry-run` or `--inspect-profile`
- **THEN** no profile thumbnail file or photo directory is written

#### Scenario: Thumbnails stay inside artifacts

- **WHEN** a thumbnail is written
- **THEN** the file is located under the configured `artifacts_dir` and outside the tracked repository tree

### Requirement: Thumbnail reference and API serving

The dashboard SHALL serve a thumbnail referenced by a profile audit record only through a resolved path that stays inside `artifacts_dir` and exists as a file, and SHALL omit the photo reference from the run detail response when the recorded file is absent or invalid.

#### Scenario: Recorded thumbnail is served

- **WHEN** a run detail profile record references an existing `profile-photos/<run-id>/<sequence>.png`
- **THEN** the dashboard API returns that image for the profile and includes its photo URL in the run detail response

#### Scenario: Missing thumbnail is omitted without error

- **WHEN** a profile record references a photo file that has been deleted or is missing
- **THEN** the run detail still loads, omits the photo reference, and the image route returns not found

#### Scenario: Unsafe photo path is rejected

- **WHEN** a profile record contains an absolute path or a path escaping `artifacts_dir` such as `../../secrets.png`
- **THEN** the dashboard refuses to serve it and returns not found

#### Scenario: Older records remain compatible

- **WHEN** a run log was written before thumbnails existed and has no `photo` field
- **THEN** the dashboard loads it and reports no photo for those profiles

### Requirement: Dashboard profile thumbnail display

The run detail view SHALL render a small square thumbnail next to each profile's sequence and name when a photo URL is available, and display a neutral placeholder or no image where no thumbnail is available, without breaking profile layout.

#### Scenario: Profile thumbnail renders

- **WHEN** run detail contains a profile with a photo URL
- **THEN** its profile card shows the square thumbnail alongside the profile identity and status

#### Scenario: Profile without thumbnail renders cleanly

- **WHEN** run detail contains a profile without a photo URL
- **THEN** its profile card renders without a broken image or layout shift

### Requirement: Redaction hides profile thumbnails

When run-detail redaction is requested or the dashboard redaction mode is active, the system SHALL omit the profile `photo` reference from the redacted run detail response and SHALL NOT display or request profile thumbnails in the redacted view.

#### Scenario: Redacted API omits photo reference

- **WHEN** `/api/runs/<run-id>?redact=true` returns a profile whose audit record has a photo field
- **THEN** the response profile has no photo reference or photo URL

#### Scenario: Redacted dashboard hides thumbnails

- **WHEN** the operator enables redaction mode in the dashboard
- **THEN** profile cards hide thumbnails instead of loading the saved images

### Requirement: Best-effort thumbnail capture

Thumbnail selection, screenshot capture, cropping, encoding, and file writes SHALL be best effort. Any thumbnail failure SHALL NOT stop the run, change device actions, counts, stop reason, terminal status, or prevent the profile and run audit records from being written; the system MAY emit a warning to stderr.

#### Scenario: Crop or write failure leaves run outcome unchanged

- **WHEN** cropping or writing the thumbnail fails while processing a profile
- **THEN** the run continues with the same actions, outcomes, counts, stop reason, and audit records as if thumbnails were disabled, and the profile record omits the photo field

#### Scenario: Screenshot failure leaves run outcome unchanged

- **WHEN** the screenshot for the selected photo card cannot be captured
- **THEN** the profile is still processed, ranked, acted on, and logged normally without a photo reference
