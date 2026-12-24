from __future__ import annotations

import re
import unittest

from hinge_auto import progress, ui


class ProgressLogTests(unittest.TestCase):
    def test_emits_timestamp_and_elapsed_prefix(self):
        now = [10.0]
        lines: list[str] = []
        log = progress.ProgressLog(
            emit=lines.append, clock=lambda: now[0]
        )
        log.log("first")
        now[0] = 12.5
        log.log("second")

        self.assertEqual(len(lines), 2)
        self.assertRegex(
            lines[0],
            r"^\[\d\d:\d\d:\d\d \+   0\.0s\] first$",
        )
        self.assertRegex(
            lines[1],
            r"^\[\d\d:\d\d:\d\d \+   2\.5s\] second$",
        )
        self.assertEqual(log.elapsed, 2.5)

    def test_default_emit_writes_to_stderr(self):
        import contextlib
        import io

        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            progress.ProgressLog().log("hello")
        self.assertRegex(
            buffer.getvalue(),
            r"^\[\d\d:\d\d:\d\d \+\s*\d+\.\d+s\] hello\n$",
        )


class CountingDriverTests(unittest.TestCase):
    def test_counts_actions_and_delegates_other_methods(self):
        class Driver:
            def __init__(self):
                self.calls = []

            def dump(self):
                self.calls.append("dump")
                return [ui.Node(text="x")]

            def tap(self, node):
                self.calls.append(("tap", node.label))

            def swipe(self, start, end, duration_ms=300):
                self.calls.append(("swipe", start, end, duration_ms))

            def type_text(self, text):
                self.calls.append(("type", text))

            def keyevent(self, code):
                self.calls.append(("key", code))

            def foreground_package(self):
                return "co.hinge.app"

        raw = Driver()
        counted = progress.CountingDriver(raw)
        self.assertEqual(counted.dump()[0].text, "x")
        counted.tap(ui.Node(desc="Like"))
        counted.swipe((1, 2), (3, 4), 250)
        counted.type_text("Ciao")
        counted.keyevent(4)
        self.assertEqual(counted.foreground_package(), "co.hinge.app")

        self.assertEqual(
            counted.format_counts(),
            "dumps=1, taps=1, swipes=1, typed=1, keys=1",
        )
        self.assertIn(("type", "Ciao"), raw.calls)


class FormatHelpersTests(unittest.TestCase):
    def test_formats_vitals_and_prompts(self):
        from hinge_auto.profile import Profile, Prompt, Vital

        profile = Profile(
            vitals=(Vital("Age", "29"), Vital("Location", "Napoli")),
            prompts=(
                Prompt(kind="text", topic="Weekend", answer="Hiking"),
                Prompt(kind="option", topic="Two truths", options=("A", "B")),
                Prompt(kind="photo", topic="My uniform"),
            ),
        )
        self.assertEqual(
            progress.format_vitals(profile.vitals),
            "Age: 29; Location: Napoli",
        )
        self.assertEqual(
            progress.format_prompts(profile.prompts),
            "[text] Weekend — Hiking; "
            "[option] Two truths (A; B); "
            "[photo] My uniform",
        )
        self.assertEqual(progress.format_vitals(()), "(none)")
        self.assertEqual(progress.format_prompts(()), "(none)")


if __name__ == "__main__":
    unittest.main()
