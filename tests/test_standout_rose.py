from __future__ import annotations

import unittest

from hinge_auto import compatibility, location, ranker as ranker_mod, runner, states
from tests.fixtures import (
    FakeAuditWriter,
    FakeCompatibilityEvaluator,
    FakeDriver,
    FakeQualificationClient,
    FakeQualifier,
    FakeRanker,
    FakeStandoutSelector,
    composer_nodes,
    discover_nodes,
    opener_example,
    opener_examples,
    pos_node,
    rose_sent_confirmation_nodes,
    send_confirmation_nodes,
    sender_persona,
    standout_composer_nodes,
    standout_profile_nodes,
    standouts_carousel_nodes,
    standouts_end_nodes,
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
        max_likes=1,
        settle_delay_sec=0.0,
        timeout_sec=1.0,
        poll_interval_sec=0.5,
        limit_markers=["out of likes"],
        artifacts_dir="artifacts",
        prioritize_standout_rose=True,
    )
    values.update(overrides)
    return runner.Config(**values)


class StandoutFlowDriver(FakeDriver):
    """Fake device walking Discover -> Standouts -> rose composer -> Discover."""

    def __init__(
        self,
        cards,
        *,
        roses: int = 1,
        initial_discover=None,
        next_discover=None,
        screen_size=(540, 1200),
        rose_confirmation: bool = False,
    ) -> None:
        self.cards = list(cards)
        self.roses = roses
        self.rose_confirmation = rose_confirmation
        self.initial_discover = list(
            initial_discover if initial_discover is not None else discover_nodes()
        )
        self.next_discover = list(
            next_discover
            if next_discover is not None
            else discover_nodes(
                name="Giulia",
                topic="La mia domenica",
                answer="Sono Giulia e amo la cucina.",
            )
        )
        self.screen = "discover"
        self.carousel_index = 0
        self.composer_full = False
        self.rose_sends = 0
        super().__init__(
            list(self.initial_discover),
            on_tap=self._tap,
            on_swipe=self._swipe,
            screen_size=screen_size,
        )

    def _card(self):
        return self.cards[self.carousel_index]

    def _show_carousel(self) -> None:
        self.nodes = standouts_carousel_nodes(
            self.cards, self.carousel_index, roses=self.roses
        )

    def _tap(self, driver, node) -> None:
        label = node.label.strip()
        folded = label.casefold()
        if self.screen == "discover":
            if folded == "standouts":
                self.screen = "carousel"
                self.carousel_index = 0
                self.composer_full = False
                self._show_carousel()
                return
            if states.has_label([node], states.LIKE_PATTERNS):
                self.nodes = composer_nodes()
                return
            if states.has_label([node], states.COMPOSER_INPUT_PATTERNS):
                self.nodes = composer_nodes(with_message=True)
                return
            if states.has_label([node], states.SEND_PATTERNS):
                self.nodes = send_confirmation_nodes()
                return
            if states.has_label([node], states.CONFIRM_SEND_PATTERNS):
                self.nodes = list(self.next_discover)
                return
            return
        if self.screen in ("carousel", "end"):
            if folded == "back to start":
                self.screen = "carousel"
                self.carousel_index = 0
                self.composer_full = False
                self._show_carousel()
                return
            if folded == "discover":
                self.screen = "discover"
                self.nodes = list(self.initial_discover)
                return
            if self.screen == "carousel" and not label:
                self.screen = "profile"
                card = self._card()
                self.nodes = standout_profile_nodes(
                    card["name"],
                    card["topic"],
                    card["answer"],
                    extra=card.get("extra_prompt_nodes", ()),
                )
                return
            return
        if self.screen == "profile":
            if folded == "back":
                self.screen = "carousel"
                self.composer_full = False
                self._show_carousel()
                return
            if states.has_label(
                [node], states.LIKE_PATTERNS
            ) or label.startswith("Option:"):
                self.screen = "composer"
                self.composer_full = False
                card = self._card()
                self.nodes = standout_composer_nodes(
                    card["name"],
                    card["topic"],
                    card["answer"],
                    include_send=False,
                )
                return
            return
        if self.screen == "composer":
            card = self._card()
            if states.has_label([node], states.COMPOSER_INPUT_PATTERNS):
                self.composer_full = True
                self.nodes = standout_composer_nodes(
                    card["name"],
                    card["topic"],
                    card["answer"],
                    with_message=True,
                )
                return
            if states.has_label([node], states.ROSE_SEND_PATTERNS):
                self.roses -= 1
                self.rose_sends += 1
                self.composer_full = False
                if self.rose_confirmation:
                    self.screen = "rose_sent_modal"
                    self.nodes = rose_sent_confirmation_nodes()
                else:
                    self.screen = "carousel"
                    self._show_carousel()
                return
        if self.screen == "rose_sent_modal":
            if folded == "not now":
                self.screen = "carousel"
                self._show_carousel()
            return

    def _swipe(self, driver, start, end, duration_ms) -> None:
        dx = abs(start[0] - end[0])
        dy = abs(start[1] - end[1])
        if self.screen == "carousel" and dx > dy:
            if start[0] > end[0]:
                if self.carousel_index + 1 < len(self.cards):
                    self.carousel_index += 1
                    self._show_carousel()
                else:
                    self.screen = "end"
                    self.nodes = standouts_end_nodes(roses=self.roses)
            else:
                if self.carousel_index > 0:
                    self.carousel_index -= 1
                    self._show_carousel()
            return
        if self.screen == "composer" and not self.composer_full and dy > dx:
            if start[1] > end[1]:
                self.composer_full = True
                card = self._card()
                self.nodes = standout_composer_nodes(
                    card["name"],
                    card["topic"],
                    card["answer"],
                    with_message=False,
                )
            return


def cards_three():
    return [
        {
            "name": "Ros",
            "topic": "Do you agree or disagree that",
            "answer": "il signore degli anelli è la migliore trilogia",
        },
        {
            "name": "Ilaria",
            "topic": "First round is on me if",
            "answer": "Fingi di farmi una proposta di matrimonio",
        },
        {
            "name": "Giulia",
            "topic": "I go crazy for",
            "answer": "La parmigiana di melanzane al forno",
        },
    ]


class StandoutRoseRunnerTests(unittest.TestCase):
    def run_with_clock(self, driver, config, **kwargs):
        clock = FakeClock()
        kwargs.setdefault("ranker", FakeRanker())
        kwargs.setdefault("qualifier", FakeQualifier())
        kwargs.setdefault("compatibility", FakeCompatibilityEvaluator())
        kwargs.setdefault("standout_selector", FakeStandoutSelector())
        kwargs.setdefault("audit_writer", FakeAuditWriter())
        result = runner.run(
            driver, config, sleep=clock.sleep, clock=clock, **kwargs
        )
        return result, clock

    def test_age_hard_rule_excludes_standout_candidate_before_selection(self):
        cards = cards_three()
        cards[0]["extra_prompt_nodes"] = vitals_nodes(
            [("Age", "36")], y=980
        )
        driver = StandoutFlowDriver(cards, roses=1)
        selector = FakeStandoutSelector(selected_id="c1")
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            ranker=FakeRanker(),
        )
        self.assertEqual(len(selector.calls), 1)
        self.assertEqual(len(selector.calls[0]["profiles"]), 2)
        self.assertEqual(
            [profile.name for profile in selector.calls[0]["profiles"]],
            ["Ilaria", "Giulia"],
        )
        self.assertEqual(result.rose_candidates_scanned, 3)
        self.assertEqual(result.rose_candidates_eligible, 2)
        self.assertEqual(result.roses_sent, 1)

    def test_rose_is_prioritized_on_selected_standout_then_discover_runs(self):
        driver = StandoutFlowDriver(cards_three(), roses=1)
        selector = FakeStandoutSelector(selected_id="c2")
        ranker = FakeRanker()
        writer = FakeAuditWriter()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            ranker=ranker,
            audit_writer=writer,
        )

        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 1)
        self.assertEqual(result.rose_status, "sent")
        self.assertEqual(result.rose_remaining, 1)
        self.assertEqual(result.rose_candidates_scanned, 3)
        self.assertEqual(result.rose_candidates_eligible, 3)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(
            [record["record"] for record in writer.records],
            ["rose", "profile", "run"],
        )
        rose_record, _, run_record = writer.records
        self.assertEqual(rose_record["profile_name"], "Ilaria")
        self.assertEqual(rose_record["card_index"], 1)
        self.assertEqual(rose_record["status"], "sent")
        self.assertEqual(
            rose_record["vitals"],
            [{"label": "Lives in", "value": "Napoli"}],
        )
        self.assertEqual(
            rose_record["prompts"],
            [
                {
                    "kind": "text",
                    "topic": "First round is on me if",
                    "answer": "Fingi di farmi una proposta di matrimonio",
                }
            ],
        )
        self.assertEqual(
            rose_record["qualification"]["verdict"], "in_campania"
        )
        self.assertEqual(
            rose_record["selection"],
            {
                "selected_id": "c2",
                "order": ["c2", "c1", "c3"],
                "evidence": ["Shared interests"],
                "reason": "Most compatible standout.",
                "candidate_count": 3,
            },
        )
        self.assertEqual(
            rose_record["ranking"]["order"][0]["topic"],
            "First round is on me if",
        )
        self.assertEqual(
            rose_record["selected_prompt"],
            {
                "kind": "text",
                "topic": "First round is on me if",
                "answer": "Fingi di farmi una proposta di matrimonio",
                "options": [],
            },
        )
        self.assertEqual(
            rose_record["opener"],
            "Opener generato per Ilaria: First round is on me if",
        )
        self.assertEqual(
            run_record["roses_sent"],
            1,
        )
        self.assertEqual(run_record["rose_status"], "sent")
        self.assertEqual(run_record["rose_remaining"], 1)
        self.assertEqual(run_record["rose_candidates_scanned"], 3)
        self.assertEqual(run_record["rose_candidates_eligible"], 3)
        self.assertEqual(run_record["likes_sent"], 1)
        self.assertEqual(driver.rose_sends, 1)
        self.assertEqual(len(selector.calls), 1)
        self.assertEqual(
            [profile.name for profile in selector.calls[0]["profiles"]],
            ["Ros", "Ilaria", "Giulia"],
        )
        self.assertEqual(
            driver.typed,
            [
                "Opener generato per Ilaria: First round is on me if",
                "Opener generato per Sofia: Il mio posto preferito",
            ],
        )
        self.assertEqual(
            [call["profile"].name for call in ranker.opener_calls],
            ["Ilaria", "Sofia"],
        )
        labels = [node.label for node in driver.taps]
        self.assertIn("Back to start", labels)
        self.assertIn("Send a Rose with message", labels)
        self.assertTrue(
            any(label == "Back" for label in labels)
        )
        self.assertIn("Roses sent: 1", result.format_summary())

    def test_no_rose_available_skips_standouts_and_runs_discover(self):
        driver = StandoutFlowDriver(cards_three(), roses=0)
        selector = FakeStandoutSelector()
        ranker = FakeRanker()
        writer = FakeAuditWriter()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            ranker=ranker,
            audit_writer=writer,
        )

        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 0)
        self.assertEqual(result.rose_status, "unavailable")
        self.assertEqual(result.rose_remaining, 0)
        self.assertEqual(result.rose_candidates_scanned, 0)
        self.assertEqual(result.rose_candidates_eligible, 0)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(
            [record["record"] for record in writer.records], ["profile", "run"]
        )
        self.assertEqual(writer.records[-1]["rose_status"], "unavailable")
        self.assertEqual(writer.records[-1]["roses_sent"], 0)
        self.assertEqual(driver.rose_sends, 0)
        self.assertEqual(selector.calls, [])
        self.assertEqual(
            driver.typed,
            ["Opener generato per Sofia: Il mio posto preferito"],
        )

    def test_selection_failure_skips_rose_and_continues_discover(self):
        driver = StandoutFlowDriver(cards_three(), roses=1)
        selector = FakeStandoutSelector(
            error=compatibility.CompatibilityUnavailable("model down")
        )
        writer = FakeAuditWriter()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            audit_writer=writer,
        )

        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 0)
        self.assertEqual(result.rose_status, "selection_failed")
        self.assertEqual(result.rose_remaining, 1)
        self.assertEqual(result.rose_candidates_scanned, 3)
        self.assertEqual(result.rose_candidates_eligible, 3)
        self.assertEqual(result.likes_sent, 1)
        self.assertNotIn("rose", [r["record"] for r in writer.records])
        self.assertEqual(writer.records[-1]["rose_status"], "selection_failed")
        self.assertEqual(driver.rose_sends, 0)
        self.assertEqual(len(selector.calls), 1)
        self.assertEqual(len(selector.calls[0]["profiles"]), 3)
        self.assertEqual(driver.typed, ["Opener generato per Sofia: Il mio posto preferito"])

    def test_location_filtered_candidate_index_navigation_uses_real_card_index(self):
        driver = StandoutFlowDriver(cards_three(), roses=1)
        selector = FakeStandoutSelector(selected_id="c1")
        qualifier = FakeQualifier(
            results=(
                location.QualificationResult(
                    qualified=False,
                    source="deterministic",
                    verdict="not_campania",
                    reason="No Campania cues.",
                ),
                location.QualificationResult(
                    qualified=True,
                    source="deterministic",
                    verdict="in_campania",
                    reason="Campania cue.",
                ),
                location.QualificationResult(
                    qualified=False,
                    source="deterministic",
                    verdict="not_campania",
                    reason="No Campania cues.",
                ),
            )
        )
        ranker = FakeRanker()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            qualifier=qualifier,
            ranker=ranker,
        )
        self.assertEqual(result.roses_sent, 1)
        self.assertEqual(driver.rose_sends, 1)
        self.assertEqual(len(selector.calls), 1)
        self.assertEqual(
            [profile.name for profile in selector.calls[0]["profiles"]],
            ["Ilaria"],
        )
        self.assertEqual(
            driver.typed[0],
            "Opener generato per Ilaria: First round is on me if",
        )

    def test_no_candidates_records_status_and_no_rose_record(self):
        driver = StandoutFlowDriver(cards_three(), roses=1)
        selector = FakeStandoutSelector()
        writer = FakeAuditWriter()
        not_qualified = location.QualificationResult(
            qualified=False,
            source="deterministic",
            verdict="not_campania",
            reason="No Campania cues.",
        )
        qualified = location.QualificationResult(
            qualified=True,
            source="deterministic",
            verdict="in_campania",
            reason="Campania cue.",
        )
        qualifier = FakeQualifier(
            results=(not_qualified, not_qualified, not_qualified, qualified)
        )
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            qualifier=qualifier,
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 0)
        self.assertEqual(result.rose_status, "no_candidates")
        self.assertEqual(result.rose_candidates_scanned, 3)
        self.assertEqual(result.rose_candidates_eligible, 0)
        self.assertEqual(selector.calls, [])
        self.assertNotIn("rose", [r["record"] for r in writer.records])
        self.assertEqual(writer.records[-1]["rose_status"], "no_candidates")
        self.assertEqual(result.likes_sent, 1)

    def test_post_selection_failure_writes_failed_rose_record_with_stop_reason(self):
        driver = StandoutFlowDriver(cards_three(), roses=1)
        selector = FakeStandoutSelector(selected_id="c2")
        ranker = FakeRanker(
            error=ranker_mod.RankerUnavailable("ranking model down")
        )
        writer = FakeAuditWriter()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            ranker=ranker,
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_RANKING_FAILED)
        self.assertEqual(result.roses_sent, 0)
        self.assertEqual(result.rose_status, "failed")
        self.assertEqual(driver.rose_sends, 0)
        self.assertEqual(
            [record["record"] for record in writer.records], ["rose", "run"]
        )
        rose_record, run_record = writer.records
        self.assertEqual(rose_record["status"], runner.STOP_RANKING_FAILED)
        self.assertEqual(rose_record["profile_name"], "Ilaria")
        self.assertEqual(rose_record["card_index"], 1)
        self.assertEqual(rose_record["selection"]["selected_id"], "c2")
        self.assertIsNone(rose_record["ranking"])
        self.assertIsNone(rose_record["selected_prompt"])
        self.assertIsNone(rose_record["opener"])
        self.assertEqual(run_record["roses_sent"], 0)
        self.assertEqual(run_record["rose_status"], "failed")
        self.assertEqual(run_record["rose_candidates_scanned"], 3)
        self.assertEqual(run_record["rose_candidates_eligible"], 3)
        self.assertEqual(run_record["stop_reason"], runner.STOP_RANKING_FAILED)

    def test_rose_and_run_audit_write_failures_do_not_alter_sent_run(self):
        class FailingAuditWriter(FakeAuditWriter):
            def write(self, record):
                kind = dict(record).get("record")
                if kind in ("rose", "run"):
                    raise RuntimeError("audit boom")
                return super().write(record)

        driver = StandoutFlowDriver(cards_three(), roses=1)
        selector = FakeStandoutSelector(selected_id="c2")
        writer = FailingAuditWriter()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            audit_writer=writer,
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 1)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(driver.rose_sends, 1)
        self.assertEqual(
            driver.typed,
            [
                "Opener generato per Ilaria: First round is on me if",
                "Opener generato per Sofia: Il mio posto preferito",
            ],
        )
        self.assertEqual(
            [record["record"] for record in writer.records], ["profile"]
        )

    def test_only_first_four_standout_profiles_are_evaluated(self):
        cards = cards_three() + [
            {
                "name": "Anna",
                "topic": "Prompt A",
                "answer": "Answer A",
            },
            {
                "name": "Camilla",
                "topic": "Prompt B",
                "answer": "Answer B",
            },
            {
                "name": "Giusy",
                "topic": "Prompt C",
                "answer": "Answer C",
            },
        ]
        driver = StandoutFlowDriver(cards, roses=1)
        selector = FakeStandoutSelector(selected_id="c2")
        ranker = FakeRanker()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            ranker=ranker,
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 1)
        self.assertEqual(result.rose_candidates_scanned, 4)
        self.assertEqual(result.rose_candidates_eligible, 4)
        self.assertEqual(
            [profile.name for profile in selector.calls[0]["profiles"]],
            ["Ros", "Ilaria", "Giulia", "Anna"],
        )
        self.assertEqual(
            driver.typed[0],
            "Opener generato per Ilaria: First round is on me if",
        )

    def test_re_reads_screen_and_reverse_swipes_when_end_bounces_to_card(self):
        cards = cards_three() + [
            {"name": "Anna", "topic": "Prompt A", "answer": "Answer A"},
            {"name": "Camilla", "topic": "Prompt B", "answer": "Answer B"},
            {"name": "Giusy", "topic": "Prompt C", "answer": "Answer C"},
        ]
        driver = StandoutFlowDriver(cards, roses=1)

        class BouncingSelector(FakeStandoutSelector):
            def select(self, profiles, *, sender):
                result = super().select(profiles, sender=sender)
                # Simulate Hinge snapping from the end screen back to the last
                # card while the model call was in flight.
                driver.screen = "carousel"
                driver.carousel_index = len(driver.cards) - 1
                driver.composer_full = False
                driver._show_carousel()
                return result

        selector = BouncingSelector(selected_id="c1")
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver, config, standout_selector=selector
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 1)
        self.assertEqual(driver.rose_sends, 1)
        self.assertEqual(
            driver.typed[0],
            "Opener generato per Ros: Do you agree or disagree that",
        )

    def test_option_prompt_targets_option_row_and_sends_rose(self):
        cards = [
            {
                "name": "S",
                "topic": "Dating me is like",
                "answer": "being with a black cat",
                "extra_prompt_nodes": [
                    pos_node(
                        desc="Prompt: We'll instantly hit it off if",
                        y=1000,
                    ),
                    pos_node(
                        desc="Option: into anime, kdrama",
                        y=1060,
                    ),
                ],
            }
        ]
        class OptionThenDefaultRanker(FakeRanker):
            def __init__(self):
                super().__init__()
                self.first = True

            def rank(self, profile, *, screenshots=None):
                self.selected_id = "p2" if self.first else None
                self.first = False
                return super().rank(profile, screenshots=screenshots)

        driver = StandoutFlowDriver(cards, roses=1)
        selector = FakeStandoutSelector(selected_id="c1")
        ranker = OptionThenDefaultRanker()
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver,
            config,
            standout_selector=selector,
            ranker=ranker,
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 1)
        self.assertEqual(driver.rose_sends, 1)
        self.assertEqual(len(ranker.calls), 2)
        self.assertEqual(ranker.calls[0]["profile"].name, "S")
        self.assertEqual(
            [prompt.kind for prompt in ranker.calls[0]["profile"].prompts],
            ["text", "option"],
        )
        self.assertIn(
            "Option: into anime, kdrama",
            [node.label for node in driver.taps],
        )
        self.assertEqual(
            driver.typed[0],
            "Opener generato per S: We'll instantly hit it off if",
        )

    def test_rose_sent_confirmation_modal_counts_sent_and_dismisses_with_not_now(self):
        driver = StandoutFlowDriver(
            cards_three(), roses=1, rose_confirmation=True
        )
        selector = FakeStandoutSelector(selected_id="c2")
        config = make_config(
            max_likes=1, openers=(opener_example("Ma sei mio padre"),)
        )
        result, _ = self.run_with_clock(
            driver, config, standout_selector=selector
        )
        self.assertEqual(result.stop_reason, runner.STOP_MAX_LIKES_REACHED)
        self.assertEqual(result.roses_sent, 1)
        self.assertEqual(result.likes_sent, 1)
        self.assertEqual(driver.rose_sends, 1)
        tap_labels = [node.label for node in driver.taps]
        self.assertIn("Not now", tap_labels)
        self.assertNotIn("Buy more roses", tap_labels)


if __name__ == "__main__":
    unittest.main()
