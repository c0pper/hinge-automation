# Spec Delta

## MODIFIED Requirements

### Requirement: Password login and session cookie
`POST /api/login` SHALL set a signed 30-day session cookie when the password
matches. HTTPS or proxy-marked HTTPS requests SHALL use `__Host-hinge_session`
with `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`. With
`HINGE_DASHBOARD_ALLOW_HTTP=1`, plain HTTP SHALL use non-`Secure`
`hinge_session` with the same attributes. Cookies SHALL NOT contain the
password. Wrong passwords SHALL return `401` with a generic message.

#### Scenario: Correct password signs in
- **WHEN** the client posts the configured password to `/api/login` over HTTPS or a proxy-marked HTTPS request
- **THEN** the response sets a signed `__Host-hinge_session` cookie with the required attributes and later protected requests succeed

#### Scenario: Wrong password rejected
- **WHEN** the client posts an incorrect password to `/api/login`
- **THEN** the response returns `401` with a generic error, sets no session cookie, and the password is not echoed

#### Scenario: Restart preserves valid sessions
- **WHEN** the server restarts with the same configured secrets and the browser sends a valid unexpired session cookie
- **THEN** the session remains valid

#### Scenario: Plain HTTP login with opt-in enabled
- **WHEN** `HINGE_DASHBOARD_ALLOW_HTTP=1` and the client logs in over plain HTTP
- **THEN** the response sets a non-`Secure` `hinge_session` cookie with `HttpOnly`, `SameSite=Lax`, `Path=/`, and a 30-day expiry, and later protected requests succeed

#### Scenario: Plain HTTP login with opt-in disabled
- **WHEN** `HINGE_DASHBOARD_ALLOW_HTTP` is unset and the client logs in over plain HTTP
- **THEN** the response keeps the `Secure` `__Host-hinge_session` cookie behavior

#### Scenario: Proxied HTTPS stays Secure
- **WHEN** `HINGE_DASHBOARD_ALLOW_HTTP=1` and the request is marked HTTPS through `CF-Visitor` or `X-Forwarded-Proto`
- **THEN** the response sets the `Secure` `__Host-hinge_session` cookie

### Requirement: Login screen and session UX
The frontend SHALL show a login screen with a single password field and no
username when no valid session exists, show a generic error on failed login,
and after successful login load the originally requested URL including its
query parameters and hash. If login succeeds but the browser did not store
the session cookie, the screen SHALL show an explanatory error instead of
reporting success. While signed in, the dashboard SHALL show a sign-out
control that calls `/api/logout` and returns to the login screen. Any
protected request returning `401` SHALL return the UI to the login screen
without losing the current destination.

#### Scenario: Deep link survives login
- **WHEN** an unauthenticated browser opens a dashboard deep link and signs in
- **THEN** the requested view, query parameters, and hash load after login

#### Scenario: Sign-out returns to login
- **WHEN** the signed-in operator activates sign-out
- **THEN** the session is cleared and the login screen replaces the dashboard

#### Scenario: Expired session mid-view
- **WHEN** a protected request fails with `401` while the dashboard is open
- **THEN** the login screen is shown and the same destination loads after signing in again

#### Scenario: Session cookie not stored
- **WHEN** `/api/login` succeeds but the follow-up `/api/session` request reports the browser is not authenticated
- **THEN** the login screen keeps the user on the form and shows a message explaining that the session cookie was not stored
