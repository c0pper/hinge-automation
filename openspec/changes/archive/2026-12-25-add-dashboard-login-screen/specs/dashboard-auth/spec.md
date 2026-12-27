# Spec Delta

## Purpose

Protect the personal dashboard and its data with a single-operator password
login, signed browser sessions, runtime-configured secrets, failed-login
throttling, and same-origin checks so it can be reached through a Cloudflare
Tunnel.

## ADDED Requirements

### Requirement: Password login and session cookie
`POST /api/login` SHALL accept the dashboard password and, when it matches the
configured password, set a signed session cookie valid for 30 days. The cookie
SHALL be `HttpOnly`, `Secure`, `SameSite=Lax`, scoped to `/`, and SHALL NOT
contain the password. A wrong password SHALL return `401` with a generic
failure message.

#### Scenario: Correct password signs in
- **WHEN** the client posts the configured password to `/api/login`
- **THEN** the response sets a signed session cookie with the required attributes and later protected requests succeed

#### Scenario: Wrong password rejected
- **WHEN** the client posts an incorrect password to `/api/login`
- **THEN** the response returns `401` with a generic error, sets no session cookie, and the password is not echoed

#### Scenario: Restart preserves valid sessions
- **WHEN** the server restarts with the same configured secrets and the browser sends a valid unexpired session cookie
- **THEN** the session remains valid

### Requirement: Session validation and logout
The server SHALL accept only a valid, unexpired, correctly signed session
cookie. Expired, tampered, or missing cookies SHALL be treated as
unauthenticated. `POST /api/logout` SHALL clear the session cookie.

#### Scenario: Expired or tampered cookie is unauthenticated
- **WHEN** a protected request carries an expired or modified session cookie
- **THEN** the server returns `401` and no dashboard data

#### Scenario: Logout clears the session
- **WHEN** a signed-in client calls `/api/logout`
- **THEN** the response clears the cookie and subsequent protected requests return `401`

### Requirement: Protected dashboard routes
Every `/api/` route SHALL require a valid session and return `401` otherwise,
except `/api/health`, `/api/login`, `/api/logout`, and an unauthenticated
session-status endpoint. The SPA shell and static frontend assets SHALL remain
servable without a session so the login screen can render. Protected data
SHALL include stats, runs, run detail, profiles, profile details, profile
photos, and run deletion.

#### Scenario: Unauthenticated API request refused
- **WHEN** a client without a valid session requests stats, runs, profiles, a profile photo, or deletes a run
- **THEN** the server returns `401` and performs no data read or deletion

#### Scenario: Health check stays public
- **WHEN** a client without a session requests `/api/health`
- **THEN** the server returns its normal readiness response

#### Scenario: Login screen assets load
- **WHEN** an unauthenticated browser requests the dashboard root or a client-side route
- **THEN** the SPA shell and static assets load so the login screen can be shown

### Requirement: Runtime secrets and fail-closed behavior
The dashboard password and session signing secret SHALL come only from
`HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` in the runtime
environment or the mode-600 env file, with environment values taking
precedence. They SHALL NOT be written to `config.json`, the repository, logs,
or API responses. If either secret is missing or empty, protected API requests
SHALL return `401` and the UI SHALL show a configuration message instead of
dashboard data.

#### Scenario: Secrets loaded from runtime configuration
- **WHEN** the dashboard starts with both secrets set in the environment or the mode-600 env file
- **THEN** login and authenticated requests work without those values appearing in logs or responses

#### Scenario: Missing secrets fail closed
- **WHEN** either secret is missing or empty
- **THEN** protected API requests return `401`, no dashboard data is exposed, and the UI shows a configuration message naming only the missing variable

### Requirement: Failed-login throttling
The server SHALL track failed login attempts per client IP address in memory.
After 5 failures within 15 minutes, it SHALL reject login attempts from that IP
for 15 minutes with `429` and a `Retry-After` header without checking the
submitted password. A successful login before the threshold SHALL clear that
IP's failure count.

#### Scenario: Repeated failures trigger lockout
- **WHEN** the same client IP submits 5 wrong passwords within 15 minutes
- **THEN** subsequent login attempts from that IP, including a correct password, return `429` with `Retry-After` until the lockout ends

#### Scenario: Successful login resets failures
- **WHEN** a client IP has fewer than 5 recent failures and then logs in successfully
- **THEN** its failure count resets and later attempts start from zero

#### Scenario: Separate client IPs do not block each other
- **WHEN** one client IP is locked out and another client IP logs in with the correct password
- **THEN** the second client logs in normally

### Requirement: Same-origin state-changing requests
State-changing dashboard requests, including login, logout, and run deletion,
SHALL be rejected with `403` when their `Origin` header is present and does not
match the dashboard host. A rejected request SHALL have no side effect.

#### Scenario: Cross-origin delete rejected
- **WHEN** a signed-in browser sends a delete request whose `Origin` does not match the dashboard host
- **THEN** the server returns `403` and the run and its artifacts remain unchanged

#### Scenario: Same-origin request allowed
- **WHEN** a request from the dashboard's own origin is sent with a valid session
- **THEN** the state-changing action proceeds normally

### Requirement: Login screen and session UX
The frontend SHALL show a login screen with a single password field and no
username when no valid session exists, show a generic error on failed login,
and after successful login load the originally requested URL including its
query parameters and hash. While signed in, the dashboard SHALL show a sign-out
control that calls `/api/logout` and returns to the login screen. Any protected
request returning `401` SHALL return the UI to the login screen without losing
the current destination.

#### Scenario: Deep link survives login
- **WHEN** an unauthenticated browser opens a dashboard deep link and signs in
- **THEN** the requested view, query parameters, and hash load after login

#### Scenario: Sign-out returns to login
- **WHEN** the signed-in operator activates sign-out
- **THEN** the session is cleared and the login screen replaces the dashboard

#### Scenario: Expired session mid-view
- **WHEN** a protected request fails with `401` while the dashboard is open
- **THEN** the login screen is shown and the same destination loads after signing in again
