from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from hinge_auto import cli, ranker as ranker_mod, runner, states, ui
from tests.fixtures import (
    FakeDriver,
    FakeRanker,
    discover_nodes,
    limit_nodes,
    option_prompt_nodes,
    photo_prompt_nodes,
    scroll_snapshot,
    text_prompt_nodes,
    unknown_nodes,
    vitals_nodes,
)


class WritingFakeDriver(FakeDriver):
    def screenshot(self, path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG-dummy")
        self.screenshots.append(str(target))
        return str(target)


class ScrollDriver(FakeDriver):
    """FakeDriver that advances to the next scroll snapshot on upward swipes."""

    def __init__(self, snapshots):
        self.snapshots = [list(snapshot) for snapshot in snapshots]
        self.index = 0
        super().__init__(self.snapshots[0], on_swipe=self._on_swipe)

    def _on_swipe(self, driver, start, end, duration_ms):
        if start[1] > end[1]:
            self.index = min(self.index + 1, len(self.snapshots) - 1)
        else:
            self.index = max(self.index - 1, 0)
        driver.nodes = list(self.snapshots[self.index])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_path = self.write_config()

    def write_config(self, **overrides) -> str:
        data = {
            "signals": {"italian_words": ["sono", "cucina"]},
            "openers": ["Ma sei mio padre", "Bel maglione bro"],
            "max_likes": 2,
            "settle_delay_sec": 0.0,
            "timeout_sec": 0.1,
            "poll_interval_sec": 0.05,
            "limit_markers": ["out of likes"],
            "artifacts_dir": str(Path(self.tmp.name) / "artifacts"),
        }
        data.update(overrides)
        path = Path(self.tmp.name) / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def call_main(self, argv, driver_factory, ranker_factory=None):
        if ranker_factory is None:
            fake_ranker = FakeRanker()
            ranker_factory = lambda config: fake_ranker
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(
                argv,
                driver_factory=driver_factory,
                ranker_factory=ranker_factory,
            )
        return code, stdout.getvalue(), stderr.getvalue()

    def test_dry_run_prints_report_and_issues_zero_input(self):
        driver = FakeDriver(discover_nodes())
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Dry run (no device input)", out)
        self.assertIn("Profile: Sofia", out)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Matched signals: sono", out)
        self.assertIn(
            "Opener: Opener generato per Sofia: Il mio posto preferito", out
        )
        self.assertNotIn("Opener: Ma sei mio padre", out)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.screenshots, [])

    def test_dry_run_reports_not_qualified(self):
        driver = FakeDriver(
            discover_nodes(
                name="Alex",
                topic="Weekend plans",
                answer="I love hiking and coffee on weekends.",
            )
        )
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: no", out)
        self.assertIn("Matched signals: (none)", out)
        self.assertEqual(driver.input_calls, 0)

    def test_preflight_foreground_failure_exits_nonzero_without_input(self):
        driver = FakeDriver(discover_nodes(), foreground="com.android.settings")
        code, out, err = self.call_main(
            ["--config", self.config_path], lambda: driver
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Hinge is not in the foreground", err)
        self.assertIn("com.android.settings", err)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.screenshots, [])

    def test_preflight_not_discover_exits_nonzero_without_input(self):
        driver = FakeDriver(unknown_nodes())
        code, out, err = self.call_main(
            ["--config", self.config_path], lambda: driver
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Discover controls are not visible", err)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.screenshots, [])

    def test_device_resolution_failure_exits_nonzero(self):
        def factory():
            raise ui.DeviceError("no online Android device")

        code, out, err = self.call_main(["--config", self.config_path], factory)
        self.assertNotEqual(code, 0)
        self.assertIn("no online Android device", err)

    def test_invalid_config_exits_nonzero_before_touching_device(self):
        bad_path = Path(self.tmp.name) / "bad.json"
        bad_path.write_text(json.dumps({"openers": ["x"]}), encoding="utf-8")

        def factory():  # pragma: no cover - must not be called
            raise AssertionError("driver must not be created for invalid config")

        code, out, err = self.call_main(["--config", str(bad_path)], factory)
        self.assertNotEqual(code, 0)
        self.assertIn("config.signals", err)

    def test_live_run_prints_summary_and_clean_exit_on_limit(self):
        non_qualifying = discover_nodes(
            name="Alex",
            topic="Weekend plans",
            answer="I love hiking and coffee on weekends.",
        )
        driver = FakeDriver(non_qualifying)

        def on_tap(driver, node):
            if states.has_label([node], states.SKIP_PATTERN):
                driver.nodes = limit_nodes()

        driver.on_tap = on_tap
        code, out, err = self.call_main(
            ["--config", self.config_path], lambda: driver
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Profiles seen: 1", out)
        self.assertIn("Skipped: 1", out)
        self.assertIn("Likes sent: 0", out)
        self.assertIn("Stop reason: limit_reached", out)
        self.assertIn("Screenshot:", out)
        self.assertNotIn("Screenshot: (none)", out)
        self.assertEqual(len(driver.screenshots), 1)

    def test_dry_run_scrolls_to_read_below_fold_profile(self):
        first = scroll_snapshot(
            text_prompt_nodes("Weekend plans", "I love hiking.", y=800),
            name="Alex",
        )
        second = scroll_snapshot(
            [
                *text_prompt_nodes("Weekend plans", "I love hiking.", y=200),
                *text_prompt_nodes(
                    "La mia cucina", "Sono felice di cucinare.", y=800
                ),
            ],
            name="Alex",
        )
        driver = ScrollDriver([first, second])
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path], lambda: driver
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Profile: Alex", out)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Matched signals: sono, cucina", out)
        self.assertIn("Extraction: complete", out)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.keys, [])
        self.assertGreater(driver.scroll_calls, 0)
        self.assertEqual(driver.screenshots, [])

    def test_dry_run_reports_overlay_encountered_while_scrolling(self):
        driver = FakeDriver(discover_nodes())

        def on_swipe(driver, start, end, duration_ms):
            driver.nodes = limit_nodes()

        driver.on_swipe = on_swipe
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path], lambda: driver
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Screen: limit_prompt", out)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.scroll_calls, 1)

    def test_inspect_profile_prints_full_content_with_scroll_only_input(self):
        content = [
            *vitals_nodes([("Age", "28"), ("Job", "Engineer")], y=600),
            *text_prompt_nodes(
                "Il mio posto preferito", "Sono curiosa.", y=800
            ),
            *option_prompt_nodes(
                "Due verità", ["Amo la cucina", "Ho un gatto"], y=1000
            ),
            *photo_prompt_nodes("La mia foto", name="Sofia", y=1300),
        ]
        driver = FakeDriver(scroll_snapshot(content, name="Sofia"))
        code, out, err = self.call_main(
            ["--inspect-profile", "--config", self.config_path],
            lambda: driver,
        )
        self.assertEqual(code, 0, err)
        for expected in (
            "Profile inspection (read-only)",
            "Profile: Sofia",
            "Qualified: yes",
            "Matched signals: sono, cucina",
            "Extraction: complete",
            "Vitals: 2",
            "Age: 28",
            "Job: Engineer",
            "Prompts: 3",
            "[text] Il mio posto preferito",
            "Answer: Sono curiosa.",
            "[option] Due verità",
            "Options: Amo la cucina; Ho un gatto",
            "[photo] La mia foto",
            "photo-prompt-1.png",
        ):
            self.assertIn(expected, out)
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.keys, [])
        self.assertEqual(driver.input_calls, 0)
        self.assertGreater(driver.scroll_calls, 0)
        self.assertEqual(len(driver.screenshots), 1)
        screenshot_line = next(
            line for line in out.splitlines() if "Screenshot:" in line
        )
        screenshot_path = Path(screenshot_line.split("Screenshot:", 1)[1].strip())
        self.assertFalse(screenshot_path.exists())

    def test_dry_run_uses_ranked_prompt_for_generated_opener(self):
        self.config_path = self.write_config(
            openers=["Ma sei mio padre", "Bel maglione bro"]
        )
        nodes = scroll_snapshot(
            [
                *text_prompt_nodes("First", "Sono primo.", y=700),
                *text_prompt_nodes(
                    "Second", "Sono secondo e cucino.", y=1000
                ),
            ],
            name="Sofia",
        )
        driver = FakeDriver(nodes)
        fake = FakeRanker(selected_id="p2")
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: fake,
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("Selected prompt: [text] Second", out)
        self.assertIn("Opener: Opener generato per Sofia: Second", out)
        self.assertEqual(len(fake.opener_calls), 1)
        self.assertEqual(
            fake.opener_calls[0]["prompt"].topic,
            "Second",
        )
        self.assertEqual(
            fake.opener_calls[0]["inspiration"],
            ["Ma sei mio padre", "Bel maglione bro"],
        )
        self.assertEqual(driver.input_calls, 0)

    def test_dry_run_unqualified_profile_does_not_call_ranker(self):
        driver = FakeDriver(
            discover_nodes(
                name="Alex",
                topic="Weekend plans",
                answer="I love hiking and coffee on weekends.",
            )
        )
        fake = FakeRanker()
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: fake,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: no", out)
        self.assertEqual(fake.calls, [])
        self.assertEqual(fake.opener_calls, [])

    def test_dry_run_ranking_failure_fails_closed_without_action_input(self):
        driver = FakeDriver(discover_nodes())
        fake = FakeRanker(error=ranker_mod.RankerUnavailable("service down"))
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: fake,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Stop reason: ranking_failed", out)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.opener_calls, [])
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.keys, [])
        self.assertEqual(driver.input_calls, 0)
        self.assertGreater(driver.scroll_calls, 0)

    def test_dry_run_opener_generation_failure_fails_closed(self):
        for error in (
            ranker_mod.RankerUnavailable("service down"),
            ranker_mod.InvalidRankingResult("invalid opener response"),
        ):
            with self.subTest(error=type(error).__name__):
                driver = FakeDriver(discover_nodes())
                fake = FakeRanker(opener_error=error)
                code, out, err = self.call_main(
                    ["--dry-run", "--config", self.config_path],
                    lambda: driver,
                    lambda config: fake,
                )
                self.assertNotEqual(code, 0)
                self.assertIn("Qualified: yes", out)
                self.assertIn("Selected prompt: [text] Il mio posto preferito", out)
                self.assertIn("Stop reason: opener_generation_failed", out)
                self.assertIn("Opener: (none generated)", out)
                self.assertNotIn("Opener: Ma sei mio padre", out)
                self.assertEqual(len(fake.calls), 1)
                self.assertEqual(len(fake.opener_calls), 1)
                self.assertEqual(driver.taps, [])
                self.assertEqual(driver.typed, [])
                self.assertEqual(driver.keys, [])
                self.assertEqual(driver.input_calls, 0)

    def test_dry_run_cleans_photo_captures_after_ranking(self):
        nodes = scroll_snapshot(
            [
                *text_prompt_nodes("Primo", "Sono curiosa.", y=700),
                *photo_prompt_nodes("La mia foto", name="Sofia", y=1000),
            ],
            name="Sofia",
        )
        driver = WritingFakeDriver(nodes)
        fake = FakeRanker(selected_id="p1")
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: fake,
        )
        self.assertEqual(code, 0, err)
        self.assertTrue(driver.screenshots)
        for capture in driver.screenshots:
            path = Path(capture)
            self.assertFalse(path.exists())
            self.assertFalse(path.parent.exists())

    def test_dry_run_max_override_does_not_change_dry_run_behavior(self):
        driver = FakeDriver(discover_nodes())
        code, out, err = self.call_main(
            ["--dry-run", "--max", "1", "--config", self.config_path],
            lambda: driver,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: yes", out)
        self.assertEqual(driver.input_calls, 0)


if __name__ == "__main__":
    unittest.main()
