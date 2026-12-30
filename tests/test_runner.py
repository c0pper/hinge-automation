from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from hinge_auto import compatibility
from hinge_auto import location
from hinge_auto import ranker as ranker_mod
from hinge_auto import db as db_mod
from hinge_auto import result_cache, runner, states
from hinge_auto.ui import Node
from tests.fixtures import (
    FakeAuditWriter,
    FakeCompatibilityEvaluator,
    FakeDriver,
    FakeQualificationClient,
    FakeQualifier,
    FakeRanker,
    composer_nodes,
    discover_nodes,
    limit_nodes,
    opener_example,
    opener_examples,
    photo_prompt_nodes,
    pos_node,
    sample_screenshot_png,
    scroll_snapshot,
    send_confirmation_nodes,
    sender_persona,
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
        openers=opener_examples(),
        sender=sender_persona(),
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


class PhotoCaptureComposerFlowDriver(ComposerFlowDriver):
    """Composer flow driver that creates temp photo captures on disk."""

    def screenshot(self, path) -> str:
        if "hinge-photo-prompts-" in str(path):
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"\x89PNG-dummy")
            self.screenshots.append(str(target))
            return str(target)
        return super().screenshot(path)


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


class ScrollGeometryTests(unittest.TestCase):
    def test_vertical_and_top_points_scale_to_display(self):
        base = FakeDriver(screen_size=(1080, 2400))
        self.assertEqual(
            runner.vertical_scroll_points(base),
            ((540, 1700), (540, 700)),
        )
        self.assertEqual(
            runner.top_scroll_points(base),
            ((540, 700), (540, 1700)),
        )
        small = FakeDriver(screen_size=(540, 1200))
        self.assertEqual(
            runner.vertical_scroll_points(small),
            ((270, 850), (270, 350)),
        )
        self.assertEqual(
            runner.top_scroll_points(small),
            ((270, 350), (270, 850)),
        )


class RunnerTests(unittest.TestCase):
    def run_with_clock(self, driver, config, **kwargs):
        clock = FakeClock()
        kwargs.setdefault("ranker", FakeRanker())
        kwargs.setdefault("qualifier", FakeQualifier())
        kwargs.setdefault("compatibility", FakeCompatibilityEvaluator())
        if kwargs.get("audit_writer") is None:
            kwargs["audit_writer"] = FakeAuditWriter()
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
        config = make_config(max_likes=1, openers=(opener_example("Ma sei mio padre"),))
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
        self.assertEqual(driver.ime_restored, 1)
        self.assertEqual(driver.keys, [])
        self.assertEqual(len(driver.screenshots), 1)
        self.assertIn("stop-max_likes_reached", result.screenshot_path)
        self.assertEqual(len(fake.opener_calls), 1)
        self.assertEqual(
            fake.opener_calls[0]["inspiration"],
            [opener_example("Ma sei mio padre")],
        )
        self.assertEqual(fake.opener_calls[0]["sender"], config.sender)
        self.assertEqual(
            fake.opener_calls[0]["ranking_reason"], "Test ranker selection."
        )

    def test_unlimited_run_continues_until_limit_without_cap(self):
        first = discover_nodes()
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
                elif states.has_label([node], states.SKIP_PATTERN):
                    driver.nodes = limit_nodes()

        driver = LimitAfterTwoDriver()
        config = make_config(
            max_likes=None, openers=(opener_example("Ma sei mio padre"),)
        )
        fake = FakeRanker()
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
        result, _ = self.run_with_clock(
            driver, config, ranker=fake, qualifier=qualifier
        )

        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.profiles_seen, 3)
        self.assertEqual(result.likes_sent, 2)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(
            driver.typed,
            [
                "Opener generato per Sofia: Il mio posto preferito",
                "Opener generato per Giulia: La mia domenica",
            ],
        )
        self.assertEqual(len(fake.opener_calls), 2)
        self.assertIn("stop-limit_reached", result.screenshot_path)

    def test_explicit_cap_still_stops_run_before_next_profile(self):
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        driver = ComposerFlowDriver(discover_nodes(), next_profile)
        config = make_config(
            max_likes=None, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(driver, config, max_likes=1)

        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertIn("stop-max_likes_reached", result.screenshot_path)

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
        config = make_config(openers=(opener_example("Ma sei mio padre"),))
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
            driver, make_config(openers=(opener_example("Ma sei mio padre"),))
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
            openers=(
                opener_example("Ma sei mio padre"),
                opener_example("Bel maglione bro", kind="photo"),
            ),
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
            openers=(opener_example("Ma sei mio padre"),),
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
            fake.opener_calls[0]["inspiration"],
            [opener_example("Ma sei mio padre")],
        )
        self.assertEqual(fake.opener_calls[0]["sender"], config.sender)
        self.assertEqual(
            fake.opener_calls[0]["ranking_reason"], "Test ranker selection."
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

    def test_clipped_inline_photo_prompt_composer_scrolls_into_view(self):
        from tests.fixtures import photo_prompt_nodes

        profile_nodes = scroll_snapshot(
            [*photo_prompt_nodes("Caught in the act", name="Sofia", y=1000)],
            name="Sofia",
            like_labels=[("Like photo prompt", 1900)],
        )
        clipped_composer = [
            Node(
                desc="Edit comment",
                center=(540, 2160),
                bounds=(94, 2140, 986, 2180),
            )
        ]
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )

        class ClippedComposerDriver(FakeDriver):
            def __init__(self):
                super().__init__(
                    profile_nodes,
                    on_tap=self._tap,
                    on_swipe=self._swipe,
                )
                self.after_like = list(profile_nodes) + clipped_composer
                self.like_tapped = False
                self.scrolled = False

            def _tap(self, driver, node):
                if states.has_label([node], states.LIKE_PATTERNS):
                    self.like_tapped = True
                    driver.nodes = list(self.after_like)
                elif states.has_label([node], states.COMPOSER_INPUT_PATTERNS):
                    driver.nodes = composer_nodes(with_message=True)
                elif states.has_label([node], states.SEND_PATTERNS):
                    driver.nodes = send_confirmation_nodes()
                elif states.has_label([node], states.CONFIRM_SEND_PATTERNS):
                    driver.nodes = list(next_profile)

            def _swipe(self, driver, start, end, duration_ms):
                if self.like_tapped and start[1] > end[1]:
                    self.scrolled = True
                    driver.nodes = list(profile_nodes) + composer_nodes()

        driver = ClippedComposerDriver()
        config = make_config(max_likes=1, openers=(opener_example("Ma sei mio padre"),))
        result, _ = self.run_with_clock(driver, config)

        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertTrue(driver.scrolled)
        self.assertEqual(
            driver.typed,
            ["Opener generato per Sofia: Caught in the act"],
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
        driver = PhotoCaptureComposerFlowDriver(nodes, next_profile)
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
        photo_path = fake.opener_calls[0]["photo_path"]
        self.assertTrue(photo_path)
        self.assertEqual(photo_path, driver.screenshots[0])
        self.assertTrue(fake.opener_calls[0]["photo_exists"])
        self.assertEqual(fake.opener_calls[0]["sender"], config.sender)
        self.assertEqual(
            fake.opener_calls[0]["ranking_reason"], "Test ranker selection."
        )
        self.assertFalse(Path(photo_path).exists())
        self.assertFalse(Path(photo_path).parent.exists())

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
        config = make_config(max_likes=1, openers=(opener_example("Ma sei mio padre"),))
        fake = FakeRanker(selected_id="p2")
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(driver.taps[0].desc, "Like prompt")
        self.assertEqual(driver.taps[0].center, (900, 1250))
        self.assertNotEqual(driver.taps[0].center[1], 750)

    def test_skips_like_control_under_bottom_nav_and_scrolls_it_safe(self):
        top = scroll_snapshot(
            [*text_prompt_nodes("First", "Sono primo.", y=1900)],
            name="Sofia",
            like_labels=[("Like prompt", 2220)],
        )
        bottom = scroll_snapshot(
            [*text_prompt_nodes("First", "Sono primo.", y=1350)],
            name="Sofia",
            like_labels=[("Like prompt", 1550)],
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e cucino.",
        )
        driver = ScrollFlowDriver(top, bottom, next_profile)
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        fake = FakeRanker(selected_id="p1")
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(driver.taps[0].desc, "Like prompt")
        self.assertEqual(driver.taps[0].center, (900, 1550))
        self.assertLess(driver.taps[0].center[1], 2180)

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
        config = make_config(max_likes=1, openers=(opener_example("Ma sei mio padre"),))
        fake = FakeRanker(selected_id="p1")
        result, _ = self.run_with_clock(driver, config, ranker=fake)
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(driver.typed, ["Opener generato per Sofia: First"])
        self.assertEqual(driver.taps[0].center, (900, 780))
        top_reset_swipes = [
            swipe for swipe in driver.swipes if swipe[0][1] < swipe[1][1]
        ]
        self.assertTrue(top_reset_swipes)
        self.assertTrue(
            all(
                duration_ms == runner.SCROLL_TOP_QUICK_DURATION_MS
                for _, _, duration_ms in top_reset_swipes
            )
        )

    def test_scrolls_past_extraction_cap_to_reveal_like_control(self):
        from hinge_auto.profile import Prompt

        anchor = (
            "Prompt: My simple pleasures. "
            "Answer: A walk by the sea and good food."
        )

        def card_snapshot(*, anchor_y=None, like_y=None, selected=True):
            content = []
            if anchor_y is not None:
                label = (
                    anchor
                    if selected
                    else "Prompt: Another topic. Answer: Another answer."
                )
                content.append(pos_node(desc=label, y=anchor_y))
            nodes = scroll_snapshot(content, name="Jessica", like_labels=())
            if like_y is not None:
                nodes.append(pos_node(desc="Like prompt", y=like_y, x=900))
            return nodes

        snapshots = [
            card_snapshot(anchor_y=900, like_y=1000, selected=False),
            card_snapshot(anchor_y=None, like_y=1000),
            # At the extraction scroll cap the card's Like control sits under
            # the bottom navigation and must be rejected as unsafe.
            card_snapshot(anchor_y=1600, like_y=2220),
            # One narrower scroll step brings the same control into the safe
            # area above the bottom navigation.
            card_snapshot(anchor_y=1200, like_y=1820),
        ]

        class ExtractionCapScrollDriver(FakeDriver):
            def __init__(self):
                super().__init__(list(snapshots[2]))
                self.position = 2

            def _handle_swipe(self, driver, start, end, duration_ms):
                if start[1] < end[1]:
                    self.position = 0
                else:
                    self.position = min(len(snapshots) - 1, self.position + 1)
                driver.nodes = list(snapshots[self.position])

            def swipe(self, start, end, duration_ms=300):
                self.swipes.append((tuple(start), tuple(end), duration_ms))
                self._handle_swipe(self, start, end, duration_ms)

        driver = ExtractionCapScrollDriver()
        config = make_config(
            max_scrolls=2,
            openers=(opener_example("Ma sei mio padre"),),
        )
        instance = runner.Runner(
            driver,
            config,
            ranker=FakeRanker(),
            qualifier=FakeQualifier(),
            compatibility=FakeCompatibilityEvaluator(),
            audit_writer=FakeAuditWriter(),
        )
        prompt = Prompt(
            kind="text",
            topic="My simple pleasures.",
            answer="A walk by the sea and good food.",
            anchor=anchor,
        )
        control, _, state = instance._locate_like_target(
            prompt, driver.nodes
        )
        self.assertEqual(state, states.DISCOVER_PROFILE)
        self.assertIsNotNone(control)
        self.assertEqual(control.center, (900, 1820))

    def test_missing_like_control_fails_closed_like_target_not_found(self):
        nodes = scroll_snapshot(
            [*text_prompt_nodes("Primo", "Sono curiosa.", y=700)],
            name="Sofia",
            like_labels=(),
        )
        driver = FakeDriver(nodes)
        config = make_config(openers=(opener_example("Ma sei mio padre"),))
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

    def test_live_skip_cleans_temp_photo_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            nodes = scroll_snapshot(
                [
                    *text_prompt_nodes("Primo", "Sono curiosa.", y=700),
                    *photo_prompt_nodes("La mia foto", name="Sofia", y=1000),
                ],
                name="Sofia",
            )
            driver = PhotoWritingDriver(nodes)

            def on_tap(driver, node):
                if states.has_label([node], states.SKIP_PATTERN):
                    driver.nodes = limit_nodes()

            driver.on_tap = on_tap
            config = make_config(artifacts_dir=str(Path(tmp) / "artifacts"))
            result, _ = self.run_with_clock(
                driver, config, qualifier=FakeQualifier(qualified=False)
            )
            self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
            self.assertEqual(result.skipped, 1)
            captures = [
                Path(path)
                for path in driver.screenshots
                if "photo-prompt-" in path
            ]
            self.assertTrue(captures)
            for capture in captures:
                self.assertFalse(capture.exists())
                self.assertFalse(capture.parent.exists())

    def test_audit_records_sent_profile_and_max_likes_run(self):
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        driver = ComposerFlowDriver(discover_nodes(), next_profile)
        config = make_config(max_likes=1, openers=(opener_example("Ma sei mio padre"),))
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver, config, ranker=FakeRanker(), audit_writer=writer
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.run_id, writer.run_id)
        self.assertEqual(result.audit_db_path, writer.database_path)
        self.assertIsNone(result.log_path)
        self.assertTrue(writer.closed)
        self.assertEqual(
            [record["record"] for record in writer.records], ["profile", "run"]
        )
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "sent")
        self.assertEqual(profile_record["sequence"], 1)
        self.assertEqual(profile_record["profile_name"], "Sofia")
        self.assertEqual(
            profile_record["prompts"],
            [
                {
                    "kind": "text",
                    "topic": "Il mio posto preferito",
                    "answer": (
                        "Sono una persona curiosa e amo cucinare la "
                        "domenica sera."
                    ),
                }
            ],
        )
        self.assertEqual(
            profile_record["extraction"], {"complete": True, "scrolls": 3}
        )
        self.assertEqual(
            profile_record["qualification"]["verdict"], "in_campania"
        )
        self.assertEqual(
            profile_record["ranking"],
            {
                "order": [
                    {
                        "id": "p1",
                        "kind": "text",
                        "topic": "Il mio posto preferito",
                        "answer": (
                            "Sono una persona curiosa e amo cucinare la "
                            "domenica sera."
                        ),
                    }
                ],
                "reason": "Test ranker selection.",
            },
        )
        self.assertEqual(
            profile_record["selected_prompt"],
            {
                "kind": "text",
                "topic": "Il mio posto preferito",
                "answer": "Sono una persona curiosa e amo cucinare la domenica sera.",
                "options": [],
            },
        )
        self.assertEqual(
            profile_record["opener"],
            "Opener generato per Sofia: Il mio posto preferito",
        )
        self.assertEqual(
            run_record,
            {
                "record": "run",
                "profiles_seen": 1,
                "qualified": 1,
                "skipped": 0,
                "likes_sent": 1,
                "roses_sent": 0,
                "rose_status": "not_attempted",
                "rose_remaining": None,
                "rose_candidates_scanned": 0,
                "rose_candidates_eligible": 0,
                "stop_reason": runner.STOP_MAX_LIKES_REACHED,
                "screenshot_path": result.screenshot_path,
            },
        )

    def test_audit_records_skipped_profile_then_limit_run(self):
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
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            make_config(),
            qualifier=FakeQualifier(qualified=False),
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(
            [record["record"] for record in writer.records], ["profile", "run"]
        )
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "skipped")
        self.assertEqual(profile_record["profile_name"], "Alex")
        self.assertEqual(
            profile_record["qualification"]["verdict"], "not_campania"
        )
        self.assertIsNone(profile_record["ranking"])
        self.assertIsNone(profile_record["selected_prompt"])
        self.assertIsNone(profile_record["opener"])
        self.assertEqual(run_record["stop_reason"], runner.STOP_LIMIT_REACHED)
        self.assertEqual(run_record["profiles_seen"], 1)
        self.assertEqual(run_record["qualified"], 0)
        self.assertEqual(run_record["skipped"], 1)
        self.assertEqual(run_record["likes_sent"], 0)
        self.assertEqual(run_record["screenshot_path"], result.screenshot_path)
        self.assertNotIn("log_path", run_record)

    def test_audit_records_skip_unconfirmed_failure_stop(self):
        driver = FakeDriver(
            discover_nodes(
                name="Alex",
                topic="Weekend plans",
                answer="I love hiking and coffee on weekends.",
            )
        )
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            make_config(),
            qualifier=FakeQualifier(qualified=False),
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_SKIP_UNCONFIRMED)
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "skip_unconfirmed")
        self.assertEqual(
            profile_record["qualification"]["verdict"], "not_campania"
        )
        self.assertIsNone(profile_record["ranking"])
        self.assertIsNone(profile_record["selected_prompt"])
        self.assertIsNone(profile_record["opener"])
        self.assertEqual(run_record["stop_reason"], runner.STOP_SKIP_UNCONFIRMED)
        self.assertEqual(run_record["profiles_seen"], 1)
        self.assertEqual(run_record["skipped"], 1)

    def test_audit_records_ranking_failure_reached_fields(self):
        driver = FakeDriver(discover_nodes())
        fake = FakeRanker(
            error=ranker_mod.RankerUnavailable("opencode unavailable")
        )
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver, make_config(), ranker=fake, audit_writer=writer
        )
        self.assertEqual(result.stop_reason, runner.STOP_RANKING_FAILED)
        self.assertEqual(
            [record["record"] for record in writer.records], ["profile", "run"]
        )
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "ranking_failed")
        self.assertIsNotNone(profile_record["qualification"])
        self.assertIsNone(profile_record["ranking"])
        self.assertIsNone(profile_record["selected_prompt"])
        self.assertIsNone(profile_record["opener"])
        self.assertEqual(run_record["stop_reason"], runner.STOP_RANKING_FAILED)
        self.assertEqual(run_record["profiles_seen"], 1)
        self.assertEqual(run_record["qualified"], 1)
        self.assertEqual(run_record["skipped"], 0)
        self.assertEqual(run_record["likes_sent"], 0)

    def test_audit_records_opener_generation_failure_reached_fields(self):
        driver = FakeDriver(discover_nodes())
        fake = FakeRanker(
            opener_error=ranker_mod.InvalidRankingResult("bad opener")
        )
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver, make_config(), ranker=fake, audit_writer=writer
        )
        self.assertEqual(
            result.stop_reason, runner.STOP_OPENER_GENERATION_FAILED
        )
        profile_record, run_record = writer.records
        self.assertEqual(
            profile_record["status"], "opener_generation_failed"
        )
        self.assertIsNotNone(profile_record["qualification"])
        self.assertIsNotNone(profile_record["ranking"])
        self.assertIsNotNone(profile_record["selected_prompt"])
        self.assertIsNone(profile_record["opener"])
        self.assertEqual(
            run_record["stop_reason"], runner.STOP_OPENER_GENERATION_FAILED
        )
        self.assertEqual(run_record["likes_sent"], 0)

    def test_audit_records_unconfirmed_send_with_prompt_and_opener(self):
        original = discover_nodes()
        driver = ComposerFlowDriver(original, original)
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            make_config(openers=(opener_example("Ma sei mio padre"),)),
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_UNCONFIRMED_SEND)
        self.assertEqual(
            [record["record"] for record in writer.records], ["profile", "run"]
        )
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "unconfirmed_send")
        self.assertIsNotNone(profile_record["ranking"])
        self.assertIsNotNone(profile_record["selected_prompt"])
        self.assertEqual(
            profile_record["opener"],
            "Opener generato per Sofia: Il mio posto preferito",
        )
        self.assertEqual(
            run_record["stop_reason"], runner.STOP_UNCONFIRMED_SEND
        )
        self.assertEqual(run_record["profiles_seen"], 1)
        self.assertEqual(run_record["qualified"], 1)
        self.assertEqual(run_record["likes_sent"], 0)

    def test_audit_records_limit_stop_before_any_profile_as_run_only(self):
        driver = FakeDriver(limit_nodes())
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver, make_config(), audit_writer=writer
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(len(writer.records), 1)
        self.assertEqual(
            writer.records[0],
            {
                "record": "run",
                "profiles_seen": 0,
                "qualified": 0,
                "skipped": 0,
                "likes_sent": 0,
                "roses_sent": 0,
                "rose_status": "not_attempted",
                "rose_remaining": None,
                "rose_candidates_scanned": 0,
                "rose_candidates_eligible": 0,
                "stop_reason": runner.STOP_LIMIT_REACHED,
                "screenshot_path": result.screenshot_path,
            },
        )

    def test_default_audit_writer_creates_database_record_in_temp_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts_dir = Path(tmp) / "artifacts"
            config = make_config(artifacts_dir=str(artifacts_dir))
            driver = FakeDriver(limit_nodes())
            clock = FakeClock()
            result = runner.run(
                driver,
                config,
                sleep=clock.sleep,
                clock=clock,
                ranker=FakeRanker(),
                qualifier=FakeQualifier(),
                compatibility=FakeCompatibilityEvaluator(),
            )
            self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
            self.assertEqual(list(artifacts_dir.glob("run-*.jsonl")), [])
            self.assertIsNotNone(result.run_id)
            self.assertRegex(
                result.run_id, r"^run-\d{8}-\d{6}-\d{6}$"
            )
            self.assertEqual(
                result.audit_db_path, str(artifacts_dir / "hinge.db")
            )
            self.assertTrue((artifacts_dir / "hinge.db").is_file())
            self.assertIsNone(result.log_path)
            from hinge_auto import stats

            stored = stats.StatsScanner(artifacts_dir).get_run(result.run_id)
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(stored["stop_reason"], "limit_reached")
            self.assertEqual(
                stored["screenshot_path"], result.screenshot_path
            )
            self.assertEqual(stored["profiles"], [])

    def test_audit_log_failure_does_not_alter_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocked = Path(tmp) / "blocked"
            blocked.write_text("not a directory", encoding="utf-8")
            next_profile = discover_nodes(
                name="Giulia",
                topic="La mia domenica",
                answer="Sono Giulia e amo la cucina.",
            )
            driver = ComposerFlowDriver(discover_nodes(), next_profile)
            config = make_config(
                max_likes=1,
                openers=(opener_example("Ma sei mio padre"),),
                artifacts_dir=str(blocked),
            )
            stderr = io.StringIO()
            clock = FakeClock()
            with contextlib.redirect_stderr(stderr):
                result = runner.run(
                    driver,
                    config,
                    sleep=clock.sleep,
                    clock=clock,
                    ranker=FakeRanker(),
                    qualifier=FakeQualifier(),
                    compatibility=FakeCompatibilityEvaluator(),
                )
            self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
            self.assertEqual(result.profiles_seen, 1)
            self.assertEqual(result.qualified, 1)
            self.assertEqual(result.likes_sent, 1)
            self.assertIsNone(result.log_path)
            self.assertIsNone(result.run_id)
            self.assertIsNone(result.audit_db_path)
            self.assertNotIn("Log:", result.format_summary())
            self.assertNotIn("Run ID:", result.format_summary())
            self.assertNotIn("Audit DB:", result.format_summary())
            self.assertEqual(stderr.getvalue().count("warning:"), 1)
            self.assertEqual(
                driver.typed,
                ["Opener generato per Sofia: Il mio posto preferito"],
            )

    def test_summary_includes_run_identity_only_when_written(self):
        with_log = runner.RunResult(
            profiles_seen=1,
            qualified=1,
            likes_sent=1,
            stop_reason=runner.STOP_MAX_LIKES_REACHED,
            screenshot_path="artifacts/stop.png",
            run_id="run-20261223-120000-000001",
            audit_db_path="artifacts/hinge.db",
        )
        summary = with_log.format_summary()
        self.assertIn("Run ID: run-20261223-120000-000001", summary)
        self.assertIn("Audit DB: artifacts/hinge.db", summary)
        legacy = runner.RunResult(
            profiles_seen=1,
            stop_reason=runner.STOP_LIMIT_REACHED,
            screenshot_path="artifacts/stop.png",
            log_path="artifacts/run-20261223-120000-000001.jsonl",
        )
        self.assertIn(
            "Log: artifacts/run-20261223-120000-000001.jsonl",
            legacy.format_summary(),
        )
        without_log = runner.RunResult(
            profiles_seen=0,
            stop_reason=runner.STOP_LIMIT_REACHED,
            screenshot_path="artifacts/stop.png",
        )
        self.assertNotIn("Log:", without_log.format_summary())
        self.assertNotIn("Run ID:", without_log.format_summary())
        self.assertNotIn("Audit DB:", without_log.format_summary())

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


class _NoCallClient:
    def complete(self, *args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("compatibility model must not be called")


class CompatibilityGateRunnerTests(unittest.TestCase):
    def run_with_clock(self, driver, config, **kwargs):
        clock = FakeClock()
        kwargs.setdefault("ranker", FakeRanker())
        kwargs.setdefault("qualifier", FakeQualifier())
        kwargs.setdefault("compatibility", FakeCompatibilityEvaluator())
        if kwargs.get("audit_writer") is None:
            kwargs["audit_writer"] = FakeAuditWriter()
        result = runner.run(
            driver, config, sleep=clock.sleep, clock=clock, **kwargs
        )
        return result, clock

    def skip_driver(self, profile_nodes):
        driver = FakeDriver(profile_nodes)

        def on_tap(driver, node):
            if states.has_label([node], states.SKIP_PATTERN):
                driver.nodes = limit_nodes()

        driver.on_tap = on_tap
        return driver

    def test_hard_rule_skip_uses_no_model_or_ranking(self):
        first = discover_nodes(
            name="Alex",
            topic="Weekend plans",
            answer="I love hiking.",
            extra=vitals_nodes([("Drugs", "Yes")], y=600),
        )
        driver = self.skip_driver(first)
        ranker = FakeRanker()
        compat = compatibility.ProfileCompatibilityEvaluator(
            _NoCallClient(), model="test-model", timeout_sec=1.0
        )
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            make_config(),
            ranker=ranker,
            compatibility=compat,
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(ranker.calls, [])
        self.assertEqual(ranker.opener_calls, [])
        self.assertEqual(driver.typed, [])
        self.assertEqual(len(driver.taps), 1)
        self.assertEqual(driver.taps[0].desc, "Skip Alex")
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "skipped")
        self.assertEqual(
            profile_record["compatibility"]["source"], "hard_rule"
        )
        self.assertEqual(
            profile_record["compatibility"]["verdict"], "incompatible"
        )
        self.assertEqual(
            profile_record["compatibility"]["evidence"], ["Drugs: Yes"]
        )
        self.assertEqual(
            profile_record["prompts"],
            [
                {
                    "kind": "text",
                    "topic": "Weekend plans",
                    "answer": "I love hiking.",
                }
            ],
        )
        self.assertIsNone(profile_record["ranking"])
        self.assertIsNone(profile_record["selected_prompt"])
        self.assertIsNone(profile_record["opener"])
        self.assertEqual(run_record["skipped"], 1)
        self.assertEqual(run_record["likes_sent"], 0)

    def test_age_hard_rule_skip_uses_no_model_or_ranking(self):
        first = discover_nodes(
            name="Alex",
            topic="Weekend plans",
            answer="I love hiking.",
            extra=vitals_nodes([("Age", "36")], y=600),
        )
        driver = self.skip_driver(first)
        ranker = FakeRanker()
        compat = compatibility.ProfileCompatibilityEvaluator(
            _NoCallClient(), model="test-model", timeout_sec=1.0
        )
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            make_config(),
            ranker=ranker,
            compatibility=compat,
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.profiles_seen, 1)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(ranker.calls, [])
        self.assertEqual(ranker.opener_calls, [])
        self.assertEqual(driver.taps[0].desc, "Skip Alex")
        profile_record, _ = writer.records
        self.assertEqual(profile_record["status"], "skipped")
        self.assertEqual(
            profile_record["compatibility"]["source"], "hard_rule"
        )
        self.assertEqual(
            profile_record["compatibility"]["verdict"], "incompatible"
        )
        self.assertEqual(
            profile_record["compatibility"]["evidence"],
            ["Age: 36 (max 35)"],
        )

    def test_model_incompatible_skips_without_ranking_or_opener(self):
        driver = self.skip_driver(discover_nodes())
        ranker = FakeRanker()
        compat = FakeCompatibilityEvaluator(
            verdict="incompatible",
            evidence=("Clear mismatch",),
            reason="Not a fit.",
        )
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            make_config(),
            ranker=ranker,
            compatibility=compat,
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.qualified, 1)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(ranker.calls, [])
        self.assertEqual(ranker.opener_calls, [])
        self.assertEqual(len(compat.calls), 1)
        self.assertEqual(driver.typed, [])
        self.assertEqual(driver.taps[0].desc, "Skip Sofia")
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "skipped")
        self.assertEqual(
            profile_record["compatibility"],
            {
                "source": "model",
                "verdict": "incompatible",
                "evidence": ["Clear mismatch"],
                "reason": "Not a fit.",
            },
        )
        self.assertEqual(
            profile_record["prompts"],
            [
                {
                    "kind": "text",
                    "topic": "Il mio posto preferito",
                    "answer": (
                        "Sono una persona curiosa e amo cucinare la "
                        "domenica sera."
                    ),
                }
            ],
        )
        self.assertIsNone(profile_record["ranking"])
        self.assertIsNone(profile_record["selected_prompt"])
        self.assertIsNone(profile_record["opener"])
        self.assertEqual(run_record["skipped"], 1)

    def test_incompatible_skip_unconfirmed_records_skip_failure(self):
        driver = FakeDriver(
            discover_nodes(
                name="Alex",
                topic="Weekend plans",
                answer="I love hiking.",
            )
        )
        writer = FakeAuditWriter()
        ranker = FakeRanker()
        result, _ = self.run_with_clock(
            driver,
            make_config(),
            ranker=ranker,
            compatibility=FakeCompatibilityEvaluator(
                verdict="incompatible",
                evidence=("Clear mismatch",),
                reason="Not a fit.",
            ),
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_SKIP_UNCONFIRMED)
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.likes_sent, 0)
        self.assertEqual(ranker.calls, [])
        profile_record, run_record = writer.records
        self.assertEqual(profile_record["status"], "skip_unconfirmed")
        self.assertEqual(
            profile_record["compatibility"]["verdict"], "incompatible"
        )
        self.assertIsNone(profile_record["ranking"])
        self.assertIsNone(profile_record["opener"])
        self.assertEqual(run_record["stop_reason"], "skip_unconfirmed")

    def test_compatible_and_unclear_verdicts_proceed_to_like(self):
        for verdict in ("compatible", "unclear"):
            with self.subTest(verdict=verdict):
                next_profile = discover_nodes(
                    name="Giulia",
                    topic="La mia domenica",
                    answer="Sono Giulia e amo la cucina.",
                )
                driver = ComposerFlowDriver(discover_nodes(), next_profile)
                config = make_config(
                    max_likes=1,
                    openers=(opener_example("Ma sei mio padre"),),
                )
                ranker = FakeRanker()
                compat = FakeCompatibilityEvaluator(
                    verdict=verdict,
                    evidence=("Sofia is local",),
                    reason="Aligned enough.",
                )
                writer = FakeAuditWriter()
                result, _ = self.run_with_clock(
                    driver,
                    config,
                    ranker=ranker,
                    compatibility=compat,
                    audit_writer=writer,
                )
                self.assertEqual(
                    result.stop_reason, runner.STOP_MAX_LIKES_REACHED
                )
                self.assertEqual(result.qualified, 1)
                self.assertEqual(result.skipped, 0)
                self.assertEqual(result.likes_sent, 1)
                self.assertEqual(len(ranker.calls), 1)
                self.assertEqual(len(ranker.opener_calls), 1)
                self.assertEqual(len(compat.calls), 1)
                self.assertEqual(compat.calls[0]["sender"], config.sender)
                self.assertEqual(
                    driver.typed,
                    ["Opener generato per Sofia: Il mio posto preferito"],
                )
                profile_record, run_record = writer.records
                self.assertEqual(profile_record["status"], "sent")
                self.assertEqual(
                    profile_record["compatibility"],
                    {
                        "source": "model",
                        "verdict": verdict,
                        "evidence": ["Sofia is local"],
                        "reason": "Aligned enough.",
                    },
                )
                self.assertEqual(run_record["skipped"], 0)
                self.assertEqual(run_record["likes_sent"], 1)

    def test_compatibility_failure_continues_and_sends_like(self):
        cases = (
            (
                compatibility.CompatibilityUnavailable("down"),
                compatibility.FAILURE_UNAVAILABLE,
            ),
            (
                compatibility.CompatibilityTimeout("timed out"),
                compatibility.FAILURE_TIMEOUT,
            ),
            (
                compatibility.InvalidCompatibilityResult("bad json"),
                compatibility.FAILURE_INVALID_RESPONSE,
            ),
        )
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        for error, kind in cases:
            with self.subTest(error=type(error).__name__):
                driver = ComposerFlowDriver(discover_nodes(), next_profile)
                ranker = FakeRanker()
                writer = FakeAuditWriter()
                result, _ = self.run_with_clock(
                    driver,
                    make_config(max_likes=1),
                    ranker=ranker,
                    compatibility=FakeCompatibilityEvaluator(error=error),
                    audit_writer=writer,
                )
                self.assertEqual(
                    result.stop_reason, runner.STOP_MAX_LIKES_REACHED
                )
                self.assertEqual(result.profiles_seen, 1)
                self.assertEqual(result.qualified, 1)
                self.assertEqual(result.skipped, 0)
                self.assertEqual(result.likes_sent, 1)
                self.assertEqual(result.compatibility_failures, [kind])
                self.assertEqual(len(ranker.calls), 1)
                self.assertEqual(len(ranker.opener_calls), 1)
                self.assertTrue(driver.typed)
                self.assertIn(
                    "stop-max_likes_reached", result.screenshot_path
                )
                profile_record, run_record = writer.records
                self.assertEqual(profile_record["status"], "sent")
                self.assertIsNotNone(profile_record["qualification"])
                self.assertIsNone(profile_record["compatibility"])
                self.assertIsNotNone(profile_record["ranking"])
                self.assertIsNotNone(profile_record["selected_prompt"])
                self.assertIsNotNone(profile_record["opener"])
                self.assertEqual(
                    run_record["stop_reason"], "max_likes_reached"
                )
                self.assertEqual(run_record["likes_sent"], 1)
                summary = result.format_summary()
                self.assertIn(
                    "Compatibility failure: "
                    + compatibility.format_failure_kinds([kind]),
                    summary,
                )

    def test_confirmed_send_forgets_compatibility_cache_entry(self):
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        compat = FakeCompatibilityEvaluator()
        driver = ComposerFlowDriver(discover_nodes(), next_profile)
        result, _ = self.run_with_clock(
            driver,
            make_config(max_likes=1),
            compatibility=compat,
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(len(compat.forget_calls), 1)
        self.assertEqual(len(compat.calls), 1)

    def test_unconfirmed_send_keeps_compatibility_cache_entry(self):
        original = discover_nodes()
        compat = FakeCompatibilityEvaluator()
        driver = ComposerFlowDriver(original, original)
        result, _ = self.run_with_clock(
            driver,
            make_config(openers=(opener_example("Ma sei mio padre"),)),
            compatibility=compat,
        )
        self.assertEqual(result.stop_reason, runner.STOP_UNCONFIRMED_SEND)
        self.assertEqual(compat.forget_calls, [])
        self.assertEqual(len(compat.calls), 1)

    def test_dry_run_reports_compatible_and_unclear_and_continues(self):
        for verdict in ("compatible", "unclear"):
            with self.subTest(verdict=verdict):
                driver = FakeDriver(discover_nodes())
                ranker = FakeRanker()
                compat = FakeCompatibilityEvaluator(
                    verdict=verdict,
                    evidence=("Shared city",),
                    reason="Aligned enough.",
                )
                report = runner.dry_run(
                    driver,
                    make_config(),
                    ranker=ranker,
                    qualifier=FakeQualifier(),
                    compatibility=compat,
                )
                self.assertIsNone(report.stop_reason)
                self.assertIsNotNone(report.opener)
                self.assertEqual(report.compatibility_source, "model")
                self.assertEqual(report.compatibility_verdict, verdict)
                self.assertEqual(
                    report.compatibility_evidence, ["Shared city"]
                )
                self.assertEqual(
                    report.compatibility_reason, "Aligned enough."
                )
                self.assertEqual(len(ranker.calls), 1)
                self.assertEqual(len(ranker.opener_calls), 1)
                self.assertEqual(driver.input_calls, 0)
                formatted = report.format()
                self.assertIn("Compatibility source: model", formatted)
                self.assertIn(
                    f"Compatibility verdict: {verdict}", formatted
                )
                self.assertIn(
                    "Compatibility evidence: Shared city", formatted
                )
                self.assertIn(
                    "Compatibility reason: Aligned enough.", formatted
                )

    def test_dry_run_reports_incompatible_without_ranking_or_opener(self):
        cases = (
            ("hard_rule", ("Drugs: Yes",)),
            ("model", ("Clear mismatch",)),
        )
        for source, evidence in cases:
            with self.subTest(source=source):
                driver = FakeDriver(discover_nodes())
                ranker = FakeRanker()
                report = runner.dry_run(
                    driver,
                    make_config(),
                    ranker=ranker,
                    qualifier=FakeQualifier(),
                    compatibility=FakeCompatibilityEvaluator(
                        verdict="incompatible",
                        source=source,
                        evidence=evidence,
                        reason="Not a fit.",
                    ),
                )
                self.assertIsNone(report.stop_reason)
                self.assertIsNone(report.opener)
                self.assertEqual(report.selected_prompt_topic, "")
                self.assertEqual(report.compatibility_source, source)
                self.assertEqual(
                    report.compatibility_verdict, "incompatible"
                )
                self.assertEqual(
                    report.compatibility_evidence, list(evidence)
                )
                self.assertEqual(ranker.calls, [])
                self.assertEqual(ranker.opener_calls, [])
                self.assertEqual(driver.input_calls, 0)
                formatted = report.format()
                self.assertIn("Compatibility verdict: incompatible", formatted)
                self.assertIn("Compatibility reason: Not a fit.", formatted)

    def test_dry_run_compatibility_failure_continues_and_reports_failure(self):
        cases = (
            (
                compatibility.CompatibilityUnavailable("down"),
                compatibility.FAILURE_UNAVAILABLE,
            ),
            (
                compatibility.CompatibilityTimeout("timed out"),
                compatibility.FAILURE_TIMEOUT,
            ),
            (
                compatibility.InvalidCompatibilityResult("bad json"),
                compatibility.FAILURE_INVALID_RESPONSE,
            ),
        )
        for error, kind in cases:
            with self.subTest(error=type(error).__name__):
                driver = FakeDriver(discover_nodes())
                ranker = FakeRanker()
                report = runner.dry_run(
                    driver,
                    make_config(),
                    ranker=ranker,
                    qualifier=FakeQualifier(),
                    compatibility=FakeCompatibilityEvaluator(error=error),
                )
                self.assertIsNone(report.stop_reason)
                self.assertIsNotNone(report.opener)
                self.assertEqual(report.compatibility_failure, kind)
                self.assertEqual(len(ranker.calls), 1)
                self.assertEqual(len(ranker.opener_calls), 1)
                self.assertEqual(driver.input_calls, 0)
                formatted = report.format()
                self.assertIn(
                    "Compatibility failure: "
                    + compatibility.format_failure_kinds([kind]),
                    formatted,
                )
                self.assertNotIn("Stop reason:", formatted)


class CachedRunIntegrationTests(unittest.TestCase):
    def run_with_clock(self, driver, config, **kwargs):
        clock = FakeClock()
        kwargs.setdefault("ranker", FakeRanker())
        kwargs.setdefault("qualifier", FakeQualifier())
        kwargs.setdefault("compatibility", FakeCompatibilityEvaluator())
        if kwargs.get("audit_writer") is None:
            kwargs["audit_writer"] = FakeAuditWriter()
        result = runner.run(
            driver, config, sleep=clock.sleep, clock=clock, **kwargs
        )
        return result, clock

    def cached_ranker(self, inner, config):
        return result_cache.CachedRanker(
            inner,
            result_cache.ModelResultCache(config.artifacts_dir),
            model=config.ranker_model,
        )

    def cache_files(self, artifacts_dir: str) -> tuple[list[str], list[str]]:
        path = db_mod.resolve_db_path(Path(artifacts_dir))
        conn = db_mod.open_database(path, create=False, readonly=True)
        if conn is None:
            return [], []
        try:
            def keys(kind: str) -> list[str]:
                return [
                    row[0]
                    for row in conn.execute(
                        "SELECT key FROM model_cache WHERE kind = ? ORDER BY key",
                        (kind,),
                    )
                ]

            return keys("ranking"), keys("opener")
        finally:
            conn.close()

    def test_default_ranker_uses_artifacts_dir_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = Path(tmp) / "artifacts"
            config = make_config(
                artifacts_dir=str(artifacts),
                ranker_model="opencode-go/test-model",
            )
            wrapped = runner.default_ranker(config)
            self.assertIsInstance(wrapped, result_cache.CachedRanker)
            self.assertIsInstance(wrapped.inner, ranker_mod.ProfileRanker)
            self.assertEqual(wrapped.model, "opencode-go/test-model")
            self.assertEqual(
                wrapped.cache.db_path,
                artifacts / "hinge.db",
            )
            self.assertFalse((artifacts / "model-cache").exists())

    def test_dry_run_then_live_run_reuses_cached_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = make_config(
                max_likes=1, artifacts_dir=str(Path(tmp) / "artifacts")
            )
            inner = FakeRanker()
            wrapped = self.cached_ranker(inner, config)
            report = runner.dry_run(
                FakeDriver(discover_nodes()),
                config,
                ranker=wrapped,
                qualifier=FakeQualifier(),
                compatibility=FakeCompatibilityEvaluator(),
            )
            opener = "Opener generato per Sofia: Il mio posto preferito"
            self.assertEqual(report.opener, opener)
            self.assertEqual(len(inner.calls), 1)
            self.assertEqual(len(inner.opener_calls), 1)
            next_profile = discover_nodes(
                name="Giulia",
                topic="La mia domenica",
                answer="Sono Giulia e amo la cucina.",
            )
            driver = ComposerFlowDriver(discover_nodes(), next_profile)
            result, _ = self.run_with_clock(driver, config, ranker=wrapped)
            self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
            self.assertEqual(result.likes_sent, 1)
            self.assertEqual(driver.typed, [opener])
            self.assertEqual(len(inner.calls), 1)
            self.assertEqual(len(inner.opener_calls), 1)

    def test_rerun_after_opener_failure_reuses_cached_ranking(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = str(Path(tmp) / "artifacts")
            config = make_config(max_likes=1, artifacts_dir=artifacts)
            inner = FakeRanker(
                opener_error=ranker_mod.RankerUnavailable("opener down")
            )
            wrapped = self.cached_ranker(inner, config)
            first_writer = FakeAuditWriter()
            first, _ = self.run_with_clock(
                FakeDriver(discover_nodes()),
                config,
                ranker=wrapped,
                audit_writer=first_writer,
            )
            self.assertEqual(
                first.stop_reason, runner.STOP_OPENER_GENERATION_FAILED
            )
            self.assertEqual(first.likes_sent, 0)
            self.assertEqual(len(inner.calls), 1)
            self.assertEqual(len(inner.opener_calls), 1)
            first_record = first_writer.records[0]
            self.assertEqual(
                first_record["status"], runner.STOP_OPENER_GENERATION_FAILED
            )
            self.assertIsNotNone(first_record["ranking"])
            self.assertIsNotNone(first_record["selected_prompt"])
            self.assertIsNone(first_record["opener"])
            ranking_files, opener_files = self.cache_files(artifacts)
            self.assertEqual(len(ranking_files), 1)
            self.assertEqual(opener_files, [])

            inner.opener_error = None
            next_profile = discover_nodes(
                name="Giulia",
                topic="La mia domenica",
                answer="Sono Giulia e amo la cucina.",
            )
            writer = FakeAuditWriter()
            driver = ComposerFlowDriver(discover_nodes(), next_profile)
            second, _ = self.run_with_clock(
                driver, config, ranker=wrapped, audit_writer=writer
            )
            opener = "Opener generato per Sofia: Il mio posto preferito"
            self.assertEqual(second.stop_reason, runner.STOP_MAX_LIKES_REACHED)
            self.assertEqual(second.likes_sent, 1)
            self.assertEqual(len(inner.calls), 1)
            self.assertEqual(len(inner.opener_calls), 2)
            self.assertEqual(driver.typed, [opener])
            profile_record = writer.records[0]
            self.assertEqual(profile_record["status"], "sent")
            self.assertEqual(profile_record["ranking"], first_record["ranking"])
            self.assertEqual(
                profile_record["selected_prompt"],
                first_record["selected_prompt"],
            )
            self.assertEqual(profile_record["opener"], opener)

    def test_rerun_after_ranking_failure_calls_model_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = str(Path(tmp) / "artifacts")
            config = make_config(max_likes=1, artifacts_dir=artifacts)
            inner = FakeRanker(
                error=ranker_mod.RankerUnavailable("ranking down")
            )
            wrapped = self.cached_ranker(inner, config)
            first_writer = FakeAuditWriter()
            first, _ = self.run_with_clock(
                FakeDriver(discover_nodes()),
                config,
                ranker=wrapped,
                audit_writer=first_writer,
            )
            self.assertEqual(first.stop_reason, runner.STOP_RANKING_FAILED)
            self.assertEqual(len(inner.calls), 1)
            self.assertEqual(inner.opener_calls, [])
            first_record = first_writer.records[0]
            self.assertEqual(first_record["status"], runner.STOP_RANKING_FAILED)
            self.assertIsNone(first_record["ranking"])
            self.assertIsNone(first_record["selected_prompt"])
            self.assertIsNone(first_record["opener"])
            self.assertFalse(
                (Path(artifacts) / "model-cache").exists()
            )

            inner.error = None
            next_profile = discover_nodes(
                name="Giulia",
                topic="La mia domenica",
                answer="Sono Giulia e amo la cucina.",
            )
            writer = FakeAuditWriter()
            driver = ComposerFlowDriver(discover_nodes(), next_profile)
            second, _ = self.run_with_clock(
                driver, config, ranker=wrapped, audit_writer=writer
            )
            self.assertEqual(second.stop_reason, runner.STOP_MAX_LIKES_REACHED)
            self.assertEqual(len(inner.calls), 2)
            self.assertEqual(len(inner.opener_calls), 1)
            self.assertEqual(
                driver.typed,
                ["Opener generato per Sofia: Il mio posto preferito"],
            )
            profile_record = writer.records[0]
            self.assertEqual(profile_record["status"], "sent")
            self.assertIsNotNone(profile_record["ranking"])
            self.assertIsNotNone(profile_record["selected_prompt"])
            self.assertEqual(
                profile_record["opener"],
                "Opener generato per Sofia: Il mio posto preferito",
            )

    def test_unconfirmed_send_keeps_cache_and_confirmed_send_clears_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = str(Path(tmp) / "artifacts")
            config = make_config(max_likes=1, artifacts_dir=artifacts)
            inner = FakeRanker(opener="Primo opener")
            wrapped = self.cached_ranker(inner, config)

            first_writer = FakeAuditWriter()
            first_driver = ComposerFlowDriver(
                discover_nodes(), discover_nodes()
            )
            first, _ = self.run_with_clock(
                first_driver,
                config,
                ranker=wrapped,
                audit_writer=first_writer,
            )
            self.assertEqual(
                first.stop_reason, runner.STOP_UNCONFIRMED_SEND
            )
            self.assertEqual(first.likes_sent, 0)
            self.assertEqual(first_driver.typed, ["Primo opener"])
            self.assertEqual(len(inner.calls), 1)
            self.assertEqual(len(inner.opener_calls), 1)
            first_record = first_writer.records[0]
            self.assertEqual(first_record["status"], runner.STOP_UNCONFIRMED_SEND)
            self.assertIsNotNone(first_record["ranking"])
            self.assertIsNotNone(first_record["selected_prompt"])
            self.assertEqual(first_record["opener"], "Primo opener")
            ranking_files, opener_files = self.cache_files(artifacts)
            self.assertEqual(len(ranking_files), 1)
            self.assertEqual(len(opener_files), 1)

            next_profile = discover_nodes(
                name="Giulia",
                topic="La mia domenica",
                answer="Sono Giulia e amo la cucina.",
            )
            writer = FakeAuditWriter()
            driver = ComposerFlowDriver(discover_nodes(), next_profile)
            second, _ = self.run_with_clock(
                driver, config, ranker=wrapped, audit_writer=writer
            )
            self.assertEqual(second.stop_reason, runner.STOP_MAX_LIKES_REACHED)
            self.assertEqual(second.likes_sent, 1)
            self.assertEqual(driver.typed, ["Primo opener"])
            self.assertEqual(len(inner.calls), 1)
            self.assertEqual(len(inner.opener_calls), 1)
            profile_record = writer.records[0]
            self.assertEqual(profile_record["status"], "sent")
            self.assertEqual(profile_record["ranking"], first_record["ranking"])
            self.assertEqual(
                profile_record["selected_prompt"],
                first_record["selected_prompt"],
            )
            self.assertEqual(profile_record["opener"], "Primo opener")
            ranking_files, opener_files = self.cache_files(artifacts)
            self.assertEqual(ranking_files, [])
            self.assertEqual(opener_files, [])

            inner.opener = "Nuovo opener"
            next_profile2 = discover_nodes(
                name="Elena",
                topic="Viaggi",
                answer="Sono Elena e amo viaggiare.",
            )
            writer2 = FakeAuditWriter()
            driver2 = ComposerFlowDriver(discover_nodes(), next_profile2)
            third, _ = self.run_with_clock(
                driver2, config, ranker=wrapped, audit_writer=writer2
            )
            self.assertEqual(third.stop_reason, runner.STOP_MAX_LIKES_REACHED)
            self.assertEqual(third.likes_sent, 1)
            self.assertEqual(driver2.typed, ["Nuovo opener"])
            self.assertEqual(len(inner.calls), 2)
            self.assertEqual(len(inner.opener_calls), 2)
            self.assertEqual(writer2.records[0]["opener"], "Nuovo opener")


class PngScreenshotMixin:
    def screenshot(self, path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(sample_screenshot_png())
        self.screenshots.append(str(target))
        return str(target)


class PngFakeDriver(PngScreenshotMixin, FakeDriver):
    pass


class PngComposerFlowDriver(PngScreenshotMixin, ComposerFlowDriver):
    pass


def profile_photo_node(name: str = "Sofia") -> Node:
    return Node(
        desc=f"{name}'s photo",
        bounds=(2, 2, 14, 14),
        center=(8, 8),
    )


class ProfilePhotoRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"

    def run_with_clock(self, driver, config, **kwargs):
        clock = FakeClock()
        kwargs.setdefault("ranker", FakeRanker())
        kwargs.setdefault("qualifier", FakeQualifier())
        kwargs.setdefault("compatibility", FakeCompatibilityEvaluator())
        kwargs.setdefault("audit_writer", FakeAuditWriter())
        result = runner.run(
            driver, config, sleep=clock.sleep, clock=clock, **kwargs
        )
        return result, kwargs["audit_writer"]

    def config(self, **overrides):
        values = dict(
            max_likes=1,
            artifacts_dir=str(self.artifacts),
            openers=(opener_example("Ma sei mio padre"),),
        )
        values.update(overrides)
        return make_config(**values)

    def test_sent_profile_saves_thumbnail_and_references_it(self):
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        driver = PngComposerFlowDriver(
            discover_nodes(extra=[profile_photo_node()]), next_profile
        )
        writer = FakeAuditWriter("run-20261224-120000-000000")
        result, _ = self.run_with_clock(
            driver, self.config(), audit_writer=writer
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.likes_sent, 1)
        profile_record, run_record = writer.records
        expected = (
            "profile-photos/run-20261224-120000-000000/1.png"
        )
        self.assertEqual(profile_record["photo"], expected)
        saved = self.artifacts / expected
        self.assertTrue(saved.is_file())
        self.assertTrue(saved.read_bytes().startswith(b"\x89PNG"))
        self.assertNotIn("photo", run_record)

    def test_skipped_profile_saves_thumbnail(self):
        driver = PngFakeDriver(
            discover_nodes(
                name="Alex",
                topic="Weekend plans",
                answer="I love hiking and coffee on weekends.",
                extra=[profile_photo_node("Alex")],
            )
        )

        def on_tap(drv, node):
            if states.has_label([node], states.SKIP_PATTERN):
                drv.nodes = limit_nodes()

        driver.on_tap = on_tap
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            self.config(),
            qualifier=FakeQualifier(qualified=False),
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_LIMIT_REACHED)
        self.assertEqual(result.skipped, 1)
        profile_record, _ = writer.records
        self.assertEqual(profile_record["status"], "skipped")
        self.assertEqual(
            profile_record["photo"], "profile-photos/run-fake/1.png"
        )
        self.assertTrue(
            (self.artifacts / "profile-photos/run-fake/1.png").is_file()
        )

    def test_stopped_profile_after_extraction_keeps_thumbnail(self):
        driver = PngFakeDriver(
            discover_nodes(extra=[profile_photo_node()])
        )
        fake = FakeRanker(
            error=ranker_mod.RankerUnavailable("opencode unavailable")
        )
        writer = FakeAuditWriter()
        result, _ = self.run_with_clock(
            driver,
            self.config(),
            ranker=fake,
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_RANKING_FAILED)
        profile_record, _ = writer.records
        self.assertEqual(profile_record["status"], "ranking_failed")
        self.assertEqual(
            profile_record["photo"], "profile-photos/run-fake/1.png"
        )
        self.assertTrue(
            (self.artifacts / "profile-photos/run-fake/1.png").is_file()
        )

    def test_missing_photo_card_or_invalid_screenshot_omits_photo(self):
        next_profile = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Sono Giulia e amo la cucina.",
        )
        cases = (
            (
                "missing card",
                PngComposerFlowDriver(discover_nodes(), next_profile),
            ),
            (
                "invalid screenshot",
                ComposerFlowDriver(discover_nodes(), next_profile),
            ),
        )
        for label, driver in cases:
            with self.subTest(label=label):
                artifacts = Path(self.tmp.name) / f"artifacts-{label.replace(' ', '-')}"
                writer = FakeAuditWriter()
                result, _ = self.run_with_clock(
                    driver,
                    self.config(artifacts_dir=str(artifacts)),
                    audit_writer=writer,
                )
                self.assertEqual(
                    result.stop_reason, runner.STOP_MAX_LIKES_REACHED
                )
                self.assertEqual(result.likes_sent, 1)
                profile_record, _ = writer.records
                self.assertNotIn("photo", profile_record)
                self.assertFalse((artifacts / "profile-photos").exists())

    def test_dry_run_and_inspect_write_no_profile_photos(self):
        driver = PngFakeDriver(
            discover_nodes(extra=[profile_photo_node()])
        )
        report = runner.dry_run(
            driver,
            self.config(),
            ranker=FakeRanker(),
            qualifier=FakeQualifier(),
            compatibility=FakeCompatibilityEvaluator(),
        )
        self.assertEqual(report.profile_name, "Sofia")
        inspect_driver = PngFakeDriver(
            discover_nodes(extra=[profile_photo_node()])
        )
        inspect_report = runner.inspect_profile(
            inspect_driver,
            self.config(),
            qualifier=FakeQualifier(),
        )
        self.assertEqual(inspect_report.profile_name, "Sofia")
        self.assertFalse((self.artifacts / "profile-photos").exists())
        self.assertEqual(driver.screenshots, [])
        self.assertEqual(inspect_driver.screenshots, [])


if __name__ == "__main__":
    unittest.main()
