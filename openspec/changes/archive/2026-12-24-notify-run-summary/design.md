# Design

## Context

See `proposal.md` for motivation and
`specs/run-summary-notification/spec.md` for behavior. `hinge_auto/ntfy.py`
already parses the authenticated `HINGE_NTFY_URL` (environment or safe
mode-600 env file), builds sanitized login-stage messages, posts over HTTPS
with Basic auth, and is invoked by `scripts/run_hinge_emulator.sh` only on
login expiry. `hinge_auto/cli.py` receives the full `RunResult` after a live
run (`profiles_seen`, `qualified`, `skipped`, `likes_sent`, `stop_reason`, and
`log_path`), and computes the exit code from `runner.CLEAN_STOP_REASONS`.

The dashboard is a React SPA served by the optional FastAPI app. It currently
reads only `?redact=` from the URL and keeps the selected run ID in React
state, so it has no run deep link. The operator reaches the dashboard at
`http://192.168.1.4:5535/` even though the default compose file binds
`127.0.0.1:8000`. The core CLI has no runtime dependencies, tests use
`unittest`, and the frontend has a Vite build but no JS test runner.

## Goals / Non-Goals

**Goals:**
- Add end-of-run summaries at the CLI boundary where the real `RunResult` is
  available, without touching the run loop or audit-log schema.
- Reuse the existing ntfy transport, auth parsing, and sanitized logging while
  keeping the login-expiry notification behavior unchanged.
- Link notifications to `http://192.168.1.4:5535/?run=<run_id>` by default and
  make the dashboard open that run directly.

**Non-Goals:**
- No notification for dry-run, inspection, preflight, unexpected exceptions,
  login expiry, or the startup limit-prompt no-op.
- No retry queue, delivery acknowledgment, or new dependencies.
- No authentication or network exposure changes for the dashboard, and no
  automated browser E2E infrastructure.

## Decisions

### Send summaries from `cli.py`, not the shell runner

After the live `runner.run(...)` call returns, `cli.py` calls a best-effort
notification helper before printing the summary and returning the exit code.
This has direct access to `RunResult`, covers manual runs as well as the
scheduled runner, and is unit-testable without parsing stdout. The shell
runner's login-expiry path and startup limit-prompt no-op stay untouched.

Alternative: parse `Summary` output in `run_hinge_emulator.sh`. Rejected
because it is brittle, duplicates stop-reason knowledge, and misses manual
CLI runs.

### Generalize ntfy around a message payload

Extract the existing HTTP POST and sanitized error handling into a shared
sender that accepts an endpoint/target, title, body, priority, tags, and
optional click URL. Keep `send_notification(url, stage, ...)` and
`build_message`/`build_request` behavior compatible for the login notifier.
Add a summary-specific builder that constructs:

- Clean title `Hinge run complete: <N> likes sent`, priority `default`, tags
  `white_check_mark,hinge`.
- Failure title `Hinge run failed: <stop_reason>`, priority `high`, tags
  `warning,hinge`.
- Body lines for stop reason, profiles seen, qualified, skipped, likes sent,
  host, and `Dashboard: <url>`.
- A `Click: <url>` header containing the same dashboard URL.

Stop reasons are normalized to a single-line safe token (known runner values
remain readable; line breaks/control characters are rejected or neutralized),
and all numeric fields are coerced to integers before formatting. Titles and
headers never include profile data, openers, or credentials.

Alternative: separate HTTP clients for login and summaries. Rejected because
duplicating auth-header construction and sanitized network error handling
raises the risk of leaking the ntfy URL or password.

### Resolve the dashboard URL and run ID deterministically

Add `DEFAULT_DASHBOARD_URL = "http://192.168.1.4:5535/"` and a resolver that
reads `HINGE_DASHBOARD_URL` first from the environment and then from the same
mode-600 ntfy env file parsed for `HINGE_NTFY_URL`. Accept only absolute
`http`/`https` URLs without embedded credentials; normalize the base and
reject query/fragment components before appending the run parameter. An
invalid override logs a sanitized warning and falls back to the default so a
typo cannot break a run.

Derive `run_id` from `Path(result.log_path).stem` only when it matches the
`run-<timestamp>` pattern produced by `AuditLogWriter`. If `log_path` is
missing or malformed, link to the bare dashboard base URL. Append the run ID
with URL encoding.

Alternative: hardcode `?run=<log filename>` from the newest file in
`artifacts/`. Rejected because concurrent or deleted artifacts could select
the wrong run; `RunResult.log_path` is the authoritative identity of this run.

### Dashboard reads and writes the `run` query parameter

Initialize `selectedRunId` from `new URLSearchParams(window.location.search)
.get('run')`. Whenever the selection changes (row click, copy/detail back),
update the URL with `history.replaceState` using a `URLSearchParams` copy so
`redact` and any other parameters are preserved. An unknown run ID naturally
fails the existing `/api/runs/<id>` request with 404 and renders the existing
"Unable to load run" state, whose Back action clears the parameter.

Alternative: add React Router and path routes like `/runs/<id>`. Rejected as a
new dependency and server fallback change for a single query parameter.
Rebuild `web/dist` after the change so non-Vite deployments serve the updated
SPA.

### Keep delivery strictly best-effort

The summary call catches configuration and delivery errors, logs one
sanitized warning (never the ntfy URL, password, headers, or body secrets),
prints the normal CLI summary, and returns the original exit code. Missing
ntfy configuration is a warning, not an error. Delivery uses the existing
timeout so a slow ntfy server can delay process exit by at most that timeout.

## Risks / Trade-offs

- [Notification link only works when the dashboard is running and reachable at
  `192.168.1.4:5535`] -> Default matches the deployed LAN address and
  `HINGE_DASHBOARD_URL` overrides it; failure to reach the page does not affect
  run results.
- [A notification body could accidentally include sensitive data as fields
  evolve] -> Summary builder only accepts counts, allowlisted/sanitized stop
  reason, host, and a validated URL; unit tests assert configured secrets and
  profile/openers never appear.
- [A slow or down ntfy server delays CLI exit] -> Existing bounded timeout and
  one attempt only; errors are swallowed after a sanitized warning.
- [Deep link opens unredacted dashboard data on the LAN] -> The notification
  itself contains no personal data; redaction remains an explicit dashboard
  toggle and `redact` query parameter is preserved.
- [VM serves stale frontend assets] -> Rebuild `web/dist` and redeploy the
  dashboard container/service as part of deployment; document the step.

## Migration Plan

Additive change: update ntfy/CLI/tests, update the SPA and rebuild `web/dist`,
then document the behavior and `HINGE_DASHBOARD_URL` override. On the VM, sync
the repository, rebuild/redeploy the dashboard so it serves the new frontend,
and optionally add `HINGE_DASHBOARD_URL` to the existing ntfy env file if the
default address changes. No data, audit log, or config migration is needed.
Rollback consists of reverting the code/frontend changes and restoring the
previous `web/dist` build.
