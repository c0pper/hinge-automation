# Spec Delta

## MODIFIED Requirements

### Requirement: Dashboard link targets the finished run
The summary notification SHALL link to `<dashboard-base>?run=<run_id>`, where `<run_id>` comes from the explicit run ID recorded for the finished run, and SHALL send the URL as both the ntfy `Click` header and a body line. When no run ID is available, the link SHALL target the dashboard base URL only.

#### Scenario: Direct run link in notification
- **WHEN** a finished run recorded an audit run ID such as `run-20261224-200000-000000`
- **THEN** the notification links to `https://hinge.lainchan.cc/?run=run-20261224-200000-000000` in the `Click` header and body

#### Scenario: Fallback to dashboard root
- **WHEN** the run summary has no recorded run ID
- **THEN** the notification links to `https://hinge.lainchan.cc/` without a `run` parameter
