"""Authentication primitives for the local stats dashboard.

Credentials come only from ``HINGE_DASHBOARD_PASSWORD`` and
``HINGE_DASHBOARD_SECRET`` in the environment or the safe VM-local mode-600
env file. Secrets are never included in reprs, error messages, or logs.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping
from urllib.parse import urlsplit

from hinge_auto.ntfy import _load_env_file

SESSION_COOKIE_NAME = "__Host-hinge_session"
INSECURE_SESSION_COOKIE_NAME = "hinge_session"
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60
PASSWORD_ENV = "HINGE_DASHBOARD_PASSWORD"
SECRET_ENV = "HINGE_DASHBOARD_SECRET"
ALLOW_HTTP_ENV = "HINGE_DASHBOARD_ALLOW_HTTP"
CREDENTIAL_ENV_NAMES = (PASSWORD_ENV, SECRET_ENV)
_TOKEN_PREFIX = "v1"
_TOKEN_CONTEXT = b"hinge-dashboard-session:v1:"

DEFAULT_MAX_FAILURES = 5
DEFAULT_WINDOW_SECONDS = 15 * 60
DEFAULT_LOCKOUT_SECONDS = 15 * 60
DEFAULT_MAX_THROTTLE_ENTRIES = 1024


def _clean(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def resolve_auth_config(
    environ: Mapping[str, str] | None = None,
    env_file: str | Path | None = None,
) -> "DashboardAuthConfig":
    """Resolve dashboard credentials from env, then the mode-600 env file."""
    env = os.environ if environ is None else environ
    file_values = _load_env_file(env_file)
    values: dict[str, str | None] = {}
    for name in CREDENTIAL_ENV_NAMES:
        value = _clean(env.get(name))
        if value is None:
            value = _clean(file_values.get(name))
        values[name] = value
    allow_http_value = _clean(env.get(ALLOW_HTTP_ENV))
    if allow_http_value is None:
        allow_http_value = _clean(file_values.get(ALLOW_HTTP_ENV))
    return DashboardAuthConfig(
        password=values[PASSWORD_ENV],
        secret=values[SECRET_ENV],
        allow_http=allow_http_value == "1",
    )


@dataclass(frozen=True, repr=False)
class DashboardAuthConfig:
    """Resolved credentials; repr never exposes secret values."""

    password: str | None
    secret: str | None
    allow_http: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.password and self.secret)

    @property
    def missing(self) -> tuple[str, ...]:
        missing = []
        if not self.password:
            missing.append(PASSWORD_ENV)
        if not self.secret:
            missing.append(SECRET_ENV)
        return tuple(missing)

    def __repr__(self) -> str:
        return (
            "DashboardAuthConfig("
            f"configured={self.configured!r}, missing={self.missing!r})"
        )


def verify_password(candidate: object, expected: str | None) -> bool:
    """Constant-time comparison; missing configuration always fails closed."""
    if not expected or not isinstance(candidate, str):
        return False
    return hmac.compare_digest(
        candidate.encode("utf-8"), expected.encode("utf-8")
    )


def _sign(secret: str, expiry: int) -> str:
    payload = _TOKEN_CONTEXT + str(expiry).encode("ascii")
    signature = hmac.new(
        secret.encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()
    return f"{_TOKEN_PREFIX}.{expiry}.{signature}"


def create_session_token(
    secret: str,
    *,
    now: float | None = None,
    ttl_seconds: int = SESSION_TTL_SECONDS,
) -> str:
    current = time.time() if now is None else now
    expiry = int(current) + int(ttl_seconds)
    return _sign(secret, expiry)


def validate_session_token(
    token: str | None,
    secret: str | None,
    *,
    now: float | None = None,
) -> bool:
    if not token or not secret:
        return False
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != _TOKEN_PREFIX:
        return False
    try:
        expiry = int(parts[1])
    except ValueError:
        return False
    current = time.time() if now is None else now
    if expiry <= current:
        return False
    expected = _sign(secret, expiry)
    return hmac.compare_digest(token, expected)


def is_secure_request(
    headers: Mapping[str, str], scheme: str | None = None
) -> bool:
    """Detect HTTPS directly or through Cloudflare/forwarding headers."""
    if scheme == "https":
        return True
    visitor = headers.get("cf-visitor")
    if visitor:
        try:
            parsed = json.loads(visitor)
        except ValueError:
            parsed = None
        if (
            isinstance(parsed, dict)
            and str(parsed.get("scheme", "")).lower() == "https"
        ):
            return True
    forwarded_proto = headers.get("x-forwarded-proto")
    if forwarded_proto:
        first = forwarded_proto.split(",", 1)[0].strip().lower()
        if first == "https":
            return True
    return False


def session_cookie_settings(
    *, secure: bool, allow_http: bool
) -> tuple[str, bool]:
    """Return (cookie name, Secure attribute) for the request scheme."""
    if secure or not allow_http:
        return SESSION_COOKIE_NAME, True
    return INSECURE_SESSION_COOKIE_NAME, False


def client_ip(headers: Mapping[str, str], peer_host: str | None) -> str:
    """Identify the caller, preferring Cloudflare's client IP header."""
    forwarded = headers.get("cf-connecting-ip")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    return peer_host or "unknown"


def is_allowed_origin(origin: str | None, host: str | None) -> bool:
    """Allow missing Origin; reject an Origin that does not match Host."""
    if origin is None:
        return True
    if not origin.strip() or not host or not host.strip():
        return False
    try:
        parsed = urlsplit(origin.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            return False
        origin_port = parsed.port or (
            443 if parsed.scheme == "https" else 80
        )
        host_parts = urlsplit("//" + host.strip())
        hostname = host_parts.hostname
        host_port = host_parts.port
    except ValueError:
        return False
    if not hostname or parsed.hostname.lower() != hostname.lower():
        return False
    if host_port is None:
        default_port = 443 if parsed.scheme == "https" else 80
        return origin_port == default_port
    return host_port == origin_port


class _ThrottleEntry:
    __slots__ = ("failures", "locked_until")

    def __init__(self) -> None:
        self.failures: deque[float] = deque()
        self.locked_until: float | None = None


class LoginThrottle:
    """Process-local failed-login counter and lockout, keyed by client IP."""

    def __init__(
        self,
        *,
        max_failures: int = DEFAULT_MAX_FAILURES,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        lockout_seconds: float = DEFAULT_LOCKOUT_SECONDS,
        max_entries: int = DEFAULT_MAX_THROTTLE_ENTRIES,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self.max_entries = max_entries
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._entries: dict[str, _ThrottleEntry] = {}

    def _now(self) -> float:
        return float(self._clock())

    def _prune_entry(self, entry: _ThrottleEntry, now: float) -> bool:
        cutoff = now - self.window_seconds
        while entry.failures and entry.failures[0] <= cutoff:
            entry.failures.popleft()
        if entry.locked_until is not None and entry.locked_until <= now:
            entry.locked_until = None
        return bool(entry.failures) or entry.locked_until is not None

    def _prune_all(self, now: float) -> None:
        expired = [
            key
            for key, entry in self._entries.items()
            if not self._prune_entry(entry, now)
        ]
        for key in expired:
            del self._entries[key]

    def retry_after(self, ip: str) -> int | None:
        with self._lock:
            now = self._now()
            entry = self._entries.get(ip)
            if entry is None:
                return None
            if not self._prune_entry(entry, now):
                del self._entries[ip]
                return None
            if entry.locked_until is None:
                return None
            return max(1, math.ceil(entry.locked_until - now))

    def record_failure(self, ip: str) -> int | None:
        with self._lock:
            now = self._now()
            self._prune_all(now)
            entry = self._entries.get(ip)
            if entry is None:
                if len(self._entries) >= self.max_entries:
                    oldest = next(iter(self._entries))
                    del self._entries[oldest]
                entry = _ThrottleEntry()
                self._entries[ip] = entry
            else:
                self._prune_entry(entry, now)
            entry.failures.append(now)
            if len(entry.failures) >= self.max_failures:
                entry.locked_until = now + self.lockout_seconds
                return max(1, math.ceil(entry.locked_until - now))
            return None

    def reset(self, ip: str) -> None:
        with self._lock:
            self._entries.pop(ip, None)

    def size(self) -> int:
        with self._lock:
            return len(self._entries)
