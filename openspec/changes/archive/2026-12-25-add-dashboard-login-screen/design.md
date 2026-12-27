# Design

## Context

See `proposal.md` for motivation and `specs/dashboard-auth/spec.md` for the
behavior contract. The current implementation is a single FastAPI app
(`hinge_auto/web/app.py`) with API routes defined inline and a catch-all that
serves the built React SPA from `web/dist`. All routes are currently open. The
React app fetches data directly with `fetch` from `App.jsx`, `Profiles.jsx`,
`Vitals.jsx`, and `ProfileDetails.jsx`.

Deployment is a single Docker container behind a Cloudflare Tunnel:
`cloudflared` terminates TLS and forwards plain HTTP to the app over the local
host/container network, preserving the public `Host` header. The container is
single-process (`uvicorn` with no `--workers`) and should remain reachable only
via loopback/local tunnel.

## Goals / Non-Goals

**Goals:**

- Default-deny protection for every `/api/` route, including future routes.
- Stateless, restart-surviving session validation using only runtime secrets.
- Fail closed when credentials are absent.
- A minimal single-password login UX that preserves deep links and hash state.
- In-memory failed-login throttling with predictable lockout behavior.

**Non-Goals:**

- Multiple users, accounts, roles, registration, password reset, or MFA.
- Server-side session storage, login audit history, or remember-me controls.
- Replacing Cloudflare Access or Cloudflare WAF/rate limiting.
- Application-level HTTPS handling or TLS termination.

## Decisions

### Separate auth module

Put credential resolution, cookie signing, throttle state, and Origin checking
in a new `hinge_auto/web/auth.py`, wired into `create_app`. This keeps auth
logic unit-testable without HTTP and avoids growing `app.py`'s inline routes.
Use only the standard library (`hmac`, `hashlib`, `secrets`, `time`,
`threading`, `urllib.parse`); no new runtime dependencies.

Credential resolution follows the existing `HINGE_NTFY_URL` pattern: check
`HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` in the environment
first, then fall back to the safe env-file loader (owner-owned regular file at
the existing `~/.config/hinge-autoamation/ntfy.env` path). Reuse the env-file
parsing/validation semantics already used by `ntfy.py` (extract or share the
helper rather than changing ntfy behavior). Environment values take
precedence per key.

`create_app` accepts optional resolved credential overrides (or an injectable
env mapping/file path) so tests can supply secrets without touching the real
home-directory env file. Missing or whitespace-only values remain missing.

### Stateless signed session cookie

- Name: `__Host-hinge_session` (requires `Secure`, `Path=/`, no `Domain`).
- Value: expiry epoch timestamp plus HMAC-SHA256 of a domain-separated payload
  keyed by `HINGE_DASHBOARD_SECRET`; verification uses constant-time compare.
- Lifetime: fixed 30 days from login; no sliding renewal.
- Attributes: `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`,
  `Max-Age=2592000`.
- Login compares the submitted password to `HINGE_DASHBOARD_PASSWORD` with
  constant-time comparison; missing configuration always fails closed.
- Logout responds by expiring the cookie with matching attributes. No logout
  endpoint auth is required; clearing an absent session is harmless.

No server-side session store is needed because there is one secret and one
operator. Rotating `HINGE_DASHBOARD_SECRET` invalidates all sessions; changing
the password alone does not.

The cookie is always marked `Secure` because browsers reach the app through
the tunnel's HTTPS hostname. Local development should use `localhost` /
`127.0.0.1` (browsers treat it as a secure context); plain LAN HTTP will not
persist the cookie by design.

### Default-deny API gate

Add an HTTP middleware that inspects each request path:

- `/api/health`, `/api/login`, `/api/logout`, and `GET /api/session` are open.
- Any other `/api/` path requires a valid session cookie; otherwise return a
  JSON `401` before route handling, so protected routes (including photos and
  delete) never execute their scans or writes.
- Non-`/api/` paths (SPA shell, static assets, client-side routes) remain open
  so the login view can load.

`GET /api/session` returns only `{ "authenticated": bool, "configured": bool,
"missing": ["HINGE_DASHBOARD_..."...] }` (variable names only) so the SPA can
distinguish "show login form" from "show missing-configuration message"
without leaking secret values. Missing configuration yields `configured: false`
and the missing variable names; protected API routes still return `401`.

A middleware is preferred over decorating each route because new API routes
are protected by default. The catch-all SPA route must not swallow `/api/`
paths; the existing explicit `/api` 404 behavior is retained for unknown
protected paths after authentication (unauthenticated requests get `401`).
Health stays public for the Docker/Compose healthcheck.

### Origin check

For state-changing methods (`POST`, `PUT`, `PATCH`, `DELETE`), if an `Origin`
header is present, compare its hostname/port against the effective request
host from the `Host` header (allowing `http` and `https` schemes because TLS
terminates at Cloudflare). Mismatches return `403` with no side effect. Missing
`Origin` is allowed so non-browser clients and the app's own requests are not
broken; `SameSite=Lax` cookies provide the browser-side baseline and
cross-origin fetch/XHR state-changing requests carry an `Origin` header.

### Failed-login throttle

Maintain a process-local, lock-protected map from client IP to a bounded list
of recent failure timestamps and an optional `locked_until` value:

- Identify the client by the first non-empty `CF-Connecting-IP` header when
  present, otherwise the socket peer address. This is safe only while the app
  is reachable exclusively through the tunnel/loopback, which the deployment
  docs and Compose configuration must keep true.
- On login: if locked and now is before `locked_until`, return `429` with
  `Retry-After` (whole seconds) without verifying the password. Otherwise
  verify; failure prunes timestamps older than 15 minutes and records the new
  failure. Reaching 5 recent failures sets `locked_until` to now + 15 minutes;
  that fifth failed attempt returns `401`, and subsequent attempts get `429`
  with `Retry-After` until the lockout expires.
- Successful login clears that IP's entry.
- Prune expired entries opportunistically and cap the map (e.g. 1024 entries,
  dropping oldest) to bound memory under spoofed IPs.

The counter resets on process restart and is per worker. That is acceptable
for a single uvicorn process with Cloudflare rate limiting as backup; do not
add multiple workers without revisiting this.

### Frontend login flow

- On mount, the app calls `GET /api/session`. If `configured` is false, render
  a configuration message naming only the missing environment variable(s).
  If unauthenticated, render a login screen with one password field (no
  username), generic error text on `401`/`429` (lockout text may mention
  waiting), and a submit disabled while pending.
- Add a small `apiFetch` helper used by existing data fetches. It passes
  `credentials: 'same-origin'` and, on any `401`, notifies the app to switch
  to the login screen. The current URL remains untouched because navigation
  already lives in the path/query/hash; after login the app remounts and loads
  the same destination, including `?run=`, `/profiles`, `?redact=`, and hash.
- When signed in, show a sign-out control in the header. It calls
  `POST /api/logout` and returns to the login screen without navigating away
  from the current URL.
- Keep the login/config screen styled with existing theme variables and
  accessible (labelled input, error announced, focus on the field). Do not
  render dashboard navigation or data while unauthenticated.

### Tests and deployment

- Update `tests/test_web.py` and `tests/test_profile_browser.py` to create apps
  with explicit auth secrets and an authenticated test client (e.g. HTTPS
  TestClient with the session cookie, or login first). Add focused tests for
  missing secrets, each protected route returning `401`, cookie attributes,
  throttling, and Origin rejection.
- Document `HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` in
  `README.md` and `.env`-style examples, add optional passthrough entries in
  `docker/dashboard/compose.yaml`, and note that the app must stay unpublished
  except through the tunnel/loopback. Do not add real values to the repo.
- No frontend API behavior changes for authenticated requests beyond the
  wrapper and auth state.

## Risks / Trade-offs

- **Distributed brute force from many IPs bypasses per-IP throttling** →
  require a strong password and keep Cloudflare rate limiting/WAF enabled;
  the app throttle is a speed bump, not a full defense.
- **Throttle resets on restart and is per-process** → single worker is assumed;
  document it and rely on Cloudflare as backup.
- **Spoofed client IP if the app is directly reachable** → keep the published
  port bound to loopback/local tunnel network and document that
  `CF-Connecting-IP` is trusted.
- **Plaintext password in the env file** → same mode-600/owner-checked file
  pattern as the ntfy credential; require a strong password and never commit
  values.
- **Secure cookie does not work over plain LAN HTTP** → expected; use the
  tunnel's HTTPS hostname or localhost for development.
- **Password rotation does not sign out existing sessions** → rotate
  `HINGE_DASHBOARD_SECRET` to invalidate all cookies; document both operations.
- **Auth misconfiguration locks out the operator (fail closed)** → check
  `GET /api/session` and container logs; fix the env file and restart.

## Migration Plan

1. Add the auth module, middleware, endpoints, and tests; update existing web
   tests to authenticate.
2. Add the frontend login/config/sign-out UI and centralized 401 handling;
   rebuild `web/dist`.
3. Document configuration and update Compose passthroughs; set strong
   `HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` in the VM's
   mode-600 env file before routing the tunnel hostname to the dashboard.
4. Rebuild and restart the container; verify `/api/health` is open, an
   unauthenticated `/api/stats` returns `401`, login works over the tunnel,
   deep links survive login, and sign-out clears access.
5. Rollback: revert to the previous image and remove/disable the tunnel route.
   Because credentials live in runtime configuration, removing the env values
   alone simply leaves the new version fail-closed.
