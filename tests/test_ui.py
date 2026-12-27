from __future__ import annotations

import base64
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hinge_auto import ui
from tests.fixtures import FakeDriver


def completed(stdout: str = "", stderr: str = "", code: int = 0):
    return subprocess.CompletedProcess(args=["adb"], returncode=code, stdout=stdout, stderr=stderr)


class ParseDumpTests(unittest.TestCase):
    def test_parses_entities_bounds_centres_and_empty_nodes(self):
        xml = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy rotation="0">
          <node index="0" text="Tom &amp; Jerry&#10;line" content-desc="" bounds="[10,20][110,220]" />
          <node index="0" text="" content-desc="Skip Sofia&#39;s profile" bounds="[0,0][1080,2412]" />
          <node index="0" text="" content-desc="" bounds="[0,0][10,10]" />
          <node index="0" text="No bounds" content-desc="" />
          <node index="0" text="" content-desc="Only desc" bounds="[100,200][300,400]" />
        </hierarchy>
        """
        nodes = ui.parse_dump(xml)
        self.assertEqual(len(nodes), 3)

        first = nodes[0]
        self.assertEqual(first.text, "Tom & Jerry\nline")
        self.assertEqual(first.desc, "")
        self.assertEqual(first.bounds, (10, 20, 110, 220))
        self.assertEqual(first.center, (60, 120))

        second = nodes[1]
        self.assertEqual(second.desc, "Skip Sofia's profile")
        self.assertEqual(second.center, (540, 1206))

        third = nodes[2]
        self.assertEqual(third.desc, "Only desc")
        self.assertEqual(third.center, (200, 300))

    def test_odd_bounds_use_integer_floor_centre(self):
        nodes = ui.parse_dump('<node text="x" bounds="[0,0][3,5]" />')
        self.assertEqual(nodes[0].center, (1, 2))

    def test_keeps_unlabelled_scrollable_containers_only(self):
        xml = (
            '<hierarchy>'
            '<node text="" content-desc="" scrollable="true" '
            'bounds="[60,1464][1020,1692]" />'
            '<node text="" content-desc="" scrollable="false" '
            'bounds="[0,0][10,10]" />'
            '<node text="Age" content-desc="" scrollable="false" '
            'bounds="[96,1542][168,1614]" />'
            '</hierarchy>'
        )
        nodes = ui.parse_dump(xml)
        self.assertEqual(len(nodes), 2)
        container, label = nodes
        self.assertTrue(container.scrollable)
        self.assertEqual(container.labels(), ())
        self.assertEqual(container.bounds, (60, 1464, 1020, 1692))
        self.assertFalse(label.scrollable)


class SerialResolutionTests(unittest.TestCase):
    def test_env_serial_short_circuits_adb(self):
        def fail_runner(*args, **kwargs):  # pragma: no cover - must not be called
            raise AssertionError("adb should not be invoked when ANDROID_SERIAL is set")

        serial = ui.resolve_serial(env={"ANDROID_SERIAL": "my-phone"}, runner=fail_runner)
        self.assertEqual(serial, "my-phone")

    def test_single_online_device_is_selected_and_offline_ignored(self):
        stdout = (
            "List of devices attached\n"
            "1b060eb4\tdevice\n"
            "emulator-5554\toffline\n"
            "unauthorized01\tunauthorized\n"
        )
        with mock.patch(
            "hinge_auto.ui.subprocess.run",
            return_value=completed(stdout=stdout),
        ) as run:
            serial = ui.resolve_serial(env={}, adb_bin="/fake/adb")
        self.assertEqual(serial, "1b060eb4")
        run.assert_called_once_with(
            ["/fake/adb", "devices"], capture_output=True, text=True
        )

    def test_no_online_device_raises(self):
        with mock.patch(
            "hinge_auto.ui.subprocess.run",
            return_value=completed(stdout="List of devices attached\n"),
        ):
            with self.assertRaises(ui.DeviceError):
                ui.resolve_serial(env={}, adb_bin="/fake/adb")

    def test_multiple_online_devices_raise(self):
        with mock.patch(
            "hinge_auto.ui.subprocess.run",
            return_value=completed(
                stdout="List of devices attached\nphone1\tdevice\nphone2\tdevice\n"
            ),
        ):
            with self.assertRaises(ui.DeviceError) as ctx:
                ui.resolve_serial(env={}, adb_bin="/fake/adb")
        self.assertIn("phone1", str(ctx.exception))
        self.assertIn("phone2", str(ctx.exception))

    def test_adb_devices_failure_raises_adb_error(self):
        with mock.patch(
            "hinge_auto.ui.subprocess.run",
            return_value=completed(stderr="daemon not running", code=1),
        ):
            with self.assertRaises(ui.AdbError):
                ui.list_online_devices(adb_bin="/fake/adb")


class ForegroundParsingTests(unittest.TestCase):
    def test_parses_resumed_activity(self):
        output = (
            "ACTIVITY MANAGER ACTIVITIES\n"
            "  topResumedActivity=ActivityRecord{d86a548 u0 co.hinge.app/.ui.AppActivity} t55831}\n"
        )
        self.assertEqual(ui.parse_foreground_package(output), "co.hinge.app")

    def test_parses_current_focus(self):
        output = "  mCurrentFocus=Window{e7e599 u0 com.android.settings/.Settings}\n"
        self.assertEqual(ui.parse_foreground_package(output), "com.android.settings")

    def test_returns_none_when_no_focus_line(self):
        self.assertIsNone(ui.parse_foreground_package("nothing here\n"))


class ScreenSizeParsingTests(unittest.TestCase):
    def test_parse_screen_size_prefers_override_and_rejects_invalid(self):
        self.assertEqual(
            ui.parse_screen_size("Physical size: 540x1200\n"), (540, 1200)
        )
        self.assertEqual(
            ui.parse_screen_size(
                "Physical size: 1080x2400\nOverride size: 540x1200\n"
            ),
            (540, 1200),
        )
        self.assertEqual(
            ui.parse_screen_size("Physical size: 720x1600\n"), (720, 1600)
        )
        self.assertIsNone(ui.parse_screen_size(""))
        self.assertIsNone(ui.parse_screen_size("Physical size: 0x0\n"))
        self.assertIsNone(ui.parse_screen_size("no size here\n"))

    def test_adb_driver_screen_size_runs_wm_size(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            return completed(stdout="Physical size: 540x1200\n")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        self.assertEqual(driver.screen_size(), (540, 1200))
        self.assertEqual(calls[-1][-1], "wm size")


class AdbDriverCommandTests(unittest.TestCase):
    def test_tap_node_and_tap_build_safe_commands(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.tap_node(ui.Node(center=(12, 34)))
        driver.tap(ui.Node(center=(56, 78)))

        self.assertEqual(
            calls[0],
            ["/fake/adb", "-s", "SER", "shell", "input tap 12 34"],
        )
        self.assertEqual(
            calls[1],
            ["/fake/adb", "-s", "SER", "shell", "input tap 56 78"],
        )

    def test_ascii_type_text_uses_adb_keyboard_until_ime_is_restored(self):
        calls = []
        sleeps = []
        previous_ime = "com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME"
        current_ime = [previous_ime]
        xml = (
            '<hierarchy><node text="" content-desc="Edit comment" '
            'bounds="[108,1377][972,1580]" /></hierarchy>'
        )

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command == "settings get secure default_input_method":
                return completed(stdout=current_ime[0] + "\n")
            if command == f"ime set {ui.ADB_KEYBOARD_IME}":
                current_ime[0] = ui.ADB_KEYBOARD_IME
                return completed(stdout="")
            if command == f"ime set {previous_ime}":
                current_ime[0] = previous_ime
                return completed(stdout="")
            if command.startswith("uiautomator dump"):
                return completed(stdout="UI hierchary dumped to: /sdcard/ui.xml\n")
            if command == "/sdcard/ui.xml":
                return completed(stdout=xml)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=sleeps.append
        )
        driver.tap(ui.Node(desc="Edit comment", center=(540, 1278)))
        driver.type_text("Ciao Marco l'italiano\nCome va?")

        payload = base64.b64encode(
            "Ciao Marco l'italiano Come va?".encode("utf-8")
        ).decode("ascii")
        self.assertEqual(
            calls,
            [
                "input tap 540 1278",
                "settings get secure default_input_method",
                f"ime enable {ui.ADB_KEYBOARD_IME}",
                f"ime set {ui.ADB_KEYBOARD_IME}",
                "settings get secure default_input_method",
                "uiautomator dump /sdcard/ui.xml",
                "/sdcard/ui.xml",
                "input tap 540 1478",
                f"am broadcast -a ADB_INPUT_B64 --es msg {payload}",
            ],
        )
        self.assertFalse(any("input text" in call for call in calls))
        self.assertEqual(
            sleeps,
            [
                ui.IME_SWITCH_DELAY_SEC,
                ui.INPUT_FOCUS_DELAY_SEC,
                ui.TEXT_COMMIT_DELAY_SEC,
            ],
        )

        self.assertTrue(driver.restore_ime())
        self.assertEqual(
            calls[-2:],
            [
                f"ime set {previous_ime}",
                "settings get secure default_input_method",
            ],
        )
        self.assertFalse(driver.restore_ime())
        self.assertEqual(
            calls[-2:],
            [
                f"ime set {previous_ime}",
                "settings get secure default_input_method",
            ],
        )

    def test_unicode_type_text_uses_adb_keyboard_until_ime_is_restored(self):
        calls = []
        sleeps = []
        previous_ime = "com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME"
        current_ime = [previous_ime]
        xml = (
            '<hierarchy><node text="" content-desc="Edit comment" '
            'bounds="[108,1377][972,1580]" /></hierarchy>'
        )

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command == "settings get secure default_input_method":
                return completed(stdout=current_ime[0] + "\n")
            if command == f"ime set {ui.ADB_KEYBOARD_IME}":
                current_ime[0] = ui.ADB_KEYBOARD_IME
                return completed(stdout="")
            if command == f"ime set {previous_ime}":
                current_ime[0] = previous_ime
                return completed(stdout="")
            if command.startswith("uiautomator dump"):
                return completed(stdout="UI hierchary dumped to: /sdcard/ui.xml\n")
            if command == "/sdcard/ui.xml":
                return completed(stdout=xml)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=sleeps.append
        )
        driver.tap(ui.Node(desc="Edit comment", center=(540, 1278)))
        driver.type_text("più\nCiao")

        payload = base64.b64encode("più Ciao".encode("utf-8")).decode("ascii")
        self.assertEqual(
            calls,
            [
                "input tap 540 1278",
                "settings get secure default_input_method",
                f"ime enable {ui.ADB_KEYBOARD_IME}",
                f"ime set {ui.ADB_KEYBOARD_IME}",
                "settings get secure default_input_method",
                "uiautomator dump /sdcard/ui.xml",
                "/sdcard/ui.xml",
                "input tap 540 1478",
                f"am broadcast -a ADB_INPUT_B64 --es msg {payload}",
            ],
        )
        self.assertEqual(
            sleeps,
            [
                ui.IME_SWITCH_DELAY_SEC,
                ui.INPUT_FOCUS_DELAY_SEC,
                ui.TEXT_COMMIT_DELAY_SEC,
            ],
        )

    def test_type_text_skips_ime_switch_when_adb_keyboard_active(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args[-1])
            if args[-1] == "settings get secure default_input_method":
                return completed(stdout=ui.ADB_KEYBOARD_IME + "\n")
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.tap(ui.Node(center=(540, 1278)))
        driver.type_text("Ciao")

        payload = base64.b64encode("Ciao".encode("utf-8")).decode("ascii")
        self.assertEqual(
            calls,
            [
                "input tap 540 1278",
                "settings get secure default_input_method",
                f"am broadcast -a ADB_INPUT_B64 --es msg {payload}",
            ],
        )

    def test_type_text_restores_ime_after_broadcast_failure(self):
        calls = []
        previous_ime = "com.example/PreviousIme"
        current_ime = [previous_ime]
        xml = (
            '<hierarchy><node text="" content-desc="Edit comment" '
            'bounds="[108,1377][972,1580]" /></hierarchy>'
        )

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command == "settings get secure default_input_method":
                return completed(stdout=current_ime[0] + "\n")
            if command == f"ime set {ui.ADB_KEYBOARD_IME}":
                current_ime[0] = ui.ADB_KEYBOARD_IME
                return completed(stdout="")
            if command == f"ime set {previous_ime}":
                current_ime[0] = previous_ime
                return completed(stdout="")
            if command.startswith("uiautomator dump"):
                return completed(stdout="UI hierchary dumped to: /sdcard/ui.xml\n")
            if command == "/sdcard/ui.xml":
                return completed(stdout=xml)
            if "ADB_INPUT_B64" in command:
                return completed(stderr="broadcast failed", code=1)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.tap(ui.Node(desc="Edit comment", center=(540, 1278)))
        with self.assertRaises(ui.AdbError):
            driver.type_text("più")

        self.assertIn(f"ime set {previous_ime}", calls)
        self.assertEqual(calls[-2], f"ime set {previous_ime}")
        self.assertEqual(calls[-1], "settings get secure default_input_method")
        self.assertEqual(current_ime[0], previous_ime)
        self.assertEqual(calls.count(f"ime set {ui.ADB_KEYBOARD_IME}"), 1)

    def test_type_text_fails_closed_when_ime_switch_does_not_activate(self):
        calls = []
        previous_ime = "com.example/PreviousIme"

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command == "settings get secure default_input_method":
                return completed(stdout=previous_ime + "\n")
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.tap(ui.Node(desc="Edit comment", center=(540, 1278)))
        with self.assertRaises(ui.AdbError) as ctx:
            driver.type_text("Ciao")

        self.assertIn("IME switch failed", str(ctx.exception))
        self.assertFalse(any("ADB_INPUT_B64" in call for call in calls))
        self.assertEqual(calls[-2], f"ime set {previous_ime}")
        self.assertGreater(
            calls.count("settings get secure default_input_method"), 2
        )

    def test_type_text_fails_closed_when_field_disappears(self):
        calls = []
        previous_ime = "com.example/PreviousIme"
        current_ime = [previous_ime]
        xml = "<hierarchy></hierarchy>"

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command == "settings get secure default_input_method":
                return completed(stdout=current_ime[0] + "\n")
            if command == f"ime set {ui.ADB_KEYBOARD_IME}":
                current_ime[0] = ui.ADB_KEYBOARD_IME
                return completed(stdout="")
            if command == f"ime set {previous_ime}":
                current_ime[0] = previous_ime
                return completed(stdout="")
            if command.startswith("uiautomator dump"):
                return completed(stdout="UI hierchary dumped to: /sdcard/ui.xml\n")
            if command == "/sdcard/ui.xml":
                return completed(stdout=xml)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.tap(ui.Node(desc="Edit comment", center=(540, 1278)))
        with self.assertRaises(ui.AdbError):
            driver.type_text("più")

        self.assertIn(f"ime set {previous_ime}", calls)
        self.assertEqual(current_ime[0], previous_ime)
        self.assertFalse(any("ADB_INPUT_B64" in call for call in calls))

    def test_type_text_fails_closed_when_current_ime_unknown(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args[-1])
            return completed(stdout="null\n")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.tap(ui.Node(center=(540, 1278)))
        with self.assertRaises(ui.AdbError):
            driver.type_text("più")

        self.assertEqual(
            calls,
            ["input tap 540 1278", "settings get secure default_input_method"],
        )

    def test_type_text_without_last_tap_skips_refocus_after_ime_switch(self):
        calls = []
        previous_ime = "com.example/PreviousIme"
        current_ime = [previous_ime]

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command == "settings get secure default_input_method":
                return completed(stdout=current_ime[0] + "\n")
            if command == f"ime set {ui.ADB_KEYBOARD_IME}":
                current_ime[0] = ui.ADB_KEYBOARD_IME
                return completed(stdout="")
            if command == f"ime set {previous_ime}":
                current_ime[0] = previous_ime
                return completed(stdout="")
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.type_text("3331234567")

        payload = base64.b64encode(b"3331234567").decode("ascii")
        self.assertEqual(
            calls,
            [
                "settings get secure default_input_method",
                f"ime enable {ui.ADB_KEYBOARD_IME}",
                f"ime set {ui.ADB_KEYBOARD_IME}",
                "settings get secure default_input_method",
                f"am broadcast -a ADB_INPUT_B64 --es msg {payload}",
            ],
        )
        self.assertTrue(driver.restore_ime())
        self.assertEqual(
            calls[-2:],
            [
                f"ime set {previous_ime}",
                "settings get secure default_input_method",
            ],
        )

    def test_dump_drops_stale_last_tap_when_field_is_on_a_new_screen(self):
        calls = []
        previous_ime = "com.example/PreviousIme"
        current_ime = [previous_ime]
        dump_xml = [
            '<hierarchy><node text="Continue" bounds="[0,0][100,100]" /></hierarchy>',
        ]

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command == "settings get secure default_input_method":
                return completed(stdout=current_ime[0] + "\n")
            if command == f"ime set {ui.ADB_KEYBOARD_IME}":
                current_ime[0] = ui.ADB_KEYBOARD_IME
                return completed(stdout="")
            if command == f"ime set {previous_ime}":
                current_ime[0] = previous_ime
                return completed(stdout="")
            if command.startswith("uiautomator dump"):
                return completed(stdout="UI hierchary dumped to: /sdcard/ui.xml\n")
            if command == "/sdcard/ui.xml":
                return completed(stdout=dump_xml.pop(0))
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.tap(ui.Node(text="Sign in with Phone Number", center=(50, 50)))
        driver.dump()
        driver.type_text("3331234567")

        payload = base64.b64encode(b"3331234567").decode("ascii")
        self.assertEqual(calls.count("uiautomator dump /sdcard/ui.xml"), 1)
        self.assertIn(
            f"am broadcast -a ADB_INPUT_B64 --es msg {payload}", calls
        )

    def test_get_zen_mode_parses_supported_values_and_treats_null_as_off(self):
        for raw, expected in (
            ("0\n", 0),
            ("1\n", 1),
            ("2\n", 2),
            ("3\n", 3),
            ("null\n", 0),
            ("", 0),
            ("  2  \n", 2),
        ):
            with self.subTest(raw=raw):
                calls = []

                def runner(args, **kwargs):
                    calls.append(args)
                    return completed(stdout=raw)

                driver = ui.AdbDriver(
                    "SER",
                    adb_bin="/fake/adb",
                    runner=runner,
                    sleep=lambda _: None,
                )
                self.assertEqual(driver.get_zen_mode(), expected)
                self.assertEqual(
                    calls,
                    [
                        [
                            "/fake/adb",
                            "-s",
                            "SER",
                            "shell",
                            "settings get global zen_mode",
                        ]
                    ],
                )

    def test_get_zen_mode_rejects_invalid_and_unsupported_values(self):
        for raw in ("abc\n", "4\n", "-1\n", "2.5\n"):
            with self.subTest(raw=raw):
                driver = ui.AdbDriver(
                    "SER",
                    adb_bin="/fake/adb",
                    runner=lambda args, _raw=raw, **kwargs: completed(stdout=_raw),
                    sleep=lambda _: None,
                )
                with self.assertRaises(ui.AdbError):
                    driver.get_zen_mode()

    def test_set_zen_mode_maps_each_mode_to_set_dnd_argument(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        for mode in (0, 1, 2, 3):
            driver.set_zen_mode(mode)
        self.assertEqual(
            [call[-1] for call in calls],
            [
                "cmd notification set_dnd off",
                "cmd notification set_dnd priority",
                "cmd notification set_dnd none",
                "cmd notification set_dnd alarms",
            ],
        )
        self.assertTrue(all(call[:4] == ["/fake/adb", "-s", "SER", "shell"] for call in calls))

    def test_set_zen_mode_rejects_unsupported_mode_without_running_command(self):
        calls = []

        def runner(args, **kwargs):  # pragma: no cover - must not be called
            calls.append(args)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        for mode in (4, -1, "2", None, True):
            with self.subTest(mode=mode):
                with self.assertRaises(ui.AdbError):
                    driver.set_zen_mode(mode)  # type: ignore[arg-type]
        self.assertEqual(calls, [])

    def test_zen_mode_command_failures_raise_adb_error(self):
        failing = lambda args, **kwargs: completed(stderr="cmd failed", code=1)
        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=failing, sleep=lambda _: None
        )
        with self.assertRaises(ui.AdbError):
            driver.get_zen_mode()
        with self.assertRaises(ui.AdbError):
            driver.set_zen_mode(2)

    def test_swipe_builds_shell_gesture_command(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            return completed(stdout="")

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        driver.swipe((540, 1700), (540, 700), 250)
        driver.swipe((540, 700), (540, 1700))
        self.assertEqual(
            calls[0],
            [
                "/fake/adb",
                "-s",
                "SER",
                "shell",
                "input swipe 540 1700 540 700 250",
            ],
        )
        self.assertEqual(
            calls[1],
            [
                "/fake/adb",
                "-s",
                "SER",
                "shell",
                "input swipe 540 700 540 1700 300",
            ],
        )

    def test_swipe_rejects_negative_duration(self):
        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=lambda *a, **k: completed(), sleep=lambda _: None
        )
        with self.assertRaises(ValueError):
            driver.swipe((540, 1700), (540, 700), -1)

    def test_dump_retries_transient_empty_uiautomator_output(self):
        calls = []
        sleeps = []
        outputs = ["", "", "UI hierchary dumped to: /sdcard/ui.xml\n"]
        xml = '<hierarchy><node text="Ciao" bounds="[0,0][20,40]" /></hierarchy>'

        def runner(args, **kwargs):
            command = args[-1]
            calls.append(command)
            if command.startswith("uiautomator dump"):
                return completed(stdout=outputs.pop(0))
            return completed(stdout=xml)

        driver = ui.AdbDriver(
            "SER",
            adb_bin="/fake/adb",
            runner=runner,
            sleep=sleeps.append,
        )
        nodes = driver.dump()
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0].text, "Ciao")
        self.assertEqual(calls.count("uiautomator dump /sdcard/ui.xml"), 3)
        self.assertEqual(sleeps, [ui.DUMP_RETRY_DELAY_SEC] * 2)

    def test_dump_rejects_failed_uiautomator_dump(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args[-1])
            return completed(
                stdout="ERROR: null root node returned by UiTestAutomationBridge.\n"
            )

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        with self.assertRaises(ui.AdbError) as ctx:
            driver.dump()
        self.assertEqual(calls, ["uiautomator dump /sdcard/ui.xml"])
        self.assertIn("null root node", str(ctx.exception))

    def test_dump_parses_nodes_after_successful_dump(self):
        calls = []
        xml = '<hierarchy><node text="Ciao" bounds="[0,0][20,40]" /></hierarchy>'

        def runner(args, **kwargs):
            calls.append(args[-1])
            if args[-1].startswith("uiautomator dump"):
                return completed(stdout="UI hierchary dumped to: /sdcard/ui.xml\n")
            return completed(stdout=xml)

        driver = ui.AdbDriver(
            "SER", adb_bin="/fake/adb", runner=runner, sleep=lambda _: None
        )
        nodes = driver.dump()
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0].text, "Ciao")
        self.assertEqual(nodes[0].center, (10, 20))
        self.assertEqual(calls, ["uiautomator dump /sdcard/ui.xml", "/sdcard/ui.xml"])

    def test_screenshot_writes_binary_output(self):
        def runner(args, **kwargs):
            return subprocess.CompletedProcess(
                args=args, returncode=0, stdout=b"\x89PNG-bytes", stderr=b""
            )

        driver = ui.AdbDriver("SER", adb_bin="/fake/adb", runner=runner)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "shot.png"
            result = driver.screenshot(target)
            self.assertEqual(result, target)
            self.assertEqual(target.read_bytes(), b"\x89PNG-bytes")


class FakeDriverAccountingTests(unittest.TestCase):
    def test_scroll_gestures_are_distinct_from_action_inputs(self):
        driver = FakeDriver()
        driver.swipe((540, 1700), (540, 700), 300)
        driver.swipe((540, 700), (540, 1700), 300)
        self.assertEqual(driver.scroll_calls, 2)
        self.assertEqual(len(driver.swipes), 2)
        self.assertEqual(driver.input_calls, 0)
        driver.tap(ui.Node(desc="Like prompt"))
        driver.type_text("Ciao")
        driver.keyevent(4)
        self.assertEqual(driver.scroll_calls, 2)
        self.assertEqual(driver.input_calls, 3)


if __name__ == "__main__":
    unittest.main()
