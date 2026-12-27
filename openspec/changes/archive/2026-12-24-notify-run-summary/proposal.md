# Proposal

## Why

Scheduled Hinge runs currently notify the operator only when the Hinge login
has expired. Once a run finishes, the operator has to inspect logs or open the
dashboard manually to learn how many likes were sent, why the run stopped, or
whether it failed. An end-of-run ntfy notification with a sanitized summary and
a direct dashboard link makes each run's outcome visible immediately without
changing the run itself.

## What Changes

- Send one best-effort authenticated ntfy notification after every live run
  that returns a stop reason, covering both clean stops
  (`max_likes_reached`, `limit_reached`) and classified failure stops
  (`unknown_screen`, `qualification_failed`, `like_flow_failed`, etc.).
- Do not send summary notifications for `--dry-run`, `--inspect-profile`,
  preflight failures, uncaught exceptions, login expiry (which keeps its
  existing login notification), or the startup limit-prompt no-op.
- Include only sanitized run data: stop reason, profiles seen, qualified,
  skipped, likes sent, host, and a dashboard link. Never include profile names,
  openers, phone numbers, verification codes, the ntfy URL, or credentials.
- Give clean and failure outcomes distinct notification titles, priorities,
  and tags.
- Link to the specific run at `http://192.168.1.4:5535/?run=<run_id>` using
  ntfy's `Click` header and a body line, falling back to the dashboard root
  when no run ID is available. Allow overriding the base URL with
  `HINGE_DASHBOARD_URL` (environment or the existing mode-600 ntfy env file).
- Teach the dashboard SPA to read `?run=<run_id>` on load, select that run,
  keep the URL in sync with the selected run, and preserve `?redact=`. Unknown
  run IDs use the existing "Unable to load run" state. Rebuild `web/dist`.
- Treat summary configuration and delivery failures as sanitized warnings that
  do not alter the run's exit code.

## Capabilities

### New Capabilities

- `run-summary-notification`: Sanitized end-of-run ntfy notifications for live
  runs and direct dashboard links to the finished run, including delivery
  failure isolation and dashboard deep-link behavior.

### Modified Capabilities

None.

## Impact

- `hinge_auto/ntfy.py`: summary message builder, dashboard link/`Click` header,
  optional dashboard base URL, and a generic best-effort send path alongside
  the existing login-required notifier.
- `hinge_auto/cli.py`: send the summary after a live `runner.run` returns a
  `RunResult`; keep existing exit codes and output unchanged.
- `web/src/App.jsx` and rebuilt `web/dist/assets/*`: `?run=<run_id>` deep-link
  handling and URL synchronization.
- `README.md`: end-of-run notification behavior, dashboard URL default and
  override, and the updated test count/validation notes.
- Tests in `tests/test_ntfy.py` and `tests/test_cli.py`: message/header/link
  construction, privacy sanitization, clean and failure stop notifications,
  no-notification paths (dry-run, inspect, preflight, login), and delivery or
  configuration failures not changing exit codes.
- No new runtime dependencies, no change to `config.json`, no change to the
  audit log schema or run loop, and no change to the existing login-expiry
  notification path.
