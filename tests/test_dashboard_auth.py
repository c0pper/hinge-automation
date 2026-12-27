from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from hinge_auto.web import auth

PASSWORD = "correct horse battery staple"
SECRET = "signing-secret-value"


class AuthConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env_file = Path(self.tmp.name) / "ntfy.env"

    def _write_env(self, text: str) -> None:
        self.env_file.write_text(text, encoding="utf-8")
        self.env_file.chmod(0o600)

    def test_environment_takes_precedence_over_env_file(self):
        self._write_env(
            f"{auth.PASSWORD_ENV}=file-password\n"
            f"{auth.SECRET_ENV}=file-secret\n"
        )
        config = auth.resolve_auth_config(
            {
                auth.PASSWORD_ENV: "env-password",
                auth.SECRET_ENV: "env-secret",
            },
            env_file=self.env_file,
        )
        self.assertEqual(config.password, "env-password")
        self.assertEqual(config.secret, "env-secret")
        self.assertTrue(config.configured)
        self.assertEqual(config.missing, ())

    def test_env_file_fallback_and_blank_env_values(self):
        self._write_env(
            f"{auth.PASSWORD_ENV}='file-password'\n"
            f"{auth.SECRET_ENV}=\"file-secret\"\n"
        )
        config = auth.resolve_auth_config(
            {auth.PASSWORD_ENV: "   "}, env_file=self.env_file
        )
        self.assertEqual(config.password, "file-password")
        self.assertEqual(config.secret, "file-secret")
        self.assertTrue(config.configured)

    def test_allow_http_defaults_false_and_loads_from_env_or_file(self):
        self._write_env(f"{auth.ALLOW_HTTP_ENV}=1\n")
        default_config = auth.resolve_auth_config({}, env_file=self.env_file)
        self.assertTrue(default_config.allow_http)

        env_false = auth.resolve_auth_config(
            {auth.ALLOW_HTTP_ENV: "0"}, env_file=self.env_file
        )
        self.assertFalse(env_false.allow_http)

        env_true = auth.resolve_auth_config(
            {auth.ALLOW_HTTP_ENV: "1"},
            env_file=Path(self.tmp.name) / "missing.env",
        )
        self.assertTrue(env_true.allow_http)

        default_missing = auth.resolve_auth_config(
            {}, env_file=Path(self.tmp.name) / "missing.env"
        )
        self.assertFalse(default_missing.allow_http)

    def test_missing_values_fail_closed_and_name_variables(self):
        config = auth.resolve_auth_config({}, env_file=self.env_file)
        self.assertFalse(config.configured)
        self.assertEqual(
            config.missing,
            (auth.PASSWORD_ENV, auth.SECRET_ENV),
        )

        only_password = auth.resolve_auth_config(
            {auth.PASSWORD_ENV: PASSWORD}, env_file=self.env_file
        )
        self.assertFalse(only_password.configured)
        self.assertEqual(only_password.missing, (auth.SECRET_ENV,))

        only_secret = auth.resolve_auth_config(
            {auth.SECRET_ENV: ""}, env_file=self.env_file
        )
        self.assertFalse(only_secret.configured)

    def test_repr_never_exposes_secret_values(self):
        config = auth.DashboardAuthConfig(PASSWORD, SECRET)
        text = repr(config)
        self.assertNotIn(PASSWORD, text)
        self.assertNotIn(SECRET, text)
        self.assertIn("configured=True", text)

    def test_verify_password_constant_time_helper_and_missing_expected(self):
        self.assertTrue(auth.verify_password(PASSWORD, PASSWORD))
        self.assertFalse(auth.verify_password("wrong", PASSWORD))
        self.assertFalse(auth.verify_password(PASSWORD, None))
        self.assertFalse(auth.verify_password("", PASSWORD))
        self.assertFalse(auth.verify_password(None, PASSWORD))

    def test_auth_operations_log_no_secret_values(self):
        with self.assertNoLogs(level="DEBUG"):
            config = auth.resolve_auth_config(
                {auth.PASSWORD_ENV: PASSWORD, auth.SECRET_ENV: SECRET},
                env_file=self.env_file,
            )
            auth.verify_password(PASSWORD, config.password)
            token = auth.create_session_token(SECRET, now=1000.0)
            auth.validate_session_token(token, SECRET, now=1000.0)
            throttle = auth.LoginThrottle(clock=lambda: 1000.0)
            throttle.record_failure("1.2.3.4")
        self.assertNotIn(PASSWORD, token)
        self.assertNotIn(SECRET, token)


class SessionTokenTests(unittest.TestCase):
    def test_round_trip_within_30_day_window(self):
        now = 1_700_000_000.0
        token = auth.create_session_token(SECRET, now=now)
        self.assertNotIn(SECRET, token)
        self.assertTrue(auth.validate_session_token(token, SECRET, now=now))
        self.assertTrue(
            auth.validate_session_token(
                token, SECRET, now=now + auth.SESSION_TTL_SECONDS - 1
            )
        )
        self.assertEqual(auth.SESSION_TTL_SECONDS, 30 * 24 * 60 * 60)

    def test_expired_token_is_rejected(self):
        now = 1_700_000_000.0
        token = auth.create_session_token(SECRET, now=now)
        self.assertFalse(
            auth.validate_session_token(
                token, SECRET, now=now + auth.SESSION_TTL_SECONDS
            )
        )
        short = auth.create_session_token(SECRET, now=now, ttl_seconds=-1)
        self.assertFalse(auth.validate_session_token(short, SECRET, now=now))

    def test_tampered_token_is_rejected(self):
        now = 1_700_000_000.0
        token = auth.create_session_token(SECRET, now=now)
        prefix, expiry, signature = token.split(".")
        tampered_cases = (
            f"{prefix}.{int(expiry) + 1}.{signature}",
            f"{prefix}.{expiry}.{'0' if signature[0] != '0' else '1'}"
            + signature[1:],
            f"v2.{expiry}.{signature}",
            "not-a-token",
            "",
            None,
        )
        for candidate in tampered_cases:
            with self.subTest(candidate=candidate):
                self.assertFalse(
                    auth.validate_session_token(candidate, SECRET, now=now)
                )

    def test_wrong_or_missing_secret_is_rejected(self):
        now = 1_700_000_000.0
        token = auth.create_session_token(SECRET, now=now)
        self.assertFalse(
            auth.validate_session_token(token, "different-secret", now=now)
        )
        self.assertFalse(auth.validate_session_token(token, None, now=now))
        self.assertFalse(auth.validate_session_token(None, SECRET, now=now))


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class LoginThrottleTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.throttle = auth.LoginThrottle(clock=self.clock)

    def test_five_failures_lock_for_15_minutes(self):
        for _ in range(4):
            self.assertIsNone(self.throttle.record_failure("1.2.3.4"))
        self.assertIsNone(self.throttle.retry_after("1.2.3.4"))
        self.assertEqual(
            self.throttle.record_failure("1.2.3.4"), 900
        )
        self.assertEqual(self.throttle.retry_after("1.2.3.4"), 900)

        self.clock.advance(100)
        self.assertEqual(self.throttle.retry_after("1.2.3.4"), 800)
        self.clock.advance(800)
        self.assertIsNone(self.throttle.retry_after("1.2.3.4"))

    def test_success_resets_failure_count(self):
        for _ in range(4):
            self.throttle.record_failure("1.2.3.4")
        self.throttle.reset("1.2.3.4")
        self.assertIsNone(self.throttle.retry_after("1.2.3.4"))
        for _ in range(4):
            self.assertIsNone(self.throttle.record_failure("1.2.3.4"))
        self.assertEqual(self.throttle.record_failure("1.2.3.4"), 900)

    def test_separate_ips_do_not_block_each_other(self):
        for _ in range(5):
            self.throttle.record_failure("1.2.3.4")
        self.assertIsNotNone(self.throttle.retry_after("1.2.3.4"))
        self.assertIsNone(self.throttle.retry_after("5.6.7.8"))
        self.assertIsNone(self.throttle.record_failure("5.6.7.8"))

    def test_old_failures_are_pruned_outside_window(self):
        for _ in range(3):
            self.throttle.record_failure("1.2.3.4")
        self.clock.advance(901)
        for _ in range(4):
            self.assertIsNone(self.throttle.record_failure("1.2.3.4"))
        self.assertIsNone(self.throttle.retry_after("1.2.3.4"))
        self.assertEqual(self.throttle.record_failure("1.2.3.4"), 900)

    def test_entries_are_bounded_and_expired_entries_pruned(self):
        throttle = auth.LoginThrottle(max_entries=2, clock=self.clock)
        throttle.record_failure("a")
        throttle.record_failure("b")
        throttle.record_failure("c")
        self.assertLessEqual(throttle.size(), 2)
        self.assertIsNone(throttle.retry_after("a"))

        self.clock.advance(901)
        throttle.record_failure("d")
        self.assertEqual(throttle.size(), 1)


class OriginAndClientIpTests(unittest.TestCase):
    def test_missing_origin_is_allowed(self):
        self.assertTrue(auth.is_allowed_origin(None, "dash.example.com"))

    def test_matching_origin_and_host(self):
        cases = (
            ("https://dash.example.com", "dash.example.com"),
            ("https://dash.example.com", "dash.example.com:443"),
            ("https://dash.example.com:443", "dash.example.com"),
            ("http://dash.example.com", "dash.example.com"),
            ("http://dash.example.com:8080", "dash.example.com:8080"),
            ("https://dash.example.com", "DASH.example.com"),
        )
        for origin, host in cases:
            with self.subTest(origin=origin, host=host):
                self.assertTrue(auth.is_allowed_origin(origin, host))

    def test_mismatched_or_malformed_origin_is_rejected(self):
        cases = (
            ("https://evil.example", "dash.example.com"),
            ("https://dash.example.com:8443", "dash.example.com"),
            ("https://dash.example.com", "dash.example.com:8443"),
            ("https://dash.example.com:80", "dash.example.com"),
            ("http://dash.example.com:8080", "dash.example.com"),
            ("null", "dash.example.com"),
            ("", "dash.example.com"),
            ("not a url", "dash.example.com"),
            ("https://user:pass@dash.example.com", "dash.example.com"),
            ("https://dash.example.com/path", "dash.example.com"),
            ("https://dash.example.com?x=1", "dash.example.com"),
            ("ftp://dash.example.com", "dash.example.com"),
        )
        for origin, host in cases:
            with self.subTest(origin=origin, host=host):
                self.assertFalse(auth.is_allowed_origin(origin, host))
        self.assertFalse(auth.is_allowed_origin("https://dash.example.com", None))
        self.assertFalse(auth.is_allowed_origin("https://dash.example.com", ""))

    def test_is_secure_request_detects_https_and_proxy_headers(self):
        self.assertTrue(auth.is_secure_request({}, "https"))
        self.assertFalse(auth.is_secure_request({}, "http"))
        self.assertTrue(
            auth.is_secure_request(
                {"x-forwarded-proto": "https, http"}, "http"
            )
        )
        self.assertTrue(
            auth.is_secure_request(
                {"cf-visitor": '{"scheme":"https"}'}, "http"
            )
        )
        self.assertFalse(
            auth.is_secure_request(
                {"cf-visitor": '{"scheme":"http"}'}, "http"
            )
        )
        self.assertFalse(
            auth.is_secure_request(
                {"cf-visitor": "not-json", "x-forwarded-proto": "http"},
                "http",
            )
        )

    def test_session_cookie_settings_for_http_opt_in(self):
        self.assertEqual(
            auth.session_cookie_settings(secure=True, allow_http=False),
            (auth.SESSION_COOKIE_NAME, True),
        )
        self.assertEqual(
            auth.session_cookie_settings(secure=True, allow_http=True),
            (auth.SESSION_COOKIE_NAME, True),
        )
        self.assertEqual(
            auth.session_cookie_settings(secure=False, allow_http=True),
            (auth.INSECURE_SESSION_COOKIE_NAME, False),
        )
        self.assertEqual(
            auth.session_cookie_settings(secure=False, allow_http=False),
            (auth.SESSION_COOKIE_NAME, True),
        )

    def test_client_ip_prefers_cloudflare_header(self):
        self.assertEqual(
            auth.client_ip(
                {"cf-connecting-ip": "203.0.113.5"}, "127.0.0.1"
            ),
            "203.0.113.5",
        )
        self.assertEqual(
            auth.client_ip(
                {"cf-connecting-ip": " 203.0.113.5 , 10.0.0.1"}, "127.0.0.1"
            ),
            "203.0.113.5",
        )
        self.assertEqual(auth.client_ip({}, "10.0.0.2"), "10.0.0.2")
        self.assertEqual(auth.client_ip({}, None), "unknown")


if __name__ == "__main__":
    unittest.main()
