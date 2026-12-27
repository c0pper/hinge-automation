# Proposal

## Why

The dashboard has no authentication, yet it exposes personal profile names,
photos, openers, run history, and optional run deletion. It is now reached
through a Cloudflare Tunnel, so the unauthenticated app would be publicly
reachable from the internet. Add a simple single-operator login so only the
owner can view or change dashboard data.

## What Changes

- Add a password login screen to the React dashboard: one password field, no
  username, with a sign-out control when signed in.
- Add backend session authentication: `POST /api/login` issues a signed
  session cookie (HttpOnly, Secure, SameSite=Lax, 30-day expiry), and
  `POST /api/logout` clears it. No accounts, registration, or password reset.
- Gate every API route except `/api/health` and `/api/login`, plus static
  asset serving, behind a valid session. Unauthenticated requests return `401`.
- Configure the password and cookie-signing secret at runtime through
  `HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET`, supplied by the
  environment or the existing mode-600 env file. Never store them in
  `config.json` or the repository.
- Fail closed when either secret is missing: show a configuration message and
  refuse protected data instead of exposing the dashboard.
- Throttle failed logins per client IP in memory (5 failures in 15 minutes
  triggers a 15-minute lockout, returning `429` with `Retry-After`).
- Reject state-changing requests whose Origin does not match the dashboard.
- Keep existing deep links, redaction parameters, and Docker healthcheck
  working.

## Capabilities

### New Capabilities

- `dashboard-auth`: Single-operator password login, signed session cookie
  lifecycle, runtime secret configuration with fail-closed behavior, route
  protection, failed-login throttling, and same-origin protection for
  state-changing requests.

### Modified Capabilities

None.

## Impact

- `hinge_auto/web/app.py`: password/secret loading, login/logout endpoints,
  session middleware or dependency, route protection, throttle state, Origin
  checks, and health endpoint behavior.
- `web/src/App.jsx`, `web/src/ui.jsx`, and `web/src/styles.css`: login screen
  state, login form, sign-out control, and handling of `401` responses while
  preserving the current URL.
- Frontend tests, `tests/test_web.py`, and `tests/test_profile_browser.py`:
  configure test credentials or adjust clients for authenticated routes.
- `README.md`, `docker/dashboard/compose.yaml`, and deployment guidance:
  document the new environment variables, mode-600 env file usage, and
  Cloudflare Tunnel exposure.
- A new `openspec/specs/dashboard-auth/spec.md` after archival; no existing
  spec requirements change.
