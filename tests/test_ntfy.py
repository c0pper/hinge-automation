from __future__ import annotations

import base64
import io
import os
import socket
import stat
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from hinge_auto import ntfy


class FakeResponse:
    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.closed = False

    def close(self) -> None:
        self.closed = True


class NtfyUrlParsingTests(unittest.TestCase):
    def test_parses_url_decodes_userinfo_and_defaults_to_https(self):
        target = ntfy.parse_ntfy_url(
            "ntfy://alice:p%40ss%3Aword@ntfy.example/casa"
        )
        self.assertEqual(target.endpoint, "https://ntfy.example/casa")
        self.assertEqual(target.topic, "casa")
        expected = base64.b64encode(b"alice:p@ss:word").decode("ascii")
        self.assertEqual(target.auth_header, f"Basic {expected}")

    def test_keeps_explicit_port(self):
        target = ntfy.parse_ntfy_url("ntfy://u:p@ntfy.example:8443/casa")
        self.assertEqual(target.endpoint, "https://ntfy.example:8443/casa")

    def test_repr_never_contains_credentials(self):
        target = ntfy.parse_ntfy_url("ntfy://alice:secretpass@ntfy.example/casa")
        text = repr(target)
        self.assertNotIn("secretpass", text)
        self.assertNotIn("alice", text)
        self.assertNotIn(target.auth_header, text)

    def test_missing_or_invalid_url_parts_are_rejected_without_echo(self):
        invalid_urls = (
            "",
            "   ",
            "https://user:secretpass@ntfy.example/casa",
            "ntfy://ntfy.example/casa",
            "ntfy://user@ntfy.example/casa",
            "ntfy://user:secretpass@/casa",
            "ntfy://user:secretpass@ntfy.example/",
            "ntfy://user:secretpass@ntfy.example/casa/extra",
            "ntfy://user:secretpass@ntfy.example/casa?x=1",
            "ntfy://user:secretpass@ntfy.example/casa#frag",
            "ntfy://user:secretpass@ntfy.example:99999/casa",
            "not a url secretpass",
        )
        for url in invalid_urls:
            with self.subTest(url=url):
                with self.assertRaises(ntfy.NtfyConfigError) as ctx:
                    ntfy.parse_ntfy_url(url)
                self.assertNotIn("secretpass", str(ctx.exception))
                self.assertNotIn("ntfy.example", str(ctx.exception))


class NtfyMessageTests(unittest.TestCase):
    def test_stage_is_allowlisted(self):
        for stage in (
            "welcome",
            "sign_in_options",
            "phone_entry",
            "sms_code",
            "new_device_notice",
            "email_code",
            "privacy_consent",
        ):
            body = ntfy.build_message(stage, host="docker-vm")
            self.assertIn(stage, body)
        for bad in ("", "unknown", "sms_code\nphone", None):
            with self.subTest(stage=bad):
                with self.assertRaises(ntfy.NtfyConfigError):
                    ntfy.build_message(bad, host="docker-vm")  # type: ignore[arg-type]

    def test_message_contains_stage_host_no_likes_and_helper_only(self):
        body = ntfy.build_message("sms_code", host="docker-vm\nspoofed")
        self.assertIn("stage: sms_code", body)
        self.assertIn("Host: docker-vm spoofed", body)
        self.assertIn("No likes were sent", body)
        self.assertIn("scripts/login_hinge_emulator.sh", body)
        self.assertNotIn("ntfy://", body)
        self.assertNotIn("password", body)

    def test_missing_host_uses_sanitized_hostname(self):
        with mock.patch.object(socket, "gethostname", return_value="  vm-101  "):
            body = ntfy.build_message("welcome")
        self.assertIn("Host: vm-101", body)


class NtfyDeliveryTests(unittest.TestCase):
    def test_request_url_auth_headers_and_body(self):
        captured = []

        def opener(request, timeout):
            captured.append((request, timeout))
            return FakeResponse(200)

        url = "ntfy://alice:s%40cret@ntfy.example/casa"
        ntfy.send_notification(
            url, "sms_code", host="docker-vm", timeout=7.5, opener=opener
        )
        self.assertEqual(len(captured), 1)
        request, timeout = captured[0]
        self.assertEqual(timeout, 7.5)
        self.assertEqual(request.full_url, "https://ntfy.example/casa")
        self.assertEqual(request.get_method(), "POST")
        expected_auth = base64.b64encode(b"alice:s@cret").decode("ascii")
        self.assertEqual(request.get_header("Authorization"), f"Basic {expected_auth}")
        self.assertEqual(request.get_header("Title"), ntfy.TITLE)
        self.assertEqual(request.get_header("Priority"), "high")
        self.assertEqual(request.get_header("Tags"), "warning,hinge")
        self.assertEqual(request.get_header("User-agent"), ntfy.USER_AGENT)
        body = request.data.decode("utf-8")
        self.assertIn("stage: sms_code", body)
        self.assertIn("Host: docker-vm", body)
        self.assertIn("No likes were sent", body)
        self.assertNotIn("alice", body)
        self.assertNotIn("s@cret", body)
        self.assertNotIn("ntfy://", body)

    def test_non_2xx_status_is_sanitized_error(self):
        with self.assertRaises(ntfy.NtfyDeliveryError) as ctx:
            ntfy.send_notification(
                "ntfy://alice:secretpass@ntfy.example/casa",
                "welcome",
                opener=lambda request, timeout: FakeResponse(503),
            )
        self.assertIn("503", str(ctx.exception))
        self.assertNotIn("secretpass", str(ctx.exception))
        self.assertNotIn("ntfy.example", str(ctx.exception))

    def test_http_error_is_sanitized(self):
        url = "ntfy://alice:secretpass@ntfy.example/casa"

        def opener(request, timeout):
            fp = io.BytesIO(b"")
            try:
                raise urllib.error.HTTPError(
                    url, 401, "Unauthorized secretpass", {}, fp
                )
            finally:
                fp.close()

        with self.assertRaises(ntfy.NtfyDeliveryError) as ctx:
            ntfy.send_notification(url, "welcome", opener=opener)
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn("secretpass", str(ctx.exception))
        self.assertNotIn("ntfy.example", str(ctx.exception))

    def test_timeout_and_network_errors_are_sanitized(self):
        url = "ntfy://alice:secretpass@ntfy.example/casa"
        cases = (
            (
                urllib.error.URLError(TimeoutError("timed out secretpass")),
                "timed out",
            ),
            (TimeoutError("timed out secretpass"), "timed out"),
            (
                urllib.error.URLError("network secretpass ntfy.example"),
                "network error",
            ),
            (OSError("socket secretpass ntfy.example"), "network error"),
            (RuntimeError("unexpected secretpass"), "delivery failed"),
        )
        for error, expected in cases:
            with self.subTest(error=type(error).__name__):

                def opener(request, timeout, _error=error):
                    raise _error

                with self.assertRaises(ntfy.NtfyDeliveryError) as ctx:
                    ntfy.send_notification(url, "welcome", opener=opener)
                self.assertIn(expected, str(ctx.exception))
                self.assertNotIn("secretpass", str(ctx.exception))
                self.assertNotIn("ntfy.example", str(ctx.exception))

    def test_stage_is_validated_before_opening_connection(self):
        called = []

        def opener(request, timeout):  # pragma: no cover - must not be called
            called.append(request)
            return FakeResponse()

        with self.assertRaises(ntfy.NtfyConfigError):
            ntfy.send_notification(
                "ntfy://alice:secretpass@ntfy.example/casa",
                "unknown",
                opener=opener,
            )
        self.assertEqual(called, [])

    def test_environment_url_not_echoed_by_cli(self):
        secret_url = "ntfy://alice:secretpass@ntfy.example/casa"
        requests = []

        def fake_urlopen(request, timeout):
            requests.append(request)
            return FakeResponse(200)

        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.dict(
            os.environ, {"HINGE_NTFY_URL": secret_url}, clear=False
        ), mock.patch.object(
            ntfy.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = ntfy.main(["--stage", "sms_code"])
        self.assertEqual(code, 0)
        self.assertEqual(len(requests), 1)
        output = stdout.getvalue() + stderr.getvalue()
        self.assertIn("sent", output)
        self.assertNotIn("secretpass", output)
        self.assertNotIn("ntfy://", output)
        self.assertNotIn("ntfy.example", output)


class NtfyConfigLoadingTests(unittest.TestCase):
    def test_environment_takes_precedence_over_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "ntfy.env"
            env_path.write_text(
                "HINGE_NTFY_URL=ntfy://file:filepass@file-host/topic\n",
                encoding="utf-8",
            )
            value = ntfy.load_ntfy_url(
                environ={"HINGE_NTFY_URL": "ntfy://env:envpass@env-host/topic"},
                path=env_path,
            )
        self.assertEqual(value, "ntfy://env:envpass@env-host/topic")

    def test_reads_regular_owned_mode_600_file_with_quotes_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "ntfy.env"
            env_path.write_text(
                "# comment\n"
                "OTHER=ignored\n"
                'HINGE_NTFY_URL="ntfy://user:filepass@host/topic"\n',
                encoding="utf-8",
            )
            os.chmod(env_path, 0o600)
            value = ntfy.load_ntfy_url(environ={}, path=env_path)
        self.assertEqual(value, "ntfy://user:filepass@host/topic")

    def test_missing_file_and_unsafe_file_types_return_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.env"
            self.assertIsNone(ntfy.load_ntfy_url(environ={}, path=missing))

            directory = Path(tmp) / "dir.env"
            directory.mkdir()
            self.assertIsNone(ntfy.load_ntfy_url(environ={}, path=directory))

            target = Path(tmp) / "real.env"
            target.write_text(
                "HINGE_NTFY_URL=ntfy://u:p@host/topic\n", encoding="utf-8"
            )
            link = Path(tmp) / "link.env"
            link.symlink_to(target)
            self.assertIsNone(ntfy.load_ntfy_url(environ={}, path=link))

    def test_file_not_owned_by_current_user_is_rejected(self):
        fake_stat = SimpleNamespace(
            st_mode=stat.S_IFREG | 0o600,
            st_uid=os.getuid() + 1,
        )
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "ntfy.env"
            env_path.write_text(
                "HINGE_NTFY_URL=ntfy://u:p@host/topic\n", encoding="utf-8"
            )
            with mock.patch.object(ntfy.os, "lstat", return_value=fake_stat):
                value = ntfy.load_ntfy_url(environ={}, path=env_path)
        self.assertIsNone(value)

    def test_cli_uses_home_env_file_without_echoing_value_or_argv(self):
        secret_url = "ntfy://alice:secretpass@ntfy.example/casa"
        requests = []

        def fake_urlopen(request, timeout):
            requests.append(request)
            return FakeResponse(200)

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env_dir = home / ".config" / "hinge-autoamation"
            env_dir.mkdir(parents=True)
            env_path = env_dir / "ntfy.env"
            env_path.write_text(
                f"HINGE_NTFY_URL={secret_url}\n", encoding="utf-8"
            )
            os.chmod(env_path, 0o600)
            stdout, stderr = io.StringIO(), io.StringIO()
            old_argv = list(os.sys.argv)
            try:
                os.sys.argv = ["python3 -m hinge_auto.ntfy", "--stage", "sms_code"]
                with mock.patch.dict(
                    os.environ, {}, clear=True
                ), mock.patch(
                    "pathlib.Path.home", return_value=home
                ), mock.patch.object(
                    ntfy.urllib.request, "urlopen", side_effect=fake_urlopen
                ):
                    with redirect_stdout(stdout), redirect_stderr(stderr):
                        code = ntfy.main(["--stage", "sms_code"])
                argv_text = " ".join(os.sys.argv)
            finally:
                os.sys.argv = old_argv
        self.assertEqual(code, 0)
        self.assertEqual(len(requests), 1)
        output = stdout.getvalue() + stderr.getvalue()
        self.assertNotIn("secretpass", output)
        self.assertNotIn("ntfy://", output)
        self.assertNotIn("secretpass", argv_text)
        self.assertNotIn("ntfy://", argv_text)
        expected_auth = base64.b64encode(b"alice:secretpass").decode("ascii")
        self.assertEqual(
            requests[0].get_header("Authorization"), f"Basic {expected_auth}"
        )

    def test_cli_missing_or_invalid_config_is_sanitized(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(ntfy, "load_ntfy_url", return_value=None):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = ntfy.main(["--stage", "sms_code"])
        self.assertEqual(code, 1)
        self.assertIn("not configured", stderr.getvalue())

        secret_url = "ntfy://alice:secretpass@bad host/casa"
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(ntfy, "load_ntfy_url", return_value=secret_url):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = ntfy.main(["--stage", "sms_code"])
        self.assertEqual(code, 1)
        output = stdout.getvalue() + stderr.getvalue()
        self.assertNotIn("secretpass", output)
        self.assertNotIn("ntfy://", output)


class DashboardUrlTests(unittest.TestCase):
    def test_default_dashboard_url_and_root_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.env"
            value = ntfy.load_dashboard_url(environ={}, path=missing)
        self.assertEqual(value, "https://hinge.lainchan.cc/")
        self.assertEqual(
            ntfy.build_dashboard_link(value),
            "https://hinge.lainchan.cc/",
        )

    def test_environment_dashboard_url_takes_precedence_over_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "ntfy.env"
            env_path.write_text(
                "HINGE_DASHBOARD_URL=http://file-host:1111/\n",
                encoding="utf-8",
            )
            os.chmod(env_path, 0o600)
            env_value = ntfy.load_dashboard_url(
                environ={"HINGE_DASHBOARD_URL": "http://env-host:2222/dash"},
                path=env_path,
            )
            file_value = ntfy.load_dashboard_url(
                environ={}, path=env_path
            )
        self.assertEqual(env_value, "http://env-host:2222/dash")
        self.assertEqual(file_value, "http://file-host:1111/")

    def test_invalid_dashboard_override_warns_and_falls_back_sanitized(self):
        warnings = []
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.env"
            value = ntfy.load_dashboard_url(
                environ={
                    "HINGE_DASHBOARD_URL": "ftp://secret-user:secretpass@bad-host/x"
                },
                path=missing,
                warn=warnings.append,
            )
        self.assertEqual(value, "https://hinge.lainchan.cc/")
        self.assertEqual(len(warnings), 1)
        self.assertIn("HINGE_DASHBOARD_URL", warnings[0])
        self.assertNotIn("secret-user", warnings[0])
        self.assertNotIn("secretpass", warnings[0])
        self.assertNotIn("bad-host", warnings[0])

    def test_dashboard_url_validation_accepts_http_https_and_normalizes_path(self):
        self.assertEqual(
            ntfy.normalize_dashboard_url("http://192.168.1.4:5535"),
            "http://192.168.1.4:5535/",
        )
        self.assertEqual(
            ntfy.normalize_dashboard_url("https://dash.example/sub"),
            "https://dash.example/sub",
        )

    def test_dashboard_url_validation_rejects_bad_values_without_echo(self):
        bad_urls = (
            "",
            "ftp://secret-host/",
            "http://user:secretpass@host/",
            "http://host/?x=1",
            "http://host/#frag",
            "http://bad host/",
            "http://host:99999/",
            "not a url secretpass",
        )
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(ntfy.NtfyConfigError) as ctx:
                    ntfy.normalize_dashboard_url(url)
                self.assertNotIn("secret", str(ctx.exception))
                self.assertNotIn("host", str(ctx.exception))

    def test_build_dashboard_link_appends_run_id_and_encodes_it(self):
        base = "https://dash.example/sub"
        self.assertEqual(
            ntfy.build_dashboard_link(
                base, "run-20261224-200000-000000"
            ),
            "https://dash.example/sub?run=run-20261224-200000-000000",
        )
        encoded = ntfy.build_dashboard_link(base, "run id&x=1")
        self.assertEqual(
            encoded,
            "https://dash.example/sub?run=run+id%26x%3D1",
        )

    def test_run_id_from_log_path_accepts_only_run_jsonl_names(self):
        self.assertEqual(
            ntfy.run_id_from_log_path(
                "artifacts/run-20261224-200000-000000.jsonl"
            ),
            "run-20261224-200000-000000",
        )
        self.assertIsNone(ntfy.run_id_from_log_path(None))
        self.assertIsNone(ntfy.run_id_from_log_path(""))
        self.assertIsNone(ntfy.run_id_from_log_path("artifacts/other.jsonl"))
        self.assertIsNone(
            ntfy.run_id_from_log_path(
                "artifacts/run-20261224-200000-000000.txt"
            )
        )
        self.assertIsNone(
            ntfy.run_id_from_log_path("artifacts/run-not-a-timestamp.jsonl")
        )


class RunSummaryMessageTests(unittest.TestCase):
    def make_summary(self, **overrides):
        values = {
            "stop_reason": "max_likes_reached",
            "profiles_seen": 12,
            "qualified": 3,
            "skipped": 9,
            "likes_sent": 3,
            "clean": True,
            "log_path": "artifacts/run-20261224-200000-000000.jsonl",
            "host": "docker-vm",
        }
        values.update(overrides)
        return ntfy.RunSummary(**values)

    def test_clean_summary_title_body_priority_tags_and_click(self):
        link = "http://192.168.1.4:5535/?run=run-20261224-200000-000000"
        message = ntfy.build_summary_message(
            self.make_summary(), dashboard_link=link
        )
        self.assertEqual(message.title, "Hinge run complete: 3 likes sent")
        self.assertEqual(message.priority, "default")
        self.assertEqual(message.tags, "white_check_mark,hinge")
        self.assertEqual(message.click, link)
        self.assertIn("Hinge run finished", message.body)
        self.assertIn("Stop reason: max_likes_reached", message.body)
        self.assertIn("Profiles seen: 12", message.body)
        self.assertIn("Qualified: 3", message.body)
        self.assertIn("Skipped: 9", message.body)
        self.assertIn("Likes sent: 3", message.body)
        self.assertIn("Host: docker-vm", message.body)
        self.assertIn(f"Dashboard: {link}", message.body)

    def test_single_like_uses_singular_title(self):
        message = ntfy.build_summary_message(
            self.make_summary(likes_sent=1),
            dashboard_link="http://192.168.1.4:5535/",
        )
        self.assertEqual(message.title, "Hinge run complete: 1 like sent")

    def test_failure_summary_title_and_presentation(self):
        link = "http://192.168.1.4:5535/?run=run-20261224-200000-000000"
        message = ntfy.build_summary_message(
            self.make_summary(
                stop_reason="qualification_failed",
                clean=False,
                likes_sent=0,
            ),
            dashboard_link=link,
        )
        self.assertEqual(
            message.title, "Hinge run failed: qualification_failed"
        )
        self.assertEqual(message.priority, "high")
        self.assertEqual(message.tags, "warning,hinge")
        self.assertEqual(message.click, link)
        self.assertIn("Stop reason: qualification_failed", message.body)
        self.assertIn("Likes sent: 0", message.body)

    def test_summary_sanitizes_host_stop_reason_and_counts(self):
        message = ntfy.build_summary_message(
            self.make_summary(
                stop_reason="max_likes_reached\nTitle: spoofed",
                host="docker-vm\nspoofed",
                profiles_seen=-2,
                qualified="many",
            ),
            dashboard_link="http://192.168.1.4:5535/",
        )
        self.assertNotIn("\n", message.title)
        self.assertIn("Stop reason: max_likes_reached_Title_spoofed", message.body)
        self.assertIn("Host: docker-vm spoofed", message.body)
        self.assertIn("Profiles seen: 0", message.body)
        self.assertIn("Qualified: 0", message.body)
        self.assertNotIn("Title: spoofed\n", message.body)

    def test_summary_logs_compatibility_failures(self):
        link = "http://192.168.1.4:5535/?run=run-20261224-200000-000000"
        message = ntfy.build_summary_message(
            self.make_summary(compatibility_failures=("timeout",)),
            dashboard_link=link,
        )
        self.assertEqual(message.title, "Hinge run complete: 3 likes sent")
        self.assertEqual(message.priority, "default")
        self.assertEqual(message.tags, "white_check_mark,hinge")
        self.assertIn("Compatibility failure: timeout", message.body)
        self.assertNotIn("Compatibility failures:", message.body)

        many = ntfy.build_summary_message(
            self.make_summary(
                compatibility_failures=("timeout", "unavailable", "timeout")
            ),
            dashboard_link=link,
        )
        self.assertIn(
            "Compatibility failures: timeout x2, service unavailable",
            many.body,
        )

    def test_summary_sanitizes_compatibility_failure_values(self):
        message = ntfy.build_summary_message(
            self.make_summary(
                compatibility_failures=(
                    "timeout\nTitle: spoofed",
                    "secretpass",
                )
            ),
            dashboard_link="http://192.168.1.4:5535/",
        )
        self.assertIn("Compatibility failures: error x2", message.body)
        self.assertNotIn("spoofed", message.title)
        self.assertNotIn("spoofed", message.body)
        self.assertNotIn("secretpass", message.body)

    def test_summary_request_headers_body_and_no_secret_leakage(self):
        target = ntfy.parse_ntfy_url(
            "ntfy://alice:s%40cret@ntfy.example/casa"
        )
        link = "http://192.168.1.4:5535/?run=run-20261224-200000-000000"
        request = ntfy.build_summary_request(
            target,
            self.make_summary(),
            dashboard_link=link,
        )
        self.assertEqual(request.full_url, target.endpoint)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Title"), "Hinge run complete: 3 likes sent")
        self.assertEqual(request.get_header("Priority"), "default")
        self.assertEqual(request.get_header("Tags"), "white_check_mark,hinge")
        self.assertEqual(request.get_header("Click"), link)
        body = request.data.decode("utf-8")
        self.assertIn(f"Dashboard: {link}", body)
        for forbidden in (
            "alice",
            "s@cret",
            "secretpass",
            "ntfy://",
            "Sofia",
            "Opener",
        ):
            self.assertNotIn(forbidden, body)
            self.assertNotIn(forbidden, request.get_header("Title") or "")

    def test_invalid_dashboard_link_is_rejected(self):
        for link in ("", "ftp://host/", "http://user:pass@host/", "http://bad host/"):
            with self.subTest(link=link):
                with self.assertRaises(ntfy.NtfyConfigError):
                    ntfy.build_summary_message(
                        self.make_summary(), dashboard_link=link
                    )


class RunSummaryDeliveryTests(unittest.TestCase):
    def make_summary(self, **overrides):
        values = {
            "stop_reason": "limit_reached",
            "profiles_seen": 4,
            "qualified": 1,
            "skipped": 3,
            "likes_sent": 1,
            "clean": True,
            "log_path": "artifacts/run-20261224-200000-000000.jsonl",
            "host": "docker-vm",
        }
        values.update(overrides)
        return ntfy.RunSummary(**values)

    def test_send_run_summary_uses_env_file_and_click_link(self):
        secret_url = "ntfy://alice:secretpass@ntfy.example/casa"
        captured = []

        def opener(request, timeout):
            captured.append((request, timeout))
            return FakeResponse(200)

        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "ntfy.env"
            env_path.write_text(
                f"HINGE_NTFY_URL={secret_url}\n"
                "HINGE_DASHBOARD_URL=http://file-dashboard:5535\n",
                encoding="utf-8",
            )
            os.chmod(env_path, 0o600)
            warnings = []
            sent = ntfy.send_run_summary(
                self.make_summary(),
                opener=opener,
                timeout=7.5,
                environ={},
                env_path=env_path,
                warn=warnings.append,
            )
        self.assertTrue(sent)
        self.assertEqual(warnings, [])
        self.assertEqual(len(captured), 1)
        request, timeout = captured[0]
        self.assertEqual(timeout, 7.5)
        expected_link = (
            "http://file-dashboard:5535/?run=run-20261224-200000-000000"
        )
        self.assertEqual(request.get_header("Click"), expected_link)
        self.assertIn(f"Dashboard: {expected_link}", request.data.decode("utf-8"))
        self.assertEqual(
            request.get_header("Authorization"),
            "Basic " + base64.b64encode(b"alice:secretpass").decode("ascii"),
        )

    def test_send_run_summary_missing_config_warns_sanitized(self):
        called = []

        def opener(request, timeout):  # pragma: no cover - must not be called
            called.append(request)
            return FakeResponse(200)

        warnings = []
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.env"
            sent = ntfy.send_run_summary(
                self.make_summary(),
                opener=opener,
                environ={},
                env_path=missing,
                warn=warnings.append,
            )
        self.assertFalse(sent)
        self.assertEqual(called, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("not configured", warnings[0])
        self.assertNotIn("ntfy://", warnings[0])

    def test_send_run_summary_invalid_url_warns_sanitized(self):
        warnings = []
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.env"
            sent = ntfy.send_run_summary(
                self.make_summary(),
                environ={
                    "HINGE_NTFY_URL": "ntfy://alice:secretpass@bad host/casa"
                },
                env_path=missing,
                warn=warnings.append,
            )
        self.assertFalse(sent)
        self.assertEqual(len(warnings), 1)
        self.assertIn("failed", warnings[0])
        for forbidden in ("alice", "secretpass", "ntfy://", "bad host"):
            self.assertNotIn(forbidden, warnings[0])

    def test_send_run_summary_delivery_errors_warn_sanitized(self):
        url = "ntfy://alice:secretpass@ntfy.example/casa"
        cases = (
            (FakeResponse(503), "HTTP error 503"),
            (
                urllib.error.URLError(TimeoutError("timed out secretpass")),
                "timed out",
            ),
            (
                OSError("socket secretpass ntfy.example"),
                "network error",
            ),
        )
        for error, expected in cases:
            with self.subTest(expected=expected):
                if isinstance(error, FakeResponse):
                    def opener(request, timeout, _error=error):
                        return _error
                else:
                    def opener(request, timeout, _error=error):
                        raise _error

                warnings = []
                with tempfile.TemporaryDirectory() as tmp:
                    missing = Path(tmp) / "missing.env"
                    sent = ntfy.send_run_summary(
                        self.make_summary(),
                        opener=opener,
                        environ={"HINGE_NTFY_URL": url},
                        env_path=missing,
                        warn=warnings.append,
                    )
                self.assertFalse(sent)
                self.assertEqual(len(warnings), 1)
                self.assertIn(expected, warnings[0])
                for forbidden in ("alice", "secretpass", "ntfy://", "ntfy.example"):
                    self.assertNotIn(forbidden, warnings[0])

    def test_send_run_summary_invalid_dashboard_override_falls_back(self):
        secret_url = "ntfy://alice:secretpass@ntfy.example/casa"
        captured = []

        def opener(request, timeout):
            captured.append(request)
            return FakeResponse(200)

        warnings = []
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.env"
            sent = ntfy.send_run_summary(
                self.make_summary(),
                opener=opener,
                environ={
                    "HINGE_NTFY_URL": secret_url,
                    "HINGE_DASHBOARD_URL": "ftp://bad-host/",
                },
                env_path=missing,
                warn=warnings.append,
            )
        self.assertTrue(sent)
        self.assertEqual(len(captured), 1)
        self.assertEqual(
            captured[0].get_header("Click"),
            "https://hinge.lainchan.cc/?run=run-20261224-200000-000000",
        )
        self.assertEqual(len(warnings), 1)
        self.assertNotIn("bad-host", warnings[0])
        self.assertNotIn("secretpass", warnings[0])


class RunSummaryRunIdLinkTests(unittest.TestCase):
    def _send(self, **overrides):
        secret_url = "ntfy://alice:secretpass@ntfy.example/casa"
        captured = []

        def opener(request, timeout):
            captured.append(request)
            return FakeResponse(200)

        values = {
            "stop_reason": "limit_reached",
            "profiles_seen": 1,
            "qualified": 0,
            "skipped": 1,
            "likes_sent": 0,
            "clean": True,
        }
        values.update(overrides)
        sent = ntfy.send_run_summary(
            ntfy.RunSummary(**values),
            opener=opener,
            environ={"HINGE_NTFY_URL": secret_url},
            warn=lambda message: None,
        )
        self.assertTrue(sent)
        self.assertEqual(len(captured), 1)
        return captured[0]

    def test_explicit_run_id_builds_run_link_without_log_path(self):
        request = self._send(
            run_id="run-20261224-200000-000000",
        )
        expected = (
            "https://hinge.lainchan.cc/?run=run-20261224-200000-000000"
        )
        self.assertEqual(request.get_header("Click"), expected)
        self.assertIn(f"Dashboard: {expected}", request.data.decode("utf-8"))

    def test_explicit_run_id_takes_precedence_over_legacy_log_path(self):
        request = self._send(
            run_id="run-20261223-120000-000000",
            log_path="artifacts/run-20261224-200000-000000.jsonl",
        )
        self.assertEqual(
            request.get_header("Click"),
            "https://hinge.lainchan.cc/?run=run-20261223-120000-000000",
        )

    def test_no_run_id_falls_back_to_dashboard_root(self):
        request = self._send(run_id=None, log_path=None)
        self.assertEqual(
            request.get_header("Click"), "https://hinge.lainchan.cc/"
        )

    def test_invalid_run_id_falls_back_to_log_path_then_root(self):
        request = self._send(
            run_id="not-a-run-id",
            log_path="artifacts/run-20261224-200000-000000.jsonl",
        )
        self.assertEqual(
            request.get_header("Click"),
            "https://hinge.lainchan.cc/?run=run-20261224-200000-000000",
        )
        invalid = self._send(run_id="not-a-run-id", log_path=None)
        self.assertEqual(
            invalid.get_header("Click"), "https://hinge.lainchan.cc/"
        )


if __name__ == "__main__":
    unittest.main()
