from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from hinge_auto import login_detect
from hinge_auto.ui import Node


def xml_nodes(*entries: tuple[str, str, str]) -> str:
    """Build a UI dump from (text, content-desc, bounds) tuples."""
    parts = ["<?xml version='1.0' encoding='UTF-8'?><hierarchy>"]
    for text, desc, bounds in entries:
        parts.append(
            f'<node text="{text}" content-desc="{desc}" bounds="{bounds}" />'
        )
    parts.append("</hierarchy>")
    return "".join(parts)


def marker_node(label: str, *, bounds: str = "[100,900][980,1020]") -> str:
    return xml_nodes(("", label, bounds))


class LoginStageClassificationTests(unittest.TestCase):
    def test_every_stage_is_classified_exactly(self):
        expected = {
            "welcome": "Sign in",
            "sign_in_options": "Sign in with Phone Number",
            "phone_entry": "What's your phone number?",
            "sms_code": "Enter your verification code",
            "new_device_notice": (
                "You're on a new device, let's get you verified"
            ),
            "email_code": "We emailed you a verification code",
            "privacy_consent": "We Value Your Privacy",
        }
        for stage, label in expected.items():
            with self.subTest(stage=stage):
                self.assertEqual(
                    login_detect.classify_dump(marker_node(label)),
                    f"login_required:{stage}",
                )

    def test_curly_apostrophe_and_extra_whitespace_still_match(self):
        self.assertEqual(
            login_detect.classify_dump(
                marker_node("What’s   your phone number?")
            ),
            "login_required:phone_entry",
        )

    def test_more_specific_marker_wins_over_welcome_sign_in(self):
        xml = xml_nodes(
            ("Sign in", "", "[100,100][900,200]"),
            ("", "Sign in with Phone Number", "[100,300][900,400]"),
        )
        self.assertEqual(
            login_detect.classify_dump(xml), "login_required:sign_in_options"
        )

    def test_discover_controls_take_precedence_over_login_markers(self):
        for discover_label in (
            "Like photo",
            "Like prompt",
            "Like video prompt",
            "Skip Sofia",
        ):
            with self.subTest(label=discover_label):
                xml = xml_nodes(
                    ("", "Sign in", "[100,100][900,200]"),
                    ("What's your phone number?", "", "[100,300][900,400]"),
                    ("", discover_label, "[100,800][900,900]"),
                )
                self.assertEqual(login_detect.classify_dump(xml), "discover")

    def test_unknown_and_empty_screens_are_other(self):
        self.assertEqual(login_detect.classify_dump(""), "other")
        self.assertEqual(login_detect.classify_dump("<hierarchy></hierarchy>"), "other")
        self.assertEqual(
            login_detect.classify_dump(marker_node("Unexpected dialog")),
            "other",
        )

    def test_phone_marker_without_exact_match_is_other(self):
        self.assertEqual(
            login_detect.classify_dump(
                marker_node("What's your phone number? Continue")
            ),
            "other",
        )


class AnrClassificationTests(unittest.TestCase):
    def test_anr_wait_uses_exact_bounds_midpoint(self):
        xml = xml_nodes(
            ("System UI isn't responding", "", "[0,0][1080,2400]"),
            ("Wait", "", "[100,200][300,400]"),
        )
        self.assertEqual(login_detect.classify_dump(xml), "anr:200 300")

    def test_anr_wait_handles_negative_bounds_with_floor_division(self):
        xml = xml_nodes(
            ("System UI is not responding", "", "[0,0][1080,2400]"),
            ("Wait", "", "[-11,21][5,40]"),
        )
        self.assertEqual(login_detect.classify_dump(xml), "anr:-3 30")

    def test_anr_without_wait_is_other_not_login_required(self):
        xml = xml_nodes(
            ("Hinge keeps stopping", "", "[0,0][1080,2400]"),
            ("", "Sign in", "[100,500][900,600]"),
        )
        self.assertEqual(login_detect.classify_dump(xml), "other")

    def test_anr_dialog_is_never_classified_as_login_required(self):
        xml = xml_nodes(
            ("Hinge isn't responding", "", "[0,0][1080,2400]"),
            ("Wait", "", "[100,200][300,400]"),
            ("Close app", "", "[400,200][700,400]"),
        )
        status = login_detect.classify_dump(xml)
        self.assertEqual(status, "anr:200 300")
        self.assertNotIn("login_required", status)

    def test_node_list_helper_uses_bounds_or_center(self):
        nodes = [
            Node(text="System UI isn't responding", center=(540, 1200)),
            Node(
                text="Wait",
                center=(10, 10),
                bounds=(-11, 21, 5, 40),
            ),
        ]
        self.assertEqual(login_detect.find_anr_wait(nodes), (-3, 30))
        nodes[1] = Node(text="Wait", center=(12, 34))
        self.assertEqual(login_detect.find_anr_wait(nodes), (12, 34))


class ItalyCountryTests(unittest.TestCase):
    def test_combined_and_separate_labels_identify_italy_plus_39(self):
        self.assertTrue(
            login_detect.has_italy_country_code(
                [Node(text="Italy (+39)"), Node(text="Continue")]
            )
        )
        self.assertTrue(
            login_detect.has_italy_country_code(
                [Node(text="Italy"), Node(text="+39")]
            )
        )
        self.assertFalse(
            login_detect.has_italy_country_code(
                [Node(text="France (+33)"), Node(text="Continue")]
            )
        )
        self.assertFalse(
            login_detect.has_italy_country_code(
                [Node(text="Italy"), Node(desc="Country code")]
            )
        )


class PiiFreeOutputTests(unittest.TestCase):
    def test_stage_classification_never_contains_phone_or_email_values(self):
        xml = xml_nodes(
            ("What's your phone number?", "", "[100,500][900,600]"),
            ("+393331234567", "", "[100,700][900,800]"),
            ("mario.rossi@example.com", "", "[100,900][900,1000]"),
        )
        status = login_detect.classify_dump(xml)
        self.assertEqual(status, "login_required:phone_entry")
        self.assertNotIn("393331234567", status)
        self.assertNotIn("mario.rossi", status)
        self.assertNotIn("@", status)

    def test_unknown_screen_with_pii_outputs_only_other(self):
        xml = xml_nodes(
            ("maria@example.it", "", "[100,500][900,600]"),
            ("3331234567", "", "[100,700][900,800]"),
        )
        self.assertEqual(login_detect.classify_dump(xml), "other")

    def test_cli_prints_single_machine_readable_line(self):
        xml = marker_node("We emailed you a verification code")
        stdout = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(xml)), redirect_stdout(stdout):
            code = login_detect.main([])
        self.assertEqual(code, 0)
        self.assertEqual(
            stdout.getvalue(), "login_required:email_code\n"
        )

    def test_cli_rejects_arguments(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), mock.patch("sys.stderr", stderr):
            code = login_detect.main(["extra"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("usage:", stderr.getvalue())

    def test_cli_loads_limit_markers_from_config(self):
        xml = xml_nodes(
            ("Upgrade to Hinge+", "", "[100,500][900,600]"),
            ("", "Like photo", "[100,700][900,800]"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(
                json.dumps({"limit_markers": ["upgrade to hinge+"]}),
                encoding="utf-8",
            )
            stdout = io.StringIO()
            with mock.patch("sys.stdin", io.StringIO(xml)), redirect_stdout(stdout):
                code = login_detect.main(["--config", str(config)])
        self.assertEqual(code, 0)
        self.assertEqual(stdout.getvalue(), "limit_prompt\n")

    def test_cli_reports_invalid_config_without_stdout(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("")), redirect_stdout(stdout):
            with mock.patch("sys.stderr", stderr):
                code = login_detect.main(["--config", "/no/such/config.json"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("error:", stderr.getvalue())


class LimitClassificationTests(unittest.TestCase):
    def test_limit_prompt_takes_precedence_over_discover_and_login(self):
        xml = xml_nodes(
            ("Set more preferences to see people your type", "", "[100,200][900,300]"),
            ("Sign in", "", "[100,500][900,600]"),
            ("", "Like photo", "[100,700][900,800]"),
        )
        self.assertEqual(
            login_detect.classify_dump(xml, ("upgrade to hinge+", "Set more preferences")),
            "limit_prompt",
        )
        self.assertEqual(login_detect.classify_dump(xml), "discover")

    def test_limit_markers_are_case_insensitive_and_ignore_blank_entries(self):
        xml = marker_node("You are out of likes for today")
        self.assertEqual(
            login_detect.classify_dump(xml, ("", "  OUT OF LIKES ")),
            "limit_prompt",
        )
        self.assertEqual(login_detect.classify_dump(xml, ("", "  ")), "other")


if __name__ == "__main__":
    unittest.main()
