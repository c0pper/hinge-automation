# Design

## Context

See `proposal.md`. The dashboard currently always issues a `Secure`
`__Host-hinge_session` cookie, which browsers reject on plain HTTP LAN origins
(except localhost). Cloudflare Tunnel serves HTTPS and identifies proxied
requests with `CF-Visitor` and/or `X-Forwarded-Proto`.

## Goals / Non-Goals

**Goals:** allow opt-in plain-HTTP LAN login without weakening default or
tunnel behavior; make cookie rejection visible in the UI.

**Non-Goals:** HTTPS termination in the app, per-user accounts, or changing
the password transport (plain HTTP still exposes credentials on the LAN).

## Decisions

- Add `HINGE_DASHBOARD_ALLOW_HTTP` (only value `1` enables) to
  `DashboardAuthConfig`, resolved from environment then the mode-600 env file
  like the existing dashboard secrets.
- Detect HTTPS from request scheme, `CF-Visitor` JSON `"scheme":"https"`, or
  the first `X-Forwarded-Proto` value.
- When enabled and the request is not HTTPS, issue
  `hinge_session` with `Secure=False` but keep `HttpOnly`, `SameSite=Lax`,
  `Path=/`, and 30-day `Max-Age`. Otherwise keep `__Host-hinge_session` with
  `Secure=True`.
- Read the `__Host-` cookie first; when the HTTP option is enabled also accept
  `hinge_session`. Logout clears both names.
- After login, the frontend fetches `/api/session`; if not authenticated, it
  shows an explanatory error instead of entering the dashboard.

## Risks / Trade-offs

- Plain HTTP exposes the password and session cookie on the LAN → opt-in only,
  documented; prefer the HTTPS tunnel.
- Header-based scheme detection trusts `CF-Visitor`/`X-Forwarded-Proto` when
  the app is directly reachable → keep the port local/tunnel-only; a spoofed
  header only causes a stricter Secure cookie on that request.
