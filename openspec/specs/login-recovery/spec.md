# login-recovery Specification

## Purpose

Recover the Dockerized Hinge automation when Hinge expires or revokes the
emulator session, by detecting login screens quickly, notifying the operator
through ntfy, and providing an interactive helper to sign back in.

## Requirements

### Requirement: Fast login-screen detection
While waiting for Discover after launching Hinge in the Dockerized emulator runner, the system SHALL inspect each fresh UI dump. If a known Hinge sign-in, phone, verification-code, new-device, or welcome screen is visible (and Discover controls are not), it SHALL stop waiting promptly, log `login_required` with the detected stage, save a `login-required-<timestamp>.png` screenshot under the timer artifacts directory, and exit with status `3`.

#### Scenario: Login screen detected promptly
- **WHEN** Hinge shows a known login or verification screen after launch
- **THEN** the runner logs `login_required` with the stage, saves the login-required screenshot, does not run `hinge_auto`, and exits `3` without waiting out the Discover timeout

#### Scenario: Discover screen is unaffected
- **WHEN** Hinge Discover controls are visible
- **THEN** login detection does not trigger and the normal Discover/run flow continues

#### Scenario: System ANR dialog is not login expiry
- **WHEN** an Android “isn’t responding” dialog overlays the screen
- **THEN** the runner keeps its existing Wait-tap handling and does not classify the dialog as `login_required`

#### Scenario: Screenshot failure still stops
- **WHEN** login is detected but saving the screenshot fails
- **THEN** the runner still logs `login_required`, does not run `hinge_auto`, and exits `3`

### Requirement: Login-required failure is fail-closed
A `login_required` stop SHALL occur before `hinge_auto` runs. It SHALL issue no likes, comments, skips, or other Hinge actions beyond dismissing an Android system ANR dialog, and SHALL leave the emulator/container cleanup path active.

#### Scenario: No outreach after login expiry
- **WHEN** the runner stops with `login_required`
- **THEN** `hinge_auto` is not invoked, no like or comment is sent, and the emulator container is removed

### Requirement: Authenticated ntfy notification
When login expiry is detected, the system SHALL send one authenticated notification to the configured ntfy endpoint (`ntfy://user:password@host[:port]/topic`, delivered as HTTPS with Basic auth). The notification SHALL include a generic title, the detected login stage, and host identification, and SHALL NOT include phone numbers, email addresses, verification codes, profile data, openers, the configured URL, or credentials.

#### Scenario: Notification sent for login expiry
- **WHEN** the runner detects `login_required` at a known stage and a valid ntfy URL is configured
- **THEN** it sends one authenticated HTTPS POST notification whose message includes that stage and no personal or credential data

#### Scenario: Normal run sends no login notification
- **WHEN** Discover becomes ready and the run proceeds normally
- **THEN** no ntfy notification is sent

#### Scenario: Notification configuration missing or invalid
- **WHEN** the ntfy URL is absent or invalid
- **THEN** the runner logs a sanitized configuration warning, sends nothing, and still exits `3`

#### Scenario: Notification delivery fails
- **WHEN** the ntfy request times out or fails
- **THEN** the runner logs a sanitized failure without the URL or password and still exits `3`

### Requirement: ntfy secret handling
The authenticated ntfy URL SHALL be supplied only through runtime configuration: a `HINGE_NTFY_URL` environment variable or the VM-local `~/.config/hinge-autoamation/ntfy.env` file (mode `600`) loaded by the systemd unit or manual runner. The credential SHALL NOT be committed to the repository, `config.json`, documentation examples, logs, or process command-line arguments.

#### Scenario: Secret loaded from VM file
- **WHEN** the scheduled service or manual runner starts without `HINGE_NTFY_URL` set and the VM-local ntfy environment file exists
- **THEN** the runner reads the URL from that file for notifications without echoing it

#### Scenario: Repository contains no credential
- **WHEN** the repository and documentation are inspected
- **THEN** they contain only placeholder examples and no real ntfy password or token

### Requirement: Interactive login helper lifecycle
An interactive login helper command SHALL start the Dockerized emulator from the same AVD volume, wait for boot/settle, apply the same GPS/cleanup behavior, and launch Hinge for sign-in. On success, abort, unexpected error, or interrupt, it SHALL stop the emulator and remove the container while preserving the AVD volume.

#### Scenario: Helper starts dedicated emulator session
- **WHEN** the operator invokes the login helper on the VM
- **THEN** it replaces any stale emulator container, boots the configured AVD volume, launches Hinge, and waits for a login or Discover screen

#### Scenario: Helper cleans up on exit
- **WHEN** the helper finishes, fails, or is interrupted
- **THEN** the emulator is shut down and the container is removed, with the refreshed session left in the AVD volume

#### Scenario: Already logged in
- **WHEN** the helper finds Hinge already showing Discover controls
- **THEN** it reports that no login is needed, exits `0`, and still cleans up the emulator

### Requirement: Guided phone login flow
The login helper SHALL guide the operator through the observed Hinge phone-login screens using terminal prompts for the phone number, SMS code, and new-device email code, and SHALL require confirmation before accepting the privacy consent screen. It SHALL verify the country selector shows Italy +39 before entering a number, abort with a clear message on unexpected screens or timeouts without tapping arbitrary controls, and SHALL NOT log or persist the phone number or verification codes.

#### Scenario: Complete phone re-login
- **WHEN** the operator supplies a valid Italian phone number and the requested SMS/email codes while Hinge presents the known login screens
- **THEN** the helper advances through the screens, confirms privacy consent, reaches Discover, reports success, and exits `0`

#### Scenario: Unsupported country screen
- **WHEN** the country selector does not show Italy +39 on the phone-entry screen
- **THEN** the helper stops with a clear message, exits non-zero, and cleans up without entering a number

#### Scenario: Unexpected screen or timeout
- **WHEN** Hinge shows an unrecognized screen or a stage does not advance within its timeout
- **THEN** the helper aborts with a clear message, exits non-zero, and does not tap arbitrary controls

#### Scenario: Input cancelled or sensitive prompt
- **WHEN** the operator cancels a prompt or finishes a login with sensitive inputs
- **THEN** the helper cleans up and does not write the phone number or verification codes to logs or files
