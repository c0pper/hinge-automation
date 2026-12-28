from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hinge_auto import (
    cli,
    compatibility,
    location,
    ntfy,
    ranker as ranker_mod,
    result_cache,
    runner,
    states,
    stats,
    ui,
)
from tests import db_fixtures
from tests.fixtures import (
    FakeCompatibilityEvaluator,
    FakeDriver,
    FakeQualificationClient,
    FakeQualifier,
    FakeRanker,
    composer_nodes,
    discover_nodes,
    limit_nodes,
    opener_examples_payload,
    option_prompt_nodes,
    photo_prompt_nodes,
    scroll_snapshot,
    send_confirmation_nodes,
    sender_persona_payload,
    text_prompt_nodes,
    unknown_nodes,
    vitals_nodes,
)
from tests.test_replay import FakeWriter, make_profile_record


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


class DndObservingDriver(FakeDriver):
    """FakeDriver that records the active zen mode during swipes and taps."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.zen_modes_at_swipe: list[int] = []
        self.zen_modes_at_tap: list[int] = []

    def swipe(self, start, end, duration_ms=300):
        self.zen_modes_at_swipe.append(self.zen_mode)
        super().swipe(start, end, duration_ms)

    def tap(self, node):
        self.zen_modes_at_tap.append(self.zen_mode)
        super().tap(node)


class RestoreFailDriver(FakeDriver):
    """FakeDriver that fails when DND changes away from total silence."""

    def set_zen_mode(self, mode: int) -> None:
        if self.zen_mode == 2 and mode != 2:
            raise ui.AdbError("restore denied")
        super().set_zen_mode(mode)


class CliComposerFlowDriver(FakeDriver):
    """FakeDriver that walks like -> composer -> confirmation -> next profile."""

    def __init__(self, first_nodes, next_profile_nodes) -> None:
        super().__init__(first_nodes)
        self.next_profile_nodes = list(next_profile_nodes)
        self.on_tap = self._handle_tap

    def _handle_tap(self, driver, node) -> None:
        if states.has_label([node], states.LIKE_PATTERNS):
            driver.nodes = composer_nodes()
        elif states.has_label([node], states.COMPOSER_INPUT_PATTERNS):
            driver.nodes = composer_nodes(with_message=True)
        elif states.has_label([node], states.SEND_PATTERNS):
            driver.nodes = send_confirmation_nodes()
        elif states.has_label([node], states.CONFIRM_SEND_PATTERNS):
            driver.nodes = list(self.next_profile_nodes)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_path = self.write_config()
        summary_patcher = mock.patch.object(
            cli.ntfy, "send_message", return_value=None
        )
        self.default_summary_mock = summary_patcher.start()
        self.addCleanup(summary_patcher.stop)

    def write_config(self, **overrides) -> str:
        data = {
            "qualification": {
                "model": "opencode-go/deepseek-v4.1-flash",
                "timeout_sec": 20.0,
            },
            "compatibility": {
                "model": "opencode-go/deepseek-v4.1-flash",
                "timeout_sec": 20.0,
                "soft": [],
            },
            "openers": opener_examples_payload(),
            "sender": sender_persona_payload(),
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

    def call_main(
        self,
        argv,
        driver_factory,
        ranker_factory=None,
        qualifier_factory=None,
        compatibility_factory=None,
    ):
        if ranker_factory is None:
            fake_ranker = FakeRanker()
            ranker_factory = lambda config: fake_ranker
        if qualifier_factory is None:
            fake_qualifier = FakeQualifier()
            qualifier_factory = lambda config: fake_qualifier
        if compatibility_factory is None:
            fake_compatibility = FakeCompatibilityEvaluator()
            compatibility_factory = lambda config: fake_compatibility
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(
                argv,
                driver_factory=driver_factory,
                ranker_factory=ranker_factory,
                qualifier_factory=qualifier_factory,
                compatibility_factory=compatibility_factory,
            )
        return code, stdout.getvalue(), stderr.getvalue()

    def live_limit_driver(self, driver_cls=FakeDriver):
        non_qualifying = discover_nodes(
            name="Alex",
            topic="Weekend plans",
            answer="I love hiking and coffee on weekends.",
        )
        driver = driver_cls(non_qualifying)

        def on_tap(driver, node):
            if states.has_label([node], states.SKIP_PATTERN):
                driver.nodes = limit_nodes()

        driver.on_tap = on_tap
        return driver

    def mode_requests(self):
        return (
            ("inspect", ["--inspect-profile", "--config", self.config_path]),
            ("dry-run", ["--dry-run", "--config", self.config_path]),
            ("live", ["--config", self.config_path]),
        )

    def test_dry_run_prints_report_and_issues_zero_input(self):
        driver = FakeDriver(
            discover_nodes(
                extra=vitals_nodes([("Lives in", "Somma Vesuviana")], y=600)
            )
        )
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Dry run (no device input)", out)
        self.assertIn("Profile: Sofia", out)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Qualification source: deterministic", out)
        self.assertIn("Location verdict: in_campania", out)
        self.assertIn("Location cues: Lives in: Somma Vesuviana", out)
        self.assertIn("Location evidence: Lives in: Somma Vesuviana", out)
        self.assertIn(
            "Opener: Opener generato per Sofia: Il mio posto preferito", out
        )
        self.assertNotIn("Opener: Ma sei mio padre", out)
        self.assertIn("Mode: dry run", err)
        self.assertIn("Dry run: extracting current profile", err)
        self.assertIn("Profile: Sofia", err)
        self.assertIn("qualified | source=deterministic | verdict=in_campania", err)
        self.assertIn("Profile Sofia: selected", err)
        self.assertIn("reason=", err)
        self.assertIn("Profile Sofia: opener", err)
        self.assertIn("Dry run finished", err)
        self.assertIn("Do Not Disturb", err)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.screenshots, [])
        self.assertEqual(
            list((Path(self.tmp.name) / "artifacts").glob("run-*.jsonl")), []
        )
        self.assertFalse(
            (Path(self.tmp.name) / "artifacts" / "hinge.db").exists()
        )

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
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: no", out)
        self.assertIn("Qualification source: deterministic", out)
        self.assertIn("Location verdict: not_campania", out)
        self.assertIn("Location cues: (none)", out)
        self.assertIn("No Campania residence cues found.", out)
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
        self.assertIn("config.qualification", err)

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
            ["--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Profiles seen: 1", out)
        self.assertIn("Skipped: 1", out)
        self.assertIn("Likes sent: 0", out)
        self.assertIn("Stop reason: limit_reached", out)
        self.assertIn("Screenshot:", out)
        self.assertNotIn("Screenshot: (none)", out)
        self.assertRegex(err, r"\[\d\d:\d\d:\d\d \+\s*\d+\.\d+s\] Mode: live run")
        self.assertIn("Preflight OK", err)
        self.assertIn("Live run started", err)
        self.assertIn("Profile #1 Alex", err)
        self.assertIn("not qualified", err)
        self.assertIn("source=deterministic", err)
        self.assertIn("verdict=not_campania", err)
        self.assertIn("skip confirmed", err)
        self.assertIn("Stop condition: limit_reached", err)
        self.assertIn("Run finished", err)
        self.assertIn("actions: dumps=", err)
        self.assertIn("Do Not Disturb", err)
        self.assertEqual(len(driver.screenshots), 1)
        run_line = next(
            line for line in out.splitlines() if line.startswith("Run ID: ")
        )
        run_id = run_line.split("Run ID: ", 1)[1].strip()
        db_line = next(
            line for line in out.splitlines() if line.startswith("Audit DB: ")
        )
        db_path = Path(db_line.split("Audit DB: ", 1)[1].strip())
        self.assertEqual(
            db_path, Path(self.tmp.name) / "artifacts" / "hinge.db"
        )
        self.assertTrue(db_path.exists())
        self.assertRegex(run_id, r"^run-\d{8}-\d{6}-\d{6}$")
        self.assertEqual(
            list((Path(self.tmp.name) / "artifacts").glob("run-*.jsonl")),
            [],
        )
        record = stats.StatsScanner(
            Path(self.tmp.name) / "artifacts"
        ).get_run(run_id)
        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(
            [profile["status"] for profile in record["profiles"]], ["skipped"]
        )
        self.assertEqual(record["stop_reason"], "limit_reached")

    def test_debug_flag_saves_extra_screenshots_nodes_and_events(self):
        driver = self.live_limit_driver(driver_cls=WritingFakeDriver)
        code, out, err = self.call_main(
            ["--debug", "--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Debug: saving screenshots and UI snapshots", err)

        debug_root = Path(self.tmp.name) / "artifacts" / "debug"
        debug_dirs = [path for path in debug_root.iterdir() if path.is_dir()]
        self.assertEqual(len(debug_dirs), 1)
        events_path = debug_dirs[0] / "events.jsonl"
        self.assertTrue(events_path.exists())
        events = [
            json.loads(line)
            for line in events_path.read_text(encoding="utf-8").splitlines()
        ]
        names = [event["event"] for event in events]
        self.assertIn("preflight", names)
        self.assertTrue(any(name.startswith("before-tap-skip") for name in names))
        self.assertTrue(any(name.startswith("after-tap") for name in names))

        captured = [event for event in events if event.get("screenshot")]
        self.assertGreaterEqual(len(captured), 3)
        for event in captured:
            self.assertTrue(Path(event["screenshot"]).exists(), event)
        before = next(
            event
            for event in captured
            if event["event"].startswith("before-tap-skip")
        )
        self.assertTrue(Path(before["nodes_file"]).exists())
        dumped = json.loads(
            Path(before["nodes_file"]).read_text(encoding="utf-8")
        )
        self.assertTrue(any(node["desc"] == "Skip Alex" for node in dumped))
        self.assertEqual(before["metadata"]["tap"]["desc"], "Skip Alex")

    def test_dry_run_scrolls_to_read_below_fold_profile(self):
        first = scroll_snapshot(
            text_prompt_nodes("Weekend plans", "I love hiking.", y=800),
            name="Alex",
        )
        second = scroll_snapshot(
            [
                *text_prompt_nodes("Weekend plans", "I love hiking.", y=200),
                *text_prompt_nodes(
                    "Dove vivo", "Vivo a Napoli e cucino.", y=800
                ),
            ],
            name="Alex",
        )
        driver = ScrollDriver([first, second])
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Profile: Alex", out)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Qualification source: deterministic", out)
        self.assertIn("Location verdict: in_campania", out)
        self.assertIn("Explicit residence: vivo a Napoli", out)
        self.assertIn("Extraction: complete", out)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.keys, [])
        self.assertGreater(driver.scroll_calls, 0)
        self.assertEqual(driver.screenshots, [])

    def test_dry_run_resets_to_profile_top_when_started_at_bottom(self):
        top = scroll_snapshot(
            [*text_prompt_nodes("La cucina", "Sono curiosa e cucino.", y=700)],
            name="Sofia",
        )
        middle = scroll_snapshot(
            [
                *text_prompt_nodes("La cucina", "Sono curiosa e cucino.", y=200),
                *text_prompt_nodes("Secondo", "Sono secondo.", y=800),
            ],
            name="Sofia",
        )
        bottom = scroll_snapshot([], name="Sofia", include_name=False)
        driver = ScrollDriver([top, middle, bottom])
        driver.index = 2
        driver.nodes = list(bottom)
        fake = FakeRanker()
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: fake,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Selected prompt: [text] La cucina", out)
        self.assertIn("Opener: Opener generato per Sofia: La cucina", out)
        self.assertTrue(driver.swipes)
        self.assertLess(driver.swipes[0][0][1], driver.swipes[0][1][1])
        self.assertEqual(driver.input_calls, 0)

    def test_dry_run_top_reset_failure_fails_closed(self):
        class EndlessScrollDriver(FakeDriver):
            def __init__(self):
                super().__init__(
                    scroll_snapshot(
                        text_prompt_nodes("Iniziale", "Sono qui.", y=700),
                        name="Sofia",
                    ),
                    on_swipe=self._swipe,
                )
                self.count = 0

            def _swipe(self, driver, start, end, duration_ms):
                self.count += 1
                driver.nodes = scroll_snapshot(
                    text_prompt_nodes(
                        f"Topic {self.count}", "Sono qui.", y=700
                    ),
                    name="Sofia",
                )

        driver = EndlessScrollDriver()
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: FakeRanker(),
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Stop reason: profile_top_failed", out)
        self.assertEqual(driver.input_calls, 0)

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
            *vitals_nodes(
                [("Age", "28"), ("Job", "Engineer"), ("Lives in", "Napoli")],
                y=600,
            ),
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
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Mode: profile inspection", err)
        self.assertIn("Inspect: extracting current profile", err)
        self.assertIn("Profile: Sofia", err)
        self.assertIn("qualified | source=deterministic", err)
        self.assertIn("Inspect finished", err)
        for expected in (
            "Profile inspection (read-only)",
            "Profile: Sofia",
            "Qualified: yes",
            "Qualification source: deterministic",
            "Location verdict: in_campania",
            "Location cues: Lives in: Napoli",
            "Location evidence: Lives in: Napoli",
            "Extraction: complete",
            "Vitals: 3",
            "Age: 28",
            "Job: Engineer",
            "Lives in: Napoli",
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
        self.assertEqual(
            list((Path(self.tmp.name) / "artifacts").glob("run-*.jsonl")), []
        )

    def test_dry_run_uses_ranked_prompt_for_generated_opener(self):
        self.config_path = self.write_config()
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
        inspiration = fake.opener_calls[0]["inspiration"]
        self.assertEqual(
            [example.opener for example in inspiration],
            ["Ma sei mio padre", "Bel maglione bro"],
        )
        self.assertEqual([example.kind for example in inspiration], ["text", "photo"])
        self.assertEqual(fake.opener_calls[0]["sender"].gender, "male")
        self.assertEqual(
            fake.opener_calls[0]["sender"].city_or_neighbourhood,
            "Quartieri spagnoli",
        )
        self.assertEqual(
            fake.opener_calls[0]["ranking_reason"], "Test ranker selection."
        )
        self.assertEqual(fake.opener_calls[0]["photo_path"], "")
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
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: no", out)
        self.assertIn("Location verdict: not_campania", out)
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
        fake = FakeRanker(selected_id="p2")
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: fake,
        )
        self.assertEqual(code, 0, err)
        photo_path = fake.opener_calls[0]["photo_path"]
        self.assertTrue(photo_path)
        self.assertTrue(fake.opener_calls[0]["photo_exists"])
        self.assertIn(photo_path, driver.screenshots)
        self.assertTrue(driver.screenshots)
        for capture in driver.screenshots:
            path = Path(capture)
            self.assertFalse(path.exists())
            self.assertFalse(path.parent.exists())

    def test_live_run_without_config_cap_stops_at_limit(self):
        self.config_path = self.write_config(max_likes=None)
        second = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )

        third = discover_nodes(
            name="Alex",
            topic="Weekend plans",
            answer="I love hiking and coffee on weekends.",
        )

        class LimitAfterTwoDriver(FakeDriver):
            def __init__(self):
                super().__init__(discover_nodes())
                self.sequence = [second, third]
                self.on_tap = self._tap

            def _tap(self, driver, node):
                if states.has_label([node], states.LIKE_PATTERNS):
                    driver.nodes = composer_nodes()
                elif states.has_label([node], states.COMPOSER_INPUT_PATTERNS):
                    driver.nodes = composer_nodes(with_message=True)
                elif states.has_label([node], states.SEND_PATTERNS):
                    driver.nodes = send_confirmation_nodes()
                elif states.has_label([node], states.CONFIRM_SEND_PATTERNS):
                    driver.nodes = self.sequence.pop(0)
                elif states.has_label([node], states.SKIP_PATTERN):
                    driver.nodes = limit_nodes()

        driver = LimitAfterTwoDriver()
        qualifier = FakeQualifier(
            results=(
                FakeQualifier().qualify(None),
                FakeQualifier().qualify(None),
                location.QualificationResult(
                    qualified=False,
                    source="deterministic",
                    verdict="not_campania",
                    reason="No Campania residence cues found.",
                ),
            )
        )
        code, out, err = self.call_main(
            ["--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: qualifier,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Stop reason: limit_reached", out)
        self.assertIn("Likes sent: 2", out)
        self.assertIn("Skipped: 1", out)
        self.assertIn("max_likes=unlimited", err)
        self.assertIn("Live run started | max_likes=unlimited", err)
        self.assertEqual(len(driver.typed), 2)

    def test_live_run_explicit_max_overrides_unlimited_config(self):
        self.config_path = self.write_config(max_likes=None)
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        driver = CliComposerFlowDriver(discover_nodes(), next_profile)
        code, out, err = self.call_main(
            ["--max", "1", "--config", self.config_path], lambda: driver
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Stop reason: max_likes_reached", out)
        self.assertIn("Likes sent: 1", out)
        self.assertIn("max_likes=1", err)

    def test_dry_run_max_override_does_not_change_dry_run_behavior(self):
        driver = FakeDriver(discover_nodes())
        code, out, err = self.call_main(
            ["--dry-run", "--max", "1", "--config", self.config_path],
            lambda: driver,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: yes", out)
        self.assertEqual(driver.input_calls, 0)

    def test_dry_run_ambiguous_profile_uses_qualification_model(self):
        driver = FakeDriver(
            discover_nodes(
                name="Sofia",
                topic="Work",
                answer="I work at Federico II.",
            )
        )
        client = FakeQualificationClient(
            FakeQualificationClient.verdict(
                "in_campania",
                evidence=("Works at Federico II in Naples",),
                reason="Indirect residency cue.",
            )
        )
        fake = FakeRanker()
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            lambda config: fake,
            qualifier_factory=lambda config: location.ProfileQualifier(client),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Qualification source: model", out)
        self.assertIn("Location verdict: in_campania", out)
        self.assertIn(
            "Location cues: Campania institution: Federico II", out
        )
        self.assertIn(
            "Location evidence: Works at Federico II in Naples", out
        )
        self.assertIn("Location reason: Indirect residency cue.", out)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["images"], [])
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(driver.input_calls, 0)

    def test_dry_run_model_negative_or_unclear_skips_normally(self):
        for verdict in ("not_campania", "unclear"):
            with self.subTest(verdict=verdict):
                driver = FakeDriver(
                    discover_nodes(
                        name="Alex",
                        topic="Work",
                        answer="I work at Federico II.",
                    )
                )
                client = FakeQualificationClient(
                    FakeQualificationClient.verdict(verdict)
                )
                fake = FakeRanker()
                code, out, err = self.call_main(
                    ["--dry-run", "--config", self.config_path],
                    lambda: driver,
                    lambda config: fake,
                    qualifier_factory=lambda config: location.ProfileQualifier(
                        client
                    ),
                )
                self.assertEqual(code, 0, err)
                self.assertIn("Qualified: no", out)
                self.assertIn("Qualification source: model", out)
                self.assertIn(f"Location verdict: {verdict}", out)
                self.assertNotIn("Stop reason:", out)
                self.assertEqual(fake.calls, [])
                self.assertEqual(fake.opener_calls, [])
                self.assertEqual(len(client.calls), 1)
                self.assertEqual(driver.input_calls, 0)

    def test_dry_run_qualification_model_failure_fails_closed(self):
        failures = (
            FakeQualificationClient(
                error=location.QualifierUnavailable("opencode down")
            ),
            FakeQualificationClient(
                error=location.QualifierTimeout("opencode timed out")
            ),
            FakeQualificationClient("not json"),
        )
        for client in failures:
            with self.subTest(client=client):
                driver = FakeDriver(
                    discover_nodes(
                        name="Sofia",
                        topic="Work",
                        answer="I work at Federico II.",
                    )
                )
                fake = FakeRanker()
                code, out, err = self.call_main(
                    ["--dry-run", "--config", self.config_path],
                    lambda: driver,
                    lambda config: fake,
                    qualifier_factory=lambda config: location.ProfileQualifier(
                        client
                    ),
                )
                self.assertNotEqual(code, 0)
                self.assertIn("Qualified: no", out)
                self.assertIn("Stop reason: qualification_failed", out)
                self.assertEqual(fake.calls, [])
                self.assertEqual(fake.opener_calls, [])
                self.assertEqual(driver.input_calls, 0)
                self.assertEqual(driver.taps, [])
                self.assertEqual(driver.typed, [])

    def test_inspect_deterministic_profile_does_not_call_model(self):
        driver = FakeDriver(
            discover_nodes(
                extra=vitals_nodes([("Lives in", "Vomero, Napoli")], y=600)
            )
        )
        client = FakeQualificationClient(
            error=AssertionError("model must not be called")
        )
        code, out, err = self.call_main(
            ["--inspect-profile", "--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(client),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Qualification source: deterministic", out)
        self.assertIn("Location cues: Lives in: Vomero, Napoli", out)
        self.assertEqual(client.calls, [])
        self.assertEqual(driver.input_calls, 0)

    def test_inspect_ambiguous_profile_uses_qualification_model(self):
        driver = FakeDriver(
            discover_nodes(
                name="Sofia",
                topic="Work",
                answer="I work at Federico II.",
            )
        )
        client = FakeQualificationClient(
            FakeQualificationClient.verdict(
                "in_campania",
                evidence=("Lives near Federico II",),
                reason="Likely Naples residence.",
            )
        )
        code, out, err = self.call_main(
            ["--inspect-profile", "--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(client),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Qualified: yes", out)
        self.assertIn("Qualification source: model", out)
        self.assertIn("Location evidence: Lives near Federico II", out)
        self.assertIn("Location reason: Likely Naples residence.", out)
        self.assertIn("Campania institution: Federico II", out)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["images"], [])
        self.assertEqual(driver.input_calls, 0)

    def test_inspect_qualification_model_failure_reports_failure(self):
        driver = FakeDriver(
            discover_nodes(
                name="Sofia",
                topic="Work",
                answer="I work at Federico II.",
            )
        )
        client = FakeQualificationClient(
            error=location.QualifierUnavailable("opencode down")
        )
        code, out, err = self.call_main(
            ["--inspect-profile", "--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(client),
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Qualified: no", out)
        self.assertIn("Stop reason: qualification_failed", out)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])

    def test_live_run_qualification_failure_exits_nonzero(self):
        driver = FakeDriver(
            discover_nodes(
                name="Sofia",
                topic="Work",
                answer="I work at Federico II.",
            )
        )
        client = FakeQualificationClient("not json")
        code, out, err = self.call_main(
            ["--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(client),
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Stop reason: qualification_failed", out)
        self.assertIn("Likes sent: 0", out)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])

    def test_dry_run_reports_compatibility_rejection_without_ranking(self):
        driver = FakeDriver(discover_nodes())
        fake_ranker = FakeRanker()
        compat = FakeCompatibilityEvaluator(
            verdict="incompatible",
            evidence=("Clear mismatch",),
            reason="Not a fit.",
        )
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            ranker_factory=lambda config: fake_ranker,
            compatibility_factory=lambda config: compat,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Compatibility source: model", out)
        self.assertIn("Compatibility verdict: incompatible", out)
        self.assertIn("Compatibility evidence: Clear mismatch", out)
        self.assertIn("Compatibility reason: Not a fit.", out)
        self.assertEqual(fake_ranker.calls, [])
        self.assertEqual(fake_ranker.opener_calls, [])
        self.assertEqual(driver.input_calls, 0)

    def test_live_compatibility_failure_sends_like_and_reports_in_summary(self):
        self.config_path = self.write_config(max_likes=1)
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        driver = CliComposerFlowDriver(discover_nodes(), next_profile)
        posted = []
        with mock.patch.object(
            cli.ntfy, "send_run_summary", side_effect=posted.append
        ):
            code, out, err = self.call_main(
                ["--config", self.config_path],
                lambda: driver,
                compatibility_factory=lambda config: FakeCompatibilityEvaluator(
                    error=compatibility.CompatibilityTimeout("timed out")
                ),
            )
        self.assertEqual(code, 0, err)
        self.assertIn("Stop reason: max_likes_reached", out)
        self.assertIn("Likes sent: 1", out)
        self.assertIn("Compatibility failure: timeout", out)
        self.assertTrue(driver.typed)
        self.assertEqual(len(posted), 1)
        summary = posted[0]
        self.assertTrue(summary.clean)
        self.assertEqual(summary.stop_reason, "max_likes_reached")
        self.assertEqual(summary.likes_sent, 1)
        self.assertEqual(summary.compatibility_failures, ("timeout",))

    def test_all_modes_enable_dnd_before_scrolling_and_restore(self):
        for label, argv in self.mode_requests():
            with self.subTest(mode=label):
                if label == "live":
                    driver = self.live_limit_driver(DndObservingDriver)
                else:
                    driver = DndObservingDriver(discover_nodes())
                code, out, err = self.call_main(
                    argv,
                    lambda d=driver: d,
                    qualifier_factory=lambda config: location.ProfileQualifier(None),
                )
                self.assertEqual(code, 0, err)
                self.assertEqual(driver.zen_mode_history, [0, 2, 0])
                self.assertEqual(driver.zen_mode, 0)
                self.assertTrue(driver.zen_modes_at_swipe, label)
                self.assertTrue(
                    all(mode == 2 for mode in driver.zen_modes_at_swipe)
                )
                if label == "live":
                    self.assertTrue(driver.zen_modes_at_tap, label)
                    self.assertTrue(
                        all(mode == 2 for mode in driver.zen_modes_at_tap)
                    )

    def test_already_enabled_dnd_is_preserved(self):
        driver = FakeDriver(discover_nodes(), zen_mode=2)
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: driver,
            qualifier_factory=lambda config: location.ProfileQualifier(None),
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(driver.zen_mode, 2)
        self.assertEqual(driver.zen_mode_history, [2])
        self.assertEqual(driver.zen_mode_reads, 1)

    def test_enable_dnd_false_issues_no_dnd_commands_in_any_mode(self):
        self.config_path = self.write_config(enable_dnd=False)
        for label, argv in self.mode_requests():
            with self.subTest(mode=label):
                if label == "live":
                    driver = self.live_limit_driver()
                else:
                    driver = FakeDriver(discover_nodes())
                code, out, err = self.call_main(
                    argv,
                    lambda d=driver: d,
                    qualifier_factory=lambda config: location.ProfileQualifier(None),
                )
                self.assertEqual(code, 0, err)
                self.assertEqual(driver.zen_mode_reads, 0)
                self.assertEqual(driver.zen_mode_history, [0])

    def test_dnd_setup_failure_aborts_before_scrolling_in_all_modes(self):
        for failure in ("get", "set"):
            for label, argv in self.mode_requests():
                with self.subTest(failure=failure, mode=label):
                    driver = FakeDriver(discover_nodes())
                    if failure == "get":
                        driver.fail_get_zen_mode = ui.AdbError("read denied")
                    else:
                        driver.fail_set_zen_mode = ui.AdbError("set denied")
                    code, out, err = self.call_main(
                        argv,
                        lambda d=driver: d,
                        qualifier_factory=lambda config: location.ProfileQualifier(
                            None
                        ),
                    )
                    self.assertNotEqual(code, 0)
                    self.assertIn("Do Not Disturb", err)
                    self.assertEqual(driver.scroll_calls, 0)
                    self.assertEqual(driver.input_calls, 0)
                    self.assertEqual(driver.screenshots, [])
                    self.assertEqual(driver.dump_calls, 1)

    def test_restore_failure_reports_stderr_and_exits_nonzero_in_all_modes(self):
        for label, argv in self.mode_requests():
            with self.subTest(mode=label):
                if label == "live":
                    driver = self.live_limit_driver(RestoreFailDriver)
                else:
                    driver = RestoreFailDriver(discover_nodes())
                code, out, err = self.call_main(
                    argv,
                    lambda d=driver: d,
                    qualifier_factory=lambda config: location.ProfileQualifier(None),
                )
                self.assertNotEqual(code, 0)
                self.assertIn("failed to restore phone Do Not Disturb state", err)
                self.assertEqual(driver.zen_mode, 2)
                self.assertEqual(driver.zen_mode_history, [0, 2])

    def test_preflight_failure_leaves_dnd_untouched(self):
        for nodes, foreground in (
            (discover_nodes(), "com.android.settings"),
            (unknown_nodes(), "co.hinge.app"),
        ):
            with self.subTest(foreground=foreground, nodes=len(nodes)):
                driver = FakeDriver(nodes, foreground=foreground)
                code, out, err = self.call_main(
                    ["--config", self.config_path], lambda: driver
                )
                self.assertNotEqual(code, 0)
                self.assertEqual(driver.zen_mode_reads, 0)
                self.assertEqual(driver.zen_mode_history, [0])
                self.assertEqual(driver.scroll_calls, 0)

    def test_dry_run_then_live_cli_reuses_cached_results(self):
        self.config_path = self.write_config(max_likes=1)
        artifacts = Path(self.tmp.name) / "artifacts"
        inner = FakeRanker(
            opener_error=ranker_mod.RankerUnavailable("opener down")
        )
        wrapped = result_cache.CachedRanker(
            inner,
            result_cache.ModelResultCache(artifacts),
            model="opencode-go/deepseek-v4.1-flash",
        )
        dry_driver = FakeDriver(discover_nodes())
        code, out, err = self.call_main(
            ["--dry-run", "--config", self.config_path],
            lambda: dry_driver,
            lambda config: wrapped,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Stop reason: opener_generation_failed", out)
        self.assertEqual(len(inner.calls), 1)
        self.assertEqual(len(inner.opener_calls), 1)
        self.assertEqual(list(artifacts.glob("run-*.jsonl")), [])

        inner.opener_error = None
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        live_driver = CliComposerFlowDriver(discover_nodes(), next_profile)
        code, out, err = self.call_main(
            ["--config", self.config_path],
            lambda: live_driver,
            lambda config: wrapped,
        )
        self.assertEqual(code, 0, err)
        opener = "Opener generato per Sofia: Il mio posto preferito"
        self.assertIn("Likes sent: 1", out)
        self.assertIn("Stop reason: max_likes_reached", out)
        self.assertIn(opener, err)
        self.assertEqual(live_driver.typed, [opener])
        self.assertEqual(len(inner.calls), 1)
        self.assertEqual(len(inner.opener_calls), 2)
        run_line = next(
            line for line in out.splitlines() if line.startswith("Run ID: ")
        )
        run_id = run_line.split("Run ID: ", 1)[1].strip()
        stored = stats.StatsScanner(
            Path(self.tmp.name) / "artifacts"
        ).get_run(run_id)
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(len(stored["profiles"]), 1)
        profile_record = stored["profiles"][0]
        self.assertEqual(profile_record["status"], "sent")
        self.assertEqual(profile_record["opener"], opener)
        self.assertEqual(
            profile_record["selected_prompt"]["topic"],
            "Il mio posto preferito",
        )
        self.assertEqual(
            profile_record["ranking"]["order"][0]["topic"],
            "Il mio posto preferito",
        )
        self.assertEqual(profile_record["ranking"]["reason"], "Test ranker selection.")


    def test_live_run_sends_clean_summary_for_limit_reached(self):
        posted = []
        driver = self.live_limit_driver()
        with mock.patch.object(
            cli.ntfy, "send_run_summary", side_effect=posted.append
        ):
            code, out, err = self.call_main(
                ["--config", self.config_path],
                lambda: driver,
                qualifier_factory=lambda config: location.ProfileQualifier(None),
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(len(posted), 1)
        summary = posted[0]
        self.assertIsInstance(summary, ntfy.RunSummary)
        self.assertEqual(summary.stop_reason, "limit_reached")
        self.assertTrue(summary.clean)
        self.assertEqual(summary.profiles_seen, 1)
        self.assertEqual(summary.qualified, 0)
        self.assertEqual(summary.skipped, 1)
        self.assertEqual(summary.likes_sent, 0)
        self.assertIsNone(summary.log_path)
        self.assertIsNotNone(summary.run_id)
        self.assertRegex(
            summary.run_id, r"^run-\d{8}-\d{6}-\d{6}$"
        )

    def test_live_run_sends_clean_summary_for_max_likes_reached(self):
        self.config_path = self.write_config(max_likes=1)
        posted = []
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        driver = CliComposerFlowDriver(discover_nodes(), next_profile)
        with mock.patch.object(
            cli.ntfy, "send_run_summary", side_effect=posted.append
        ):
            code, out, err = self.call_main(
                ["--config", self.config_path],
                lambda: driver,
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(len(posted), 1)
        summary = posted[0]
        self.assertEqual(summary.stop_reason, "max_likes_reached")
        self.assertTrue(summary.clean)
        self.assertEqual(summary.profiles_seen, 1)
        self.assertEqual(summary.likes_sent, 1)

    def test_live_run_sends_failure_summary_notification(self):
        posted = []
        driver = FakeDriver(
            discover_nodes(
                name="Sofia",
                topic="Work",
                answer="I work at Federico II.",
            )
        )
        client = FakeQualificationClient("not json")
        with mock.patch.object(
            cli.ntfy, "send_run_summary", side_effect=posted.append
        ):
            code, out, err = self.call_main(
                ["--config", self.config_path],
                lambda: driver,
                qualifier_factory=lambda config: location.ProfileQualifier(client),
            )
        self.assertNotEqual(code, 0)
        self.assertEqual(len(posted), 1)
        summary = posted[0]
        self.assertEqual(summary.stop_reason, "qualification_failed")
        self.assertFalse(summary.clean)
        self.assertEqual(summary.likes_sent, 0)
        self.assertIsNone(summary.log_path)
        self.assertIsNotNone(summary.run_id)

    def test_dry_run_and_inspect_send_no_summary_notification(self):
        for label, argv in (
            ("dry-run", ["--dry-run", "--config", self.config_path]),
            ("inspect", ["--inspect-profile", "--config", self.config_path]),
        ):
            with self.subTest(mode=label):
                driver = FakeDriver(discover_nodes())
                with mock.patch.object(
                    cli.ntfy, "send_run_summary"
                ) as send_mock:
                    self.call_main(
                        argv,
                        lambda: driver,
                        qualifier_factory=lambda config: location.ProfileQualifier(
                            None
                        ),
                    )
                send_mock.assert_not_called()

    def test_preflight_failure_sends_no_summary_notification(self):
        driver = FakeDriver(unknown_nodes())
        with mock.patch.object(cli.ntfy, "send_run_summary") as send_mock:
            code, out, err = self.call_main(
                ["--config", self.config_path], lambda: driver
            )
        self.assertNotEqual(code, 0)
        send_mock.assert_not_called()

    def test_uncaught_exception_sends_no_summary_notification(self):
        driver = FakeDriver(discover_nodes())
        with mock.patch.object(
            cli.runner, "run", side_effect=RuntimeError("boom")
        ), mock.patch.object(cli.ntfy, "send_run_summary") as send_mock:
            with self.assertRaises(RuntimeError):
                self.call_main(
                    ["--config", self.config_path], lambda: driver
                )
        send_mock.assert_not_called()

    def test_summary_config_warning_is_sanitized_and_keeps_exit_code(self):
        driver = self.live_limit_driver()
        with mock.patch.object(cli.ntfy, "load_ntfy_url", return_value=None):
            code, out, err = self.call_main(
                ["--config", self.config_path],
                lambda: driver,
                qualifier_factory=lambda config: location.ProfileQualifier(None),
            )
        self.assertEqual(code, 0, err)
        self.assertIn("Summary", out)
        self.assertIn("Stop reason: limit_reached", out)
        self.assertIn("ntfy: HINGE_NTFY_URL is not configured", err)
        self.assertIn("run summary notification skipped", err)

    def test_summary_delivery_failure_is_sanitized_and_keeps_failure_exit(self):
        driver = FakeDriver(
            discover_nodes(
                name="Sofia",
                topic="Work",
                answer="I work at Federico II.",
            )
        )
        client = FakeQualificationClient("not json")
        secret_url = "ntfy://alice:secretpass@ntfy.example/casa"
        with mock.patch.object(
            cli.ntfy, "load_ntfy_url", return_value=secret_url
        ), mock.patch.object(
            cli.ntfy,
            "send_message",
            side_effect=ntfy.NtfyDeliveryError("ntfy network error"),
        ):
            code, out, err = self.call_main(
                ["--config", self.config_path],
                lambda: driver,
                qualifier_factory=lambda config: location.ProfileQualifier(client),
            )
        self.assertNotEqual(code, 0)
        self.assertIn("Summary", out)
        self.assertIn("Stop reason: qualification_failed", out)
        self.assertIn("run summary notification failed (ntfy network error)", err)
        for forbidden in ("alice", "secretpass", "ntfy://", "ntfy.example"):
            self.assertNotIn(forbidden, out)
            self.assertNotIn(forbidden, err)

    def test_unexpected_summary_error_is_sanitized_and_best_effort(self):
        driver = self.live_limit_driver()
        with mock.patch.object(
            cli.ntfy,
            "send_run_summary",
            side_effect=RuntimeError("secretpass leaked"),
        ):
            code, out, err = self.call_main(
                ["--config", self.config_path],
                lambda: driver,
                qualifier_factory=lambda config: location.ProfileQualifier(None),
            )
        self.assertEqual(code, 0, err)
        self.assertIn("Summary", out)
        self.assertIn("Stop reason: limit_reached", out)
        self.assertIn("ntfy: run summary notification failed", err)
        self.assertNotIn("secretpass", err)

    def test_migrate_artifacts_command_imports_legacy_logs_and_cache(self):
        legacy_dir = Path(self.tmp.name) / "legacy"
        legacy_dir.mkdir()
        stamp = "20261223-120000-000000"
        log_path = legacy_dir / f"run-{stamp}.jsonl"
        records = [
            {
                "record": "profile",
                "sequence": 1,
                "profile_name": "Sofia",
                "vitals": [],
                "prompts": [],
                "extraction": {"complete": True, "scrolls": 1},
                "qualification": None,
                "compatibility": None,
                "ranking": None,
                "selected_prompt": None,
                "opener": "Ciao",
                "status": "sent",
            },
            {
                "record": "run",
                "profiles_seen": 1,
                "qualified": 1,
                "skipped": 0,
                "likes_sent": 1,
                "stop_reason": "max_likes_reached",
                "screenshot_path": None,
            },
        ]
        log_path.write_text(
            "\n".join(json.dumps(record) for record in records) + "\n",
            encoding="utf-8",
        )
        cache_dir = legacy_dir / "model-cache" / "v1" / "opener"
        cache_dir.mkdir(parents=True)
        cache_key = "a" * 64
        (cache_dir / f"{cache_key}.json").write_text(
            json.dumps({"opener": "Cached"}), encoding="utf-8"
        )
        original_log = log_path.read_bytes()
        original_mtime = log_path.stat().st_mtime_ns
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(
                ["migrate-artifacts", "--artifacts-dir", str(legacy_dir)]
            )
        self.assertEqual(code, 0, stderr.getvalue())
        summary = stdout.getvalue()
        self.assertIn("Imported runs: 1", summary)
        self.assertIn("profiles: 1", summary)
        self.assertIn("cache entries: 1", summary)
        self.assertIn("skipped: 0", summary)
        self.assertIn(str(legacy_dir / "hinge.db"), summary)
        self.assertTrue((legacy_dir / "hinge.db").is_file())
        self.assertEqual(log_path.read_bytes(), original_log)
        self.assertEqual(log_path.stat().st_mtime_ns, original_mtime)

    def test_migrate_artifacts_uses_config_artifacts_dir_and_db_override(self):
        config_artifacts = Path(self.tmp.name) / "artifacts"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(
                ["migrate-artifacts", "--config", self.config_path]
            )
        self.assertEqual(code, 0, stderr.getvalue())
        self.assertTrue((config_artifacts / "hinge.db").is_file())

        legacy_dir = Path(self.tmp.name) / "legacy-db-override"
        legacy_dir.mkdir()
        custom_db = Path(self.tmp.name) / "custom" / "artifacts.db"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(
                [
                    "migrate-artifacts",
                    "--artifacts-dir",
                    str(legacy_dir),
                    "--db-path",
                    str(custom_db),
                ]
            )
        self.assertEqual(code, 0, stderr.getvalue())
        self.assertTrue(custom_db.is_file())
        self.assertFalse((legacy_dir / "hinge.db").exists())


class ReplayCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.config_path = self.write_config()

    def write_config(self) -> str:
        data = {
            "qualification": {
                "model": "test-model",
                "timeout_sec": 20.0,
            },
            "compatibility": {
                "model": "test-model",
                "timeout_sec": 20.0,
                "soft": [],
            },
            "openers": opener_examples_payload(),
            "sender": sender_persona_payload(),
            "artifacts_dir": str(self.artifacts),
            "ranker_model": "test-model",
            "ranker_timeout_sec": 12.0,
        }
        path = Path(self.tmp.name) / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_replay_cli_runs_without_device_and_keeps_snapshot_unchanged(self):
        db_fixtures.seed_records(
            self.artifacts,
            "20261224-100000-000000",
            [make_profile_record(1, "Sofia")],
        )
        db_path = db_fixtures.database_path(self.artifacts)
        before = db_path.read_bytes()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(
            cli.replay_mod,
            "_writer_for_config",
            return_value=FakeWriter(["Nuovo opener"]),
        ), mock.patch.object(
            cli,
            "_default_driver_factory",
            side_effect=AssertionError("device factory must not be used"),
        ), mock.patch.object(
            cli.runner,
            "preflight",
            side_effect=AssertionError("preflight must not be used"),
        ), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(
                [
                    "replay-openers",
                    "--config",
                    self.config_path,
                    "--db-path",
                    str(db_path),
                    "--count",
                    "7",
                ]
            )
        self.assertEqual(code, 0, stderr.getvalue())
        out = stdout.getvalue()
        self.assertIn("Replay: selected 1 of requested 7", out)
        self.assertIn("Replay shortfall: 6", out)
        self.assertIn("Review:", out)
        self.assertIn("Answer key:", out)
        self.assertIn("No likes were sent", out)
        self.assertEqual(db_path.read_bytes(), before)
        review_files = list(
            (self.artifacts / "opener-replay").glob("*/review.md")
        )
        key_files = list(
            (self.artifacts / "opener-replay").glob("*/key.json")
        )
        self.assertEqual(len(review_files), 1)
        self.assertEqual(len(key_files), 1)

    def test_replay_cli_requires_db_path_and_positive_count(self):
        for argv, expected in (
            (["replay-openers", "--config", self.config_path], "the following arguments are required: --db-path"),
            (
                [
                    "replay-openers",
                    "--config",
                    self.config_path,
                    "--db-path",
                    str(self.artifacts / "missing.db"),
                    "--count",
                    "0",
                ],
                "--count must be at least 1",
            ),
        ):
            with self.subTest(argv=argv):
                stdout = io.StringIO()
                stderr = io.StringIO()
                with mock.patch.object(
                    cli,
                    "_default_driver_factory",
                    side_effect=AssertionError("device factory must not be used"),
                ), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    code = cli.main(argv)
                self.assertEqual(code, 2)
                self.assertIn(expected, stderr.getvalue())

    def test_replay_cli_missing_snapshot_fails_without_writer_or_device(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(
            cli.replay_mod,
            "_writer_for_config",
            side_effect=AssertionError("writer must not be built"),
        ), mock.patch.object(
            cli,
            "_default_driver_factory",
            side_effect=AssertionError("device factory must not be used"),
        ), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(
                [
                    "replay-openers",
                    "--config",
                    self.config_path,
                    "--db-path",
                    str(self.artifacts / "missing.db"),
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("does not exist", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
