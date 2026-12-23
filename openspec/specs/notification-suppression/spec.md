# notification-suppression Specification

## Purpose

Temporarily enable Android Do Not Disturb around device automation runs so
notifications cannot disturb scrolling or screen classification, and restore
the phone's previous interruption filter afterward.

## Requirements

### Requirement: Enable Do Not Disturb for device runs
After preflight succeeds and before the first scroll or action, when Do Not
Disturb management is enabled, the system SHALL read and save the phone's
current interruption filter and set the phone to total-silence Do Not Disturb
(`none`). This applies to live runs, `--dry-run`, and `--inspect-profile`.

#### Scenario: Live run enables total silence before scrolling
- **WHEN** a live run passes preflight with Do Not Disturb management enabled
- **THEN** the system saves the current interruption filter and enables total-silence Do Not Disturb before the first scroll or action

#### Scenario: Dry-run enables total silence before scrolling
- **WHEN** a dry run passes preflight with Do Not Disturb management enabled
- **THEN** the system saves the current interruption filter and enables total-silence Do Not Disturb before the first scroll

#### Scenario: Inspection enables total silence before scrolling
- **WHEN** profile inspection passes preflight with Do Not Disturb management enabled
- **THEN** the system saves the current interruption filter and enables total-silence Do Not Disturb before the first scroll

#### Scenario: Preflight failure leaves Do Not Disturb untouched
- **WHEN** preflight fails because no device, wrong foreground app, or Discover controls are unavailable
- **THEN** the system issues no Do Not Disturb commands and exits with an error

### Requirement: Restore the prior interruption filter
When the tool changed the interruption filter for a run, it SHALL restore the
saved prior filter before exiting on every path, including normal stops,
classified failures, model failures, and unexpected exceptions. If the phone
was already in total-silence Do Not Disturb, the tool SHALL leave it enabled
without issuing a restore change.

#### Scenario: Normal completion restores prior filter
- **WHEN** a run changed Do Not Disturb during setup and finishes with a clean stop
- **THEN** the system restores the saved interruption filter before exiting

#### Scenario: Failure and exception paths restore prior filter
- **WHEN** a run stops on a classified failure or raised exception after changing Do Not Disturb
- **THEN** the system still restores the saved interruption filter before exiting

#### Scenario: Already-enabled Do Not Disturb is preserved
- **WHEN** the phone is already in total-silence Do Not Disturb before the run
- **THEN** the system leaves it in total-silence Do Not Disturb and performs no restore change

### Requirement: Configurable Do Not Disturb opt-out
The configuration SHALL accept an optional boolean `enable_dnd` with default
`true`. When `enable_dnd` is `false`, the system SHALL issue no Do Not Disturb
commands and otherwise behave unchanged. A non-boolean value SHALL fail config
validation before touching the device.

#### Scenario: Opt-out skips Do Not Disturb commands
- **WHEN** `enable_dnd` is `false` and a run starts
- **THEN** the system reads and changes no Do Not Disturb state

#### Scenario: Default enables Do Not Disturb
- **WHEN** `enable_dnd` is omitted from the configuration
- **THEN** the system treats Do Not Disturb management as enabled

#### Scenario: Invalid opt-out value is rejected
- **WHEN** `enable_dnd` is not a boolean
- **THEN** config validation fails before any device interaction

### Requirement: Fail before acting when Do Not Disturb cannot be enabled
If the current interruption filter cannot be read, is an unsupported value, or
total-silence Do Not Disturb cannot be enabled, the system SHALL report a clear
error and exit non-zero without issuing any scroll or Hinge action.

#### Scenario: Read or set failure stops before scrolling
- **WHEN** reading the current interruption filter or enabling Do Not Disturb fails after preflight
- **THEN** the system reports an error, exits non-zero, and performs no scroll, tap, key, or text input

#### Scenario: Unsupported interruption filter stops before scrolling
- **WHEN** the phone reports an interruption filter value the tool cannot map to a supported Do Not Disturb mode
- **THEN** the system reports an error, exits non-zero, and changes no Do Not Disturb state

### Requirement: Report restore failures
If restoring the saved interruption filter fails, the system SHALL report the
failure to stderr and exit non-zero so the user knows the phone may still be in
Do Not Disturb.

#### Scenario: Restore command fails
- **WHEN** the run ends and restoring the saved interruption filter fails
- **THEN** the system prints a restore failure error to stderr and exits non-zero
