# Proposal

## Why

The dashboard session cookie is always `Secure`, so browsers reject it on a
plain-HTTP LAN address such as `http://192.168.1.4:5535`. Login returned `200`
but left the user on the login screen with no error. Support opt-in local HTTP
login while keeping Secure cookies for the Cloudflare Tunnel, and surface a
message when a browser rejects the cookie.

## What Changes

- Add `HINGE_DASHBOARD_ALLOW_HTTP=1` runtime option. When enabled, plain-HTTP
  requests receive a non-`Secure` `hinge_session` cookie (`HttpOnly`,
  `SameSite=Lax`, `Path=/`, 30-day expiry). HTTPS and proxied HTTPS requests
  (`CF-Visitor` or `X-Forwarded-Proto`) keep using the `Secure`
  `__Host-hinge_session` cookie.
- Clear both cookie names on logout.
- After a successful `/api/login`, the frontend verifies `/api/session`; if
  the browser did not store the cookie, show an explanatory error instead of
  silently returning to the login screen.
- Document the option and its plain-HTTP trade-off.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `dashboard-auth`: password login cookie rules gain the opt-in local HTTP
  cookie, and the login screen reports cookie-storage failure.

## Impact

- `hinge_auto/web/auth.py`, `hinge_auto/web/app.py`
- `web/src/Login.jsx`
- `README.md`, `docker/dashboard/compose.yaml`
- `tests/test_dashboard_auth.py`, `tests/test_web.py`
