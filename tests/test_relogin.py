from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from hinge_auto import relogin, ui


def nodes(*labels: str) -> list[ui.Node]:
    return [
        ui.Node(text=label, center=(540, 200 + index * 120))
        for index, label in enumerate(labels)
    ]


SIGN_IN = nodes("Sign in")
SIGN_IN_OPTIONS = nodes("Sign in with Phone Number")
SIGN_IN_HINT = nodes(
    "Sign in with Phone Number",
    "Use your Google account to verify your phone number",
    "Cancel",
)
PHONE_ENTRY = nodes("What's your phone number?", "Italy (+39)", "Continue")
PHONE_WRONG_COUNTRY = nodes(
    "What's your phone number?", "France (+33)", "Continue"
)
SMS_CODE = nodes("Enter your verification code", "Verify")
NEW_DEVICE = nodes(
    "You're on a new device, let's get you verified", "Enter email code"
)
EMAIL_CODE = nodes("We emailed you a verification code", "Next")
PRIVACY = nodes("We Value Your Privacy", "I accept")
DISCOVER = [ui.Node(desc="Like photo", center=(900, 2100))]


class ScriptedDriver:
    def __init__(
        self,
        initial: list[ui.Node],
        transitions: dict[str, list[ui.Node]] | None = None,
        *,
        type_error: Exception | None = None,
    ) -> None:
        self.nodes = list(initial)
        self.transitions = transitions or {}
        self.type_error = type_error
        self.taps: list[str] = []
        self.typed: list[str] = []
        self.screenshots: list[str] = []
        self.dumps = 0
        self.ime_restores = 0

    def dump(self) -> list[ui.Node]:
        self.dumps += 1
        return list(self.nodes)

    def tap(self, node: ui.Node) -> None:
        self.taps.append(node.label)
        if node.label in self.transitions:
            self.nodes = list(self.transitions[node.label])

    def type_text(self, text: str) -> None:
        if self.type_error is not None:
            raise self.type_error
        self.typed.append(text)

    def screenshot(self, path) -> str:
        self.screenshots.append(str(path))
        return str(path)

    def restore_ime(self) -> bool:
        self.ime_restores += 1
        return True


def happy_driver() -> ScriptedDriver:
    return ScriptedDriver(
        SIGN_IN,
        {
            "Sign in": SIGN_IN_HINT,
            "Cancel": SIGN_IN_OPTIONS,
            "Sign in with Phone Number": PHONE_ENTRY,
            "Continue": SMS_CODE,
            "Verify": NEW_DEVICE,
            "Enter email code": EMAIL_CODE,
            "Next": PRIVACY,
            "I accept": DISCOVER,
        },
    )


class ReloginHappyPathTests(unittest.TestCase):
    def test_complete_phone_login_uses_hidden_codes_and_never_logs_inputs(self):
        driver = happy_driver()
        emitted: list[str] = []
        prompts: list[str] = []
        phone = "3331234567"
        sms_code = "654321"
        email_code = "112233"

        def prompt_input(text: str) -> str:
            prompts.append(text)
            if "privacy" in text.casefold():
                return "yes"
            return phone

        def hidden_prompt(text: str) -> str:
            prompts.append(text)
            return sms_code if "SMS" in text else email_code

        with mock.patch.object(
            relogin.getpass, "getpass", side_effect=hidden_prompt
        ) as hidden:
            result = relogin.relogin(
                driver,
                prompt_input=prompt_input,
                poll_interval=0,
                emit=emitted.append,
            )

        self.assertEqual(result, relogin.LOGGED_IN)
        self.assertEqual(hidden.call_count, 2)
        self.assertEqual(driver.typed, [phone, sms_code, email_code])
        self.assertIn(
            "Sign in with Phone Number",
            driver.taps,
        )
        self.assertIn("Cancel", driver.taps)
        self.assertIn("I accept", driver.taps)
        self.assertEqual(driver.screenshots, [])
        self.assertEqual(driver.ime_restores, 1)
        output = "\n".join(emitted + prompts)
        self.assertIn("Login complete", output)
        for sensitive in (phone, sms_code, email_code):
            self.assertNotIn(sensitive, output)

    def test_already_logged_in_reports_success_exit_0_without_prompts(self):
        driver = ScriptedDriver(DISCOVER)
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = relogin.main([], driver_factory=lambda: driver)
        self.assertEqual(code, 0)
        self.assertIn("Already logged in", stdout.getvalue())
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.screenshots, [])

    def test_privacy_consent_requires_confirmation_before_accepting(self):
        driver = happy_driver()
        # Advance to privacy consent with quick scripted terminal answers.
        answers = iter(
            [
                "3331234567",
                "yes",
            ]
        )
        codes = iter(["654321", "112233"])
        with mock.patch.object(
            relogin.getpass, "getpass", side_effect=lambda _p: next(codes)
        ):
            # Decline at privacy prompt.
            with self.assertRaises(relogin.ReloginError) as ctx:
                relogin.relogin(
                    driver,
                    prompt_input=lambda text: (
                        "no" if "privacy" in text.casefold() else next(answers)
                    ),
                    poll_interval=0,
                    emit=lambda _m: None,
                    screenshot_path="/tmp/relogin-shot.png",
                )
        self.assertIn("not confirmed", str(ctx.exception))
        self.assertNotIn("I accept", driver.taps)
        self.assertEqual(driver.screenshots, ["/tmp/relogin-shot.png"])


class ReloginFailureTests(unittest.TestCase):
    def test_wrong_country_aborts_before_prompting_or_typing(self):
        driver = ScriptedDriver(PHONE_WRONG_COUNTRY)
        prompted = []

        def prompt_input(text: str) -> str:  # pragma: no cover - must not run
            prompted.append(text)
            raise AssertionError("must not prompt for a phone number")

        with self.assertRaises(relogin.ReloginError) as ctx:
            relogin.relogin(
                driver,
                prompt_input=prompt_input,
                poll_interval=0,
                emit=lambda _m: None,
                screenshot_path="/tmp/wrong-country.png",
            )
        self.assertIn("Italy (+39)", str(ctx.exception))
        self.assertEqual(prompted, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.screenshots, ["/tmp/wrong-country.png"])

    def test_unexpected_screen_aborts_without_tapping_and_saves_screenshot(self):
        driver = ScriptedDriver(nodes("Unexpected dialog", "OK"))
        now = [0.0]

        def sleep(delay: float) -> None:
            now[0] += delay

        with self.assertRaises(relogin.ReloginError) as ctx:
            relogin.relogin(
                driver,
                prompt_input=lambda _p: "3331234567",
                sleep=sleep,
                clock=lambda: now[0],
                poll_interval=1.0,
                stage_timeout=2.0,
                emit=lambda _m: None,
                screenshot_path="/tmp/unexpected.png",
            )
        self.assertIn("Unexpected screen", str(ctx.exception))
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.screenshots, ["/tmp/unexpected.png"])

    def test_transient_splash_screen_is_waited_out_then_discover_succeeds(self):
        class SplashDriver(ScriptedDriver):
            def __init__(self) -> None:
                super().__init__(nodes("Launching Hinge..."))
                self.splash_dumps = 2

            def dump(self) -> list[ui.Node]:
                self.dumps += 1
                if self.splash_dumps > 0:
                    self.splash_dumps -= 1
                    return nodes("Launching Hinge...")
                return list(DISCOVER)

        driver = SplashDriver()
        now = [0.0]
        emitted: list[str] = []

        def sleep(delay: float) -> None:
            now[0] += delay

        result = relogin.relogin(
            driver,
            sleep=sleep,
            clock=lambda: now[0],
            poll_interval=1.0,
            stage_timeout=5.0,
            emit=emitted.append,
        )
        self.assertEqual(result, relogin.ALREADY_LOGGED_IN)
        self.assertEqual(driver.taps, [])
        self.assertIn("Already logged in", "\n".join(emitted))

    def test_timeout_when_handled_stage_does_not_advance(self):
        driver = ScriptedDriver(SIGN_IN)
        now = [0.0]

        def sleep(delay: float) -> None:
            now[0] += delay

        with self.assertRaises(relogin.ReloginError) as ctx:
            relogin.relogin(
                driver,
                prompt_input=lambda _p: "yes",
                sleep=sleep,
                clock=lambda: now[0],
                poll_interval=1.0,
                stage_timeout=2.0,
                emit=lambda _m: None,
                screenshot_path="/tmp/timeout.png",
            )
        self.assertIn("Timed out", str(ctx.exception))
        self.assertEqual(driver.taps, ["Sign in"])
        self.assertEqual(driver.screenshots, ["/tmp/timeout.png"])

    def test_cancelled_phone_prompt_aborts_cleanly_without_typing(self):
        driver = ScriptedDriver(PHONE_ENTRY)

        def cancelled(_prompt: str) -> str:
            raise EOFError

        with self.assertRaises(relogin.ReloginError) as ctx:
            relogin.relogin(
                driver,
                prompt_input=cancelled,
                poll_interval=0,
                emit=lambda _m: None,
                screenshot_path="/tmp/cancelled.png",
            )
        self.assertIn("cancelled", str(ctx.exception))
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.screenshots, ["/tmp/cancelled.png"])

    def test_adb_type_error_does_not_leak_phone_number(self):
        phone = "3339876543"
        driver = ScriptedDriver(
            PHONE_ENTRY,
            type_error=ui.AdbError(f"adb input text {phone} failed"),
        )
        with self.assertRaises(relogin.ReloginError) as ctx:
            relogin.relogin(
                driver,
                prompt_input=lambda _p: phone,
                poll_interval=0,
                emit=lambda _m: None,
                screenshot_path="/tmp/type-failed.png",
            )
        self.assertNotIn(phone, str(ctx.exception))
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.screenshots, ["/tmp/type-failed.png"])

    def test_main_reports_failure_and_exit_nonzero(self):
        driver = ScriptedDriver(PHONE_WRONG_COUNTRY)
        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            "os.environ", {"HINGE_LOG_DIR": tmp}, clear=False
        ):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = relogin.main([], driver_factory=lambda: driver)
        self.assertEqual(code, 1)
        self.assertIn("Italy (+39)", stderr.getvalue())
        self.assertIn("screenshot:", stderr.getvalue())
        self.assertEqual(len(driver.screenshots), 1)
        self.assertTrue(driver.screenshots[0].startswith(tmp))


if __name__ == "__main__":
    unittest.main()
