# Tasks

## 1. Auth module and unit tests

- [x] 1.1 Create `hinge_auto/web/auth.py` with credential resolution (`HINGE_DASHBOARD_PASSWORD` / `HINGE_DASHBOARD_SECRET` from environment then the safe mode-600 env file), constant-time password checking, and HMAC-signed session token creation/validation with 30-day expiry; verify new unit tests cover env precedence, file fallback, missing values, round-trip validation, tampering, and expiry by running `uv run python -m unittest tests.test_dashboard_auth`.
- [x] 1.2 Add the lock-protected per-IP failure throttle (5 failures in 15 minutes → 15-minute lockout with `Retry-After`, reset on success, bounded/pruned entries) and the Origin mismatch checker to `hinge_auto/web/auth.py`; verify unit tests cover lockout timing, correct-password rejection while locked, reset on success, independent IPs, expiry pruning, and matching/non-matching/missing Origin headers.
- [x] 1.3 Confirm auth code never logs, returns, or writes the password, signing secret, or submitted credentials; verify unit tests assert error messages and log output contain no secret values.

## 2. Backend integration

- [x] 2.1 Wire auth into `hinge_auto/web/app.py`: add `POST /api/login` (sets `__Host-hinge_session` cookie), `POST /api/logout` (clears it), `GET /api/session` (`authenticated`/`configured`), default-deny `/api/` middleware exempting health/login/logout/session, and Origin checks for state-changing methods; support injectable credential overrides in `create_app` for tests; verify new integration tests pass.
- [x] 2.2 Add integration tests for protected routes returning `401` without a session (stats, runs, run detail, profiles, profile detail, profile photo, run delete), `/api/health` remaining public, login/logout cookie lifecycle and attributes, expired/tampered cookies, fail-closed missing/empty secrets, throttled login returning `429` with `Retry-After`, and cross-origin delete returning `403` without deleting artifacts; run `uv run python -m unittest discover -s tests`.
- [x] 2.3 Update existing `tests/test_web.py` and `tests/test_profile_browser.py` setup to configure test auth secrets and authenticate clients (e.g. HTTPS TestClient/login flow), keeping all existing dashboard and profile assertions passing; verify `uv run python -m unittest discover -s tests`.
- [x] 2.4 Document `HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` runtime configuration, precedence, fail-closed behavior, protected routes, secret rotation, and healthcheck behavior in `README.md`; verify the documented variables and commands match the implementation.

## 3. Frontend login UI

- [x] 3.1 Add a small `apiFetch` helper and session state in the React app that calls `GET /api/session`, sends same-origin credentials, and transitions to the login screen on any `401` while preserving the current path, query, and hash; extract any pure session/redirect helpers and cover them with `node --test web/src/*.test.js`.
- [x] 3.2 Build the login and missing-configuration UI: single labelled password field (no username), pending state, generic failure message, lockout message on `429`, accessible error announcement/focus, configuration message naming only missing variables; verify `npm run build` succeeds and the screens render in a local smoke test.
- [x] 3.3 Add the signed-in header sign-out control calling `POST /api/logout`, ensure successful login re-renders the originally requested deep link (`?run=`, `/profiles`, `?redact=`, hash), and hide dashboard navigation/data while unauthenticated; verify deep-link and sign-out flows in a local browser smoke test and `npm run build`.
- [x] 3.4 Update the README dashboard section for the login screen, sign-out behavior, deep-link resume, local dev note about `Secure` cookies (localhost/HTTPS), and frontend rebuild requirement; verify `npm run build` and `node --test web/src/*.test.js` pass.

## 4. Deployment configuration and final verification

- [x] 4.1 Update `docker/dashboard/compose.yaml` to pass `HINGE_DASHBOARD_PASSWORD` and `HINGE_DASHBOARD_SECRET` from host runtime configuration without baked defaults, and document the mode-600 env-file/tunnel-only exposure guidance; verify `docker compose -f docker/dashboard/compose.yaml config` shows pass-through values and no committed secrets.
- [x] 4.2 Run the full backend test suite (`uv run python -m unittest discover -s tests`), frontend tests (`node --test web/src/*.test.js`), and frontend build (`npm run build`), then smoke-test the built image with configured secrets for health-open, unauthenticated `401`, login, authenticated data access, and logout; verify all checks pass.

## Workflow follow-up

- Archive the change after review and verification.
- Rebuild/redeploy the dashboard container on the VM with the real secrets in the mode-600 env file, then verify the Cloudflare Tunnel hostname serves the login screen.
