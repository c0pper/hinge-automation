# run-summary-notification Specification

## Purpose

Send sanitized end-of-run ntfy notifications for every live Hinge run with a
summary of its outcome and a direct link to that run in the stats dashboard.

## Requirements

### Requirement: Summary notification for every live run stop
After a live run returns a result with any stop reason, the system SHALL send
one authenticated ntfy summary notification, covering both clean stops and
classified failure stops.

#### Scenario: Clean stop sends a summary
- **WHEN** a live run stops with `max_likes_reached` or `limit_reached`
- **THEN** the CLI sends one summary notification for that run

#### Scenario: Classified failure stop sends a summary
- **WHEN** a live run stops with a classified failure such as `unknown_screen`, `qualification_failed`, `ranking_failed`, `opener_generation_failed`, or `like_flow_failed`
- **THEN** the CLI sends one summary notification including that stop reason

### Requirement: Non-run and pre-run paths send no summary
The system SHALL NOT send a summary notification for dry runs, profile inspection, preflight failures, uncaught exceptions, login expiry, or the startup limit-prompt no-op.

#### Scenario: Dry run and inspection send nothing
- **WHEN** the CLI runs in `--dry-run` or `--inspect-profile` mode
- **THEN** no summary notification is sent

#### Scenario: Preflight failure or uncaught exception sends nothing
- **WHEN** a live run fails during preflight or raises an unexpected exception before returning a result
- **THEN** no summary notification is sent

#### Scenario: Login expiry keeps only its existing notification
- **WHEN** the scheduled runner stops before `hinge_auto` with `login_required`
- **THEN** only the existing login-required notification is sent

#### Scenario: Startup limit prompt sends nothing
- **WHEN** the scheduled runner exits immediately because a limit prompt is already visible at startup
- **THEN** no summary notification is sent

### Requirement: Summary content and privacy
The summary notification SHALL include the host name, stop reason, profiles seen, qualified count, skipped count, likes sent, and dashboard link. When compatibility model evaluation failed during the run, the body SHALL also include the sanitized failure categories (`timeout`, `service unavailable`, `invalid response`, or `error`) with counts; unknown or unsafe failure values SHALL be reduced to `error`. It MUST NOT include profile names, openers, phone numbers, email addresses, verification codes, the configured ntfy URL, credentials, or raw exception text.

#### Scenario: Summary reports run counts and stop reason
- **WHEN** a run with profiles seen, qualified, skipped, and likes sent finishes with a stop reason
- **THEN** its notification body contains the host, all four counts, the stop reason, and the dashboard link

#### Scenario: Summary reports compatibility failures
- **WHEN** a run continued past one or more compatibility model failures
- **THEN** its notification body contains a `Compatibility failure` or `Compatibility failures` line naming only the sanitized failure categories and counts

#### Scenario: Personal and secret data are excluded
- **WHEN** a run processed named profiles with generated openers and ntfy credentials are configured
- **THEN** the notification body, title, and headers contain none of those names, openers, the ntfy URL, or credentials

### Requirement: Outcome-specific presentation
Clean stops and classified failure stops SHALL be distinguishable by notification title, priority, and tags.

#### Scenario: Clean stop presentation
- **WHEN** a live run ends with a clean stop reason
- **THEN** the notification uses the clean-completion title, normal priority, and success-oriented tags

#### Scenario: Failure stop presentation
- **WHEN** a live run ends with a classified failure stop reason
- **THEN** the notification uses a failure title naming the stop reason, high priority, and warning tags

### Requirement: Dashboard link targets the finished run
The summary notification SHALL link to `<dashboard-base>?run=<run_id>`, where `<run_id>` comes from the explicit run ID recorded for the finished run, and SHALL send the URL as both the ntfy `Click` header and a body line. When no run ID is available, the link SHALL target the dashboard base URL only.

#### Scenario: Direct run link in notification
- **WHEN** a finished run recorded an audit run ID such as `run-20261224-200000-000000`
- **THEN** the notification links to `https://hinge.lainchan.cc/?run=run-20261224-200000-000000` in the `Click` header and body

#### Scenario: Fallback to dashboard root
- **WHEN** the run summary has no recorded run ID
- **THEN** the notification links to `https://hinge.lainchan.cc/` without a `run` parameter

### Requirement: Configurable dashboard base URL
The dashboard link base SHALL default to `https://hinge.lainchan.cc/` and SHALL be overridable with `HINGE_DASHBOARD_URL`, read from the environment or the existing mode-600 ntfy env file. The environment variable SHALL take precedence over the file.

#### Scenario: Default base URL
- **WHEN** no dashboard URL override is configured
- **THEN** notifications link to `https://hinge.lainchan.cc/`

#### Scenario: Environment override
- **WHEN** `HINGE_DASHBOARD_URL` is set in the environment and the env file has a different value
- **THEN** the environment value is used and the run parameter is appended to it

#### Scenario: Env file override
- **WHEN** `HINGE_DASHBOARD_URL` is unset in the environment and the mode-600 ntfy env file sets it
- **THEN** the file value is used for the notification link

### Requirement: Best-effort delivery and error isolation
Missing or invalid ntfy configuration and notification delivery failures SHALL be logged as sanitized warnings and SHALL NOT change the run exit code or suppress the normal CLI summary output.

#### Scenario: Missing or invalid ntfy configuration
- **WHEN** a live run finishes but the ntfy URL is absent or invalid
- **THEN** the CLI logs a sanitized warning without the URL or password and exits with the same code as before

#### Scenario: Delivery failure
- **WHEN** the summary ntfy request times out or fails
- **THEN** the CLI logs a sanitized delivery warning and exits with the same code as before

#### Scenario: Normal summary still printed
- **WHEN** summary notification delivery fails
- **THEN** the CLI still prints the run summary to stdout

### Requirement: Dashboard deep link selects the run
The dashboard frontend SHALL read the `run` query parameter on load and select that run, SHALL keep the URL's `run` parameter in sync with run selection, and SHALL preserve the `redact` query parameter. Unknown run IDs SHALL use the existing error state and back navigation.

#### Scenario: Opening a run deep link
- **WHEN** the browser opens `http://192.168.1.4:5535/?run=run-20261224-200000-000000`
- **THEN** the dashboard loads and shows that run's detail view

#### Scenario: Selection updates the URL
- **WHEN** the user selects a run from the overview or returns to the overview
- **THEN** the `run` query parameter is added or removed accordingly while `redact` is preserved

#### Scenario: Unknown run ID
- **WHEN** the URL references a run ID that does not exist
- **THEN** the dashboard shows the existing unable-to-load-run error with a working back-to-overview action
