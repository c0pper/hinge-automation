from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from hinge_auto import location
from hinge_auto import ranker as ranker_mod
from hinge_auto import runner, states
from tests.fixtures import (
    FakeDriver,
    FakeQualificationClient,
    FakeQualifier,
    FakeRanker,
    composer_nodes,
    discover_nodes,
    limit_nodes,
    photo_prompt_nodes,
    scroll_snapshot,
    send_confirmation_nodes,
    text_prompt_nodes,
    unknown_nodes,
    vitals_nodes,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def make_config(**overrides) -> runner.Config:
    values = dict(
        qualification=runner.QualificationConfig(
            model="opencode-go/deepseek-v4.1-flash", timeout_sec=20.0
        ),
        openers=["Ma sei mio padre", "Bel maglione bro"],
        max_likes=5,
        settle_delay_sec=0.0,
        timeout_sec=1.0,
        poll_interval_sec=0.5,
        limit_markers=["out of likes"],
        artifacts_dir="artifacts",
    )
    values.update(overrides)
    return runner.Config(**values)


class ComposerFlowDriver(FakeDriver):
    """FakeDriver that walks like -> composer -> confirmation -> next profile."""

    def __init__(self, first_nodes, next_profile_nodes, *, include_confirm=True) -> None:
        super().__init__(first_nodes)
        self.next_profile_nodes = list(next_profile_nodes)
        self.include_confirm = include_confirm
        self.on_tap = self._handle_tap

    def _handle_tap(self, driver, node) -> None:
        if states.has_label([node], states.LIKE_PATTERNS):
            driver.nodes = composer_nodes()
        elif states.has_label([node], states.COMPOSER_INPUT_PATTERNS):
            driver.nodes = composer_nodes(with_message=True)
        elif states.has_label([node], states.SEND_PATTERNS):
            if self.include_confirm:
                driver.nodes = send_confirmation_nodes()
            else:
                driver.nodes = send_confirmation_nodes(include_confirm=False)
        elif states.has_label([node], states.CONFIRM_SEND_PATTERNS):
            driver.nodes = list(self.next_profile_nodes)


class PhotoWritingDriver(FakeDriver):
    def screenshot(self, path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG-dummy")
        self.screenshots.append(str(target))
        return str(target)


class ScrollFlowDriver(FakeDriver):
    """FakeDriver that scrolls between top/bottom snapshots and handles flow taps."""

    def __init__(self, top_nodes, bottom_nodes, next_profile_nodes):
        self.top_nodes = list(top_nodes)
        self.bottom_nodes = list(bottom_nodes)
        self.next_profile_nodes = list(next_profile_nodes)
        super().__init__(
            self.top_nodes, on_tap=self._handle_tap, on_swipe=self._handle_swipe
        )

    def _handle_swipe(self, driver, start, end, duration_ms):
        if start[1] > end[1]:
            self.nodes = list(self.bottom_nodes)
        else:
            self.nodes = list(self.top_nodes)

    def _handle_tap(self, driver, node):
        if states.has_label([node], states.LIKE_PATTERNS):
            driver.nodes = composer_nodes()
        elif states.has_label([node], states.COMPOSER_INPUT_PATTERNS):
            driver.nodes = composer_nodes(with_message=True)
        elif states.has_label([node], states.SEND_PATTERNS):
            driver.nodes = send_confirmation_nodes()
        elif states.has_label([node], states.CONFIRM_SEND_PATTERNS):
            driver.nodes = list(self.next_profile_nodes)


class RunnerTests(unittest.TestCase):
    def run_with_clock(self, driver, config, **kwargs):
        clock = FakeClock()
        kwargs.setdefault("ranker", FakeRanker())
        kwargs.setdefault("qualifier", FakeQualifier())
        result = runner.run(
            driver, config, sleep=clock.sleep, clock=clock, **kwargs
        )
        return result, clock

    def test_limit_stop_before_any_action(self):
        driver = FakeDriver(limit_nodes())
        result, _ = self.run_with_clock(driver, make_config())
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.profiles_seen, 0)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(len(driver.screenshots), 1)
        self.assertEqual(result.screenshot_path, driver.screenshots[0])
        self.assertIn("stop-limit_reached", result.screenshot_path)

    def test_cap_stop_before_processing_next_profile(self):
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        driver = ComposerFlowDriver(discover_nodes(), next_profile)
        config = make_config(max_likes=1, openers=["Ma sei mio padre"])
        fake = FakeRanker()
        result, _ = self.run_with_clock(driver, config, ranker=fake)

        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.skipped, 0)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(
            driver.typed,
            ["Opener generato per Sofia: Il mio posto preferito"],
        )
        self.assertEqual(len(driver.taps), 4)
        self.assertEqual(len(driver.screenshots), 1)
        self.assertIn("stop-max_likes_reached", result.screenshot_path)
        self.assertEqual(len(fake.opener_calls), 1)
        self.assertEqual(fake.opener_calls[0]["inspiration"], ["Ma sei mio padre"])

    def test_skip_non_qualifying_profile_without_sending(self):
        first = discover_nodes(
            name="Alex",
            topic="Weekend plans",
            answer="I love hiking and coffee on weekends.",
        )
        driver = FakeDriver(first)

        def on_tap(driver, node):
            if states.has_label([node], states.SKIP_PATTERN):
                driver.nodes = limit_nodes()

        driver.on_tap = on_tap
        result, _ = self.run_with_clock(
            driver, make_config(), qualifier=FakeQualifier(qualified=False)
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 0)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(driver.typed, [])
        self.assertEqual(len(driver.taps), 1)
        self.assertEqual(driver.taps[0].desc, "Skip Alex")
        self.assertEqual(len(driver.screenshots), 1)

    def test_unconfirmed_send_is_not_counted(self):
        original = discover_nodes()
        driver = ComposerFlowDriver(original, original)
        config = make_config(openers=["Ma sei mio padre"])
        result, _ = self.run_with_clock(driver, config)

        self.assertEqual(result.stop_reason, runner.STOP_UNCONFIRMED_SEND)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(
            driver.typed,
            ["Opener generato per Sofia: Il mio posto preferito"],
        )
        self.assertEqual(len(driver.screenshots), 1)
        self.assertIn("stop-unconfirmed_send", result.screenshot_path)

    def test_missing_confirmation_control_stops_like_flow_failed(self):
        driver = ComposerFlowDriver(
            discover_nodes(), discover_nodes(), include_confirm=False
        )
        result, _ = self.run_with_clock(
            driver, make_config(openers=["Ma sei mio padre"])
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIKE_FLOW_FAILED)
        self.assertEqual(result.likes_sent, 0)
        self.assertFalse(any("Send a Rose" in (n.text or n.desc) for n in driver.taps))
        self.assertIn("stop-like_flow_failed", result.screenshot_path)

    def test_unknown_screen_aborts_with_screenshot_and_no_input(self):
        driver = FakeDriver(unknown_nodes())
        result, _ = self.run_with_clock(driver, make_config())

        self.assertEqual(result.stop_reason, runner.STOP_UNKNOWN_SCREEN)
        self.assertEqual(result.profiles_seen, 0)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(len(driver.screenshots), 1)
        self.assertIn("stop-unknown_screen", result.screenshot_path)
        self.assertTrue(Path(result.screenshot_path).name.startswith("stop-"))

    def test_two_qualifying_profiles_generate_openers_and_confirm_advance(self):
        first = discover_nodes()
        second = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        third = discover_nodes(
            name="Elena",
            topic="Viaggi",
            answer="Sono Elena e amo viaggiare.",
        )

        class TwoProfileDriver(FakeDriver):
            def __init__(self):
                super().__init__(first)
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

        driver = TwoProfileDriver()
        config = make_config(
            max_likes=2,
            openers=["Ma sei mio padre", "Bel maglione bro"],
        )
        fake = FakeRanker()
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.profiles_seen, 2)
        self.assertEqual(result.qualified, 2)
        self.assertEqual(result.likes_sent, 2)
        self.assertEqual(
            driver.typed,
            [
                "Opener generato per Sofia: Il mio posto preferito",
                "Opener generato per Giulia: La mia domenica",
            ],
        )
        self.assertEqual(len(fake.opener_calls), 2)
        self.assertEqual(result.skipped, 0)

    def test_ranking_failure_stops_fail_closed_without_like(self):
        driver = FakeDriver(discover_nodes())
        fake = FakeRanker(
            error=ranker_mod.RankerUnavailable("opencode unavailable")
        )
        result, _ = self.run_with_clock(driver, make_config(), ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_RANKING_FAILED)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.opener_calls, [])
        self.assertIn("stop-ranking_failed", result.screenshot_path)

    def test_live_selection_generates_opener_for_ranked_prompt(self):
        first = scroll_snapshot(
            [
                *text_prompt_nodes("First", "Sono primo.", y=650),
                *text_prompt_nodes(
                    "Second", "Sono secondo e cucino.", y=1000
                ),
            ],
            name="Sofia",
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )
        driver = ComposerFlowDriver(first, next_profile)
        config = make_config(
            max_likes=1,
            openers=["Ma sei mio padre"],
        )
        fake = FakeRanker(selected_id="p2")
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(driver.typed, ["Opener generato per Sofia: Second"])
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(len(fake.opener_calls), 1)
        self.assertEqual(
            fake.opener_calls[0]["prompt"].topic,
            "Second",
        )
        self.assertEqual(
            fake.opener_calls[0]["inspiration"], ["Ma sei mio padre"]
        )

    def test_opener_generation_failure_stops_fail_closed_without_like(self):
        for error in (
            ranker_mod.RankerUnavailable("opencode unavailable"),
            ranker_mod.InvalidRankingResult("invalid opener response"),
        ):
            with self.subTest(error=type(error).__name__):
                driver = FakeDriver(discover_nodes())
                fake = FakeRanker(opener_error=error)
                result, _ = self.run_with_clock(
                    driver, make_config(), ranker=fake
                )
                self.assertEqual(
                    result.stop_reason, runner.STOP_OPENER_GENERATION_FAILED
                )
                self.assertEqual(result.profiles_seen, 1)
                self.assertEqual(result.qualified, 1)
                self.assertEqual(result.likes_sent, 0)
                self.assertEqual(len(fake.calls), 1)
                self.assertEqual(len(fake.opener_calls), 1)
                self.assertEqual(driver.typed, [])
                self.assertEqual(driver.taps, [])
                self.assertEqual(driver.input_calls, 0)
                self.assertIn(
                    "stop-opener_generation_failed", result.screenshot_path
                )

    def test_opener_generation_receives_validated_photo_description(self):
        nodes = scroll_snapshot(
            [*photo_prompt_nodes("Cucina della domenica", name="Sofia", y=1000)],
            name="Sofia",
            like_labels=["Like photo prompt"],
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )
        driver = ComposerFlowDriver(nodes, next_profile)
        config = make_config(
            max_likes=1,
        )
        fake = FakeRanker(
            selected_id="p1", photo_description="Una spiaggia al tramonto."
        )
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(len(fake.opener_calls), 1)
        self.assertEqual(
            fake.opener_calls[0]["photo_description"],
            "Una spiaggia al tramonto.",
        )

    def test_taps_selected_cards_own_like_control_not_first_visible(self):
        first = scroll_snapshot(
            [
                *text_prompt_nodes("First", "Sono primo.", y=650),
                *text_prompt_nodes("Second", "Sono secondo.", y=1150),
            ],
            name="Sofia",
            like_labels=[("Like prompt", 750), ("Like prompt", 1250)],
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )
        driver = ComposerFlowDriver(first, next_profile)
        config = make_config(max_likes=1, openers=["Ma sei mio padre"])
        fake = FakeRanker(selected_id="p2")
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(driver.taps[0].desc, "Like prompt")
        self.assertEqual(driver.taps[0].center, (900, 1250))
        self.assertNotEqual(driver.taps[0].center[1], 750)

    def test_scrolls_to_locate_selected_card_control_at_top(self):
        top = scroll_snapshot(
            [*text_prompt_nodes("First", "Sono primo.", y=650)],
            name="Sofia",
            like_labels=[("Like prompt", 780)],
        )
        bottom = scroll_snapshot(
            [*text_prompt_nodes("Second", "Sono secondo.", y=650)],
            name="Sofia",
            like_labels=[("Like prompt", 780)],
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )
        driver = ScrollFlowDriver(top, bottom, next_profile)
        config = make_config(max_likes=1, openers=["Ma sei mio padre"])
        fake = FakeRanker(selected_id="p1")
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(driver.typed, ["Opener generato per Sofia: First"])
        self.assertEqual(driver.taps[0].center, (900, 780))
        self.assertTrue(
            any(start[1] < end[1] for start, end, _ in driver.swipes)
        )

    def test_missing_like_control_fails_closed_like_target_not_found(self):
        nodes = scroll_snapshot(
            [*text_prompt_nodes("Primo", "Sono curiosa.", y=700)],
            name="Sofia",
            like_labels=(),
        )
        driver = FakeDriver(nodes)
        config = make_config(openers=["Ma sei mio padre"])
        fake = FakeRanker(selected_id="p1")
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(
            result.stop_reason, runner.STOP_LIKE_TARGET_NOT_FOUND
        )
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(driver.taps, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.input_calls, 0)
        self.assertIn(
            "stop-like_target_not_found", result.screenshot_path
        )

    def test_live_run_deterministic_location_qualification_without_model(self):
        first = discover_nodes(
            name="Sofia",
            topic="Weekend plans",
            answer="I love hiking and coffee.",
            extra=vitals_nodes([("Lives in", "Somma Vesuviana")], y=600),
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )
        driver = ComposerFlowDriver(first, next_profile)
        fake_ranker = FakeRanker()
        result, _ = self.run_with_clock(
            driver,
            make_config(max_likes=1),
            ranker=fake_ranker,
            qualifier=location.ProfileQualifier(None),
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(len(fake_ranker.calls), 1)

    def test_live_run_deterministic_nonqualifying_profile_skips(self):
        first = discover_nodes(
            name="Alex",
            topic="Weekend plans",
            answer="I love hiking and coffee on weekends.",
        )
        driver = FakeDriver(first)

        def on_tap(driver, node):
            if states.has_label([node], states.SKIP_PATTERN):
                driver.nodes = limit_nodes()

        driver.on_tap = on_tap
        fake_ranker = FakeRanker()
        result, _ = self.run_with_clock(
            driver,
            make_config(),
            ranker=fake_ranker,
            qualifier=location.ProfileQualifier(None),
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 0)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(fake_ranker.calls, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.taps[0].desc, "Skip Alex")

    def test_live_run_ambiguous_profile_uses_model_verdict(self):
        first = discover_nodes(
            name="Sofia",
            topic="Work",
            answer="I work at Federico II.",
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )
        driver = ComposerFlowDriver(first, next_profile)
        client = FakeQualificationClient(
            FakeQualificationClient.verdict(
                "in_campania",
                evidence=("Works at Federico II in Naples",),
                reason="Indirect Campania residence cue.",
            )
        )
        fake_ranker = FakeRanker()
        result, _ = self.run_with_clock(
            driver,
            make_config(max_likes=1),
            ranker=fake_ranker,
            qualifier=location.ProfileQualifier(client),
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["images"], [])
        self.assertEqual(len(fake_ranker.calls), 1)

    def test_live_run_model_not_campania_or_unclear_skips_normally(self):
        for verdict in ("not_campania", "unclear"):
            with self.subTest(verdict=verdict):
                first = discover_nodes(
                    name="Alex",
                    topic="Work",
                    answer="I work at Federico II.",
                )
                driver = FakeDriver(first)

                def on_tap(driver, node):
                    if states.has_label([node], states.SKIP_PATTERN):
                        driver.nodes = limit_nodes()

                driver.on_tap = on_tap
                client = FakeQualificationClient(
                    FakeQualificationClient.verdict(verdict)
                )
                fake_ranker = FakeRanker()
                result, _ = self.run_with_clock(
                    driver,
                    make_config(),
                    ranker=fake_ranker,
                    qualifier=location.ProfileQualifier(client),
                )
                self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
                self.assertEqual(result.profiles_seen, 1)
                self.assertEqual(result.qualified, 0)
                self.assertEqual(result.skipped, 1)
                self.assertEqual(result.likes_sent, 0)
                self.assertEqual(len(client.calls), 1)
                self.assertEqual(fake_ranker.calls, [])
                self.assertEqual(driver.taps[0].desc, "Skip Alex")

    def test_live_run_qualification_model_failure_stops_fail_closed(self):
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
                first = discover_nodes(
                    name="Sofia",
                    topic="Work",
                    answer="I work at Federico II.",
                )
                driver = FakeDriver(first)
                fake_ranker = FakeRanker()
                result, _ = self.run_with_clock(
                    driver,
                    make_config(),
                    ranker=fake_ranker,
                    qualifier=location.ProfileQualifier(client),
                )
                self.assertEqual(
                    result.stop_reason, runner.STOP_QUALIFICATION_FAILED
                )
                self.assertEqual(result.profiles_seen, 1)
                self.assertEqual(result.qualified, 0)
                self.assertEqual(result.skipped, 0)
                self.assertEqual(result.likes_sent, 0)
                self.assertEqual(driver.taps, [])
                self.assertEqual(driver.typed, [])
                self.assertEqual(driver.input_calls, 0)
                self.assertEqual(fake_ranker.calls, [])
                self.assertIn(
                    "stop-qualification_failed", result.screenshot_path
                )

    def test_live_ranking_failure_cleans_temp_photo_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            nodes = scroll_snapshot(
                [
                    *text_prompt_nodes("Primo", "Sono curiosa.", y=700),
                    *photo_prompt_nodes("La mia foto", name="Sofia", y=1000),
                ],
                name="Sofia",
            )
            driver = PhotoWritingDriver(nodes)
            fake = FakeRanker(
                error=ranker_mod.RankerUnavailable("opencode down")
            )
            config = make_config(artifacts_dir=str(Path(tmp) / "artifacts"))
            result, _ = self.run_with_clock(driver, config, ranker=fake)
            self.assertEqual(result.stop_reason, runner.STOP_RANKING_FAILED)
            captures = [
                Path(path)
                for path in driver.screenshots
                if "photo-prompt-" in path
            ]
            self.assertTrue(captures)
            for capture in captures:
                self.assertFalse(capture.exists())
                self.assertFalse(capture.parent.exists())

    def test_summary_includes_counts_reason_and_screenshot(self):
        result = runner.RunResult(
            profiles_seen=3,
            qualified=2,
            skipped=1,
            likes_sent=2,
            stop_reason=runner.STOP_LIMIT_REACHED,
            screenshot_path="artifacts/stop.png",
        )
        summary = result.format_summary()
        for expected in (
            "Profiles seen: 3",
            "Qualified: 2",
            "Skipped: 1",
            "Likes sent: 2",
            "Stop reason: limit_reached",
            "Screenshot: artifacts/stop.png",
        ):
            self.assertIn(expected, summary)


if __name__ == "__main__":
    unittest.main()
