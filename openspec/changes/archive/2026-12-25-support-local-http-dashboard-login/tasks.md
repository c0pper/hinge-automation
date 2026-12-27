# Tasks

## 1. Implementation

- [x] 1.1 Add `HINGE_DASHBOARD_ALLOW_HTTP`, HTTPS detection (`CF-Visitor`/`X-Forwarded-Proto`), and `session_cookie_settings` in `hinge_auto/web/auth.py`; verified by unit tests in `tests/test_dashboard_auth.py`.
- [x] 1.2 Update login/logout/session handling in `hinge_auto/web/app.py` to use the scheme-appropriate cookie and clear both cookie names on logout; verified by integration tests in `tests/test_web.py`.
- [x] 1.3 Verify `/api/session` after login in `web/src/Login.jsx` and show an explanatory error when the cookie was not stored; verified by `npm run build` and headless-browser test against plain HTTP.

## 2. Documentation and verification

- [x] 2.1 Document `HINGE_DASHBOARD_ALLOW_HTTP` and the plain-HTTP trade-off in `README.md` and pass it through `docker/dashboard/compose.yaml`; verified by inspection.
- [x] 2.2 Run full backend and frontend tests, sync to the VM, deploy with the option enabled, and verify browser login over `http://192.168.1.4:5535` while proxied HTTPS still receives the Secure cookie; verified by tests and browser/CDP checks.
