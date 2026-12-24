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


if __name__ == "__main__":
    unittest.main()
