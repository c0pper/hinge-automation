# Tasks

## 1. ntfy summary notification core

- [x] 1.1 Refactor `hinge_auto/ntfy.py` around a shared authenticated POST sender and payload headers while keeping existing login-stage parsing, message, and delivery behavior unchanged; verify `python3 -m unittest tests.test_ntfy` passes.
- [x] 1.2 Add dashboard URL resolution (`http://192.168.1.4:5535/` default, `HINGE_DASHBOARD_URL` environment then mode-600 ntfy env file override, HTTP/HTTPS validation, sanitized fallback) and run-ID/link construction from the audit log filename with root fallback; verify new unit tests cover defaults, precedence, invalid overrides, encoded run links, and fallback.
- [x] 1.3 Add summary message construction with clean/failure titles, priorities, tags, sanitized counts/stop reason/host, `Dashboard:` body line, and `Click` header; verify tests assert clean and failure content and that profile names, openers, ntfy URL, and credentials never appear.
- [x] 1.4 Add a best-effort summary send entry point that logs sanitized configuration/delivery warnings and returns without raising; verify tests cover missing/invalid URL, HTTP error, timeout, and network error without secret leakage.

## 2. CLI integration

- [x] 2.1 Invoke the summary notification in `hinge_auto/cli.py` after a live `runner.run` returns a `RunResult` for both clean and classified failure stop reasons; verify CLI tests assert one notification with the expected stop reason and counts for each outcome class.
- [x] 2.2 Ensure summary notifications are not sent for `--dry-run`, `--inspect-profile`, preflight failure, or uncaught exceptions; verify CLI tests assert the notifier is not called on those paths.
- [x] 2.3 Ensure ntfy configuration or delivery failures log sanitized warnings without changing the CLI exit code or suppressing `result.format_summary()`; verify CLI tests assert stdout summary, unchanged exit codes, and no URL/password in stderr.

## 3. Dashboard deep link

- [x] 3.1 Update `web/src/App.jsx` to initialize `selectedRunId` from the `run` query parameter, sync selection/back actions to the URL with `replaceState`, and preserve `redact` and other query parameters; verify `cd web && npm run build` succeeds and a manual check of `/?run=<existing-id>`, Back, and `/?redact=1&run=<existing-id>` behaves as specified.
- [x] 3.2 Confirm an unknown `?run=` value renders the existing unable-to-load-run error with a working Back-to-overview action; verify the built app in `web/dist` reflects the new bundle assets.

## 4. Documentation and integration verification

- [x] 4.1 Update `README.md` to document end-of-run summary notifications, clean/failure presentation, excluded paths, dashboard deep links, the `HINGE_DASHBOARD_URL` environment/file setting, and frontend rebuild/redeploy requirement; verify `tests/test_sync_script.py` and doc grep checks find no real ntfy credentials.
- [x] 4.2 Run the full Python unit test suite and the Vite production build; verify all tests pass and `web/dist` builds cleanly.
- [x] 4.3 Run `openspec validate notify-run-summary --strict`; verify the change validates without errors or warnings.

## Workflow follow-up

- Sync the implemented changes to the VM and rebuild/redeploy the dashboard so `web/dist` includes the deep-link support.
- Optionally verify one live or mocked end-to-end run sends a notification linking to the completed run in `http://192.168.1.4:5535/`.
