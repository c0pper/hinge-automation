from __future__ import annotations

import unittest

from hinge_auto import states
from hinge_auto.ui import Node
from tests.fixtures import (
    composer_nodes,
    discover_nodes,
    limit_nodes,
    scroll_snapshot,
    rose_sent_confirmation_nodes,
    send_confirmation_nodes,
    standout_composer_nodes,
    standout_profile_nodes,
    standouts_carousel_nodes,
    standouts_end_nodes,
    unknown_nodes,
    vitals_nodes,
)


class ClassifyScreenTests(unittest.TestCase):
    def test_synthetic_discover_fixture_is_discover_profile(self):
        self.assertEqual(
            states.classify_screen(discover_nodes(), ["out of likes"]),
            states.DISCOVER_PROFILE,
        )

    def test_limit_prompt_is_detected_with_configured_markers(self):
        self.assertEqual(
            states.classify_screen(limit_nodes(), ["out of likes", "subscribe"]),
            states.LIMIT_PROMPT,
        )

    def test_limit_overlay_wins_over_underlying_discover_controls(self):
        nodes = discover_nodes(extra=limit_nodes())
        self.assertEqual(
            states.classify_screen(nodes, ["out of likes"]),
            states.LIMIT_PROMPT,
        )

    def test_unknown_screen_fixture(self):
        self.assertEqual(
            states.classify_screen(unknown_nodes(), ["out of likes"]),
            states.UNKNOWN_SCREEN,
        )

    def test_like_photo_prompt_label_is_recognized_as_discover(self):
        nodes = discover_nodes(like_label="Like photo prompt")
        self.assertEqual(states.classify_screen(nodes), states.DISCOVER_PROFILE)

    def test_like_photo_prompt_label_is_excluded_from_profile_text(self):
        profile = states.extract_profile(
            discover_nodes(like_label="Like photo prompt")
        )
        self.assertNotIn("Like photo prompt", profile.visible_text)

    def test_like_video_prompt_label_is_recognized_as_discover(self):
        nodes = discover_nodes(
            like_label="Like video prompt",
            extra=[
                Node(desc="Betty's video"),
                Node(desc="Unmute video"),
                Node(desc="Video prompt: A short clip"),
                Node(desc="Elapsed time: 2 seconds"),
            ],
        )
        self.assertEqual(states.classify_screen(nodes), states.DISCOVER_PROFILE)
        profile = states.extract_profile(nodes)
        self.assertNotIn("Like video prompt", profile.visible_text)
        self.assertNotIn("Unmute video", profile.visible_text)
        self.assertNotIn("Elapsed time: 2 seconds", profile.visible_text)

    def test_discover_requires_like_and_skip_controls(self):
        only_like = [n for n in discover_nodes() if "Skip " not in n.desc]
        self.assertEqual(states.classify_screen(only_like), states.UNKNOWN_SCREEN)

    def test_like_control_under_bottom_nav_is_not_tappable(self):
        from hinge_auto.profile import Prompt
        from tests.fixtures import text_prompt_nodes

        nodes = scroll_snapshot(
            text_prompt_nodes("First", "Sono primo.", y=1900),
            name="Sofia",
            like_labels=[("Like photo", 1200), ("Like prompt", 2220)],
        )
        prompt = Prompt(kind="text", topic="First", answer="Sono primo.")
        # The nearest matching prompt control is covered by the bottom nav;
        # another card's Like photo must not be substituted for it.
        self.assertIsNone(states.find_card_like_control(nodes, prompt))
        nav_node = next(
            n for n in nodes if n.desc == "Profile Hub"
        )
        self.assertFalse(states.is_safe_tap_target(nav_node, nodes))

    def test_chosen_prompt_taps_own_like_not_visible_card_above(self):
        from hinge_auto.profile import Prompt

        def card(desc, *, x1=60, y1=0, x2=1020, y2=0, c=None):
            if c is None:
                c = ((x1 + x2) // 2, (y1 + y2) // 2)
            return Node(
                desc=desc,
                center=c,
                bounds=(x1, y1, x2, y2),
                clickable=x2 - x1 <= 200,
            )

        nodes = [
            card("Prompt: Previous", y1=1000, y2=1500),
            card("Like prompt", x1=846, y1=1356, x2=990, y2=1500),
            card(
                "Prompt: Chosen Answer: something",
                y1=1682,
                y2=2184,
            ),
            card("Like prompt", x1=846, y1=2027, x2=990, y2=2171),
            card("Discover", x1=0, y1=2184, x2=216, y2=2268),
        ]
        prompt = Prompt(
            kind="text",
            topic="Chosen",
            answer="something",
            anchor="Prompt: Chosen Answer: something",
        )
        selected = states.find_card_like_control(nodes, prompt)
        self.assertIsNotNone(selected)
        self.assertEqual(selected.center, (918, 2099))

    def test_text_prompt_never_falls_back_to_photo_like_control(self):
        from hinge_auto.profile import Prompt
        from tests.fixtures import text_prompt_nodes

        nodes = scroll_snapshot(
            text_prompt_nodes("Chosen", "Answer.", y=650),
            name="Sofia",
            like_labels=[("Like photo prompt", 750)],
        )
        prompt = Prompt(
            kind="text",
            topic="Chosen",
            answer="Answer.",
            anchor="Prompt: Chosen",
        )
        self.assertIsNone(states.find_card_like_control(nodes, prompt))

    def test_option_prompt_targets_matching_option_row(self):
        from hinge_auto.profile import Prompt

        nodes = [
            Node(
                desc="Prompt: We'll instantly hit it off if",
                center=(180, 700),
                bounds=(58, 687, 300, 713),
            ),
            Node(
                desc="Option: you like gym",
                center=(270, 800),
                bounds=(58, 755, 482, 842),
            ),
            Node(
                desc="Option: into anime, kdrama",
                center=(270, 900),
                bounds=(58, 855, 482, 942),
            ),
            Node(
                desc="Prompt: Dating me is like.",
                center=(180, 1050),
                bounds=(58, 1037, 300, 1063),
            ),
        ]
        prompt = Prompt(
            kind="option",
            topic="We'll instantly hit it off if",
            options=("you like gym", "into anime, kdrama"),
        )
        selected = states.find_card_like_control(nodes, prompt, option_index=1)
        self.assertIsNotNone(selected)
        self.assertEqual(selected.desc, "Option: into anime, kdrama")
        self.assertEqual(selected.center, (270, 900))
        default = states.find_card_like_control(nodes, prompt)
        self.assertEqual(default.desc, "Option: you like gym")

    def test_like_control_after_next_prompt_heading_is_not_tapped(self):
        from hinge_auto.profile import Prompt
        from tests.fixtures import text_prompt_nodes

        nodes = scroll_snapshot(
            [
                *text_prompt_nodes("Chosen", "Answer.", y=650),
                *text_prompt_nodes("Next", "Other answer.", y=900),
            ],
            name="Sofia",
            like_labels=[("Like prompt", 950)],
        )
        prompt = Prompt(
            kind="text",
            topic="Chosen",
            answer="Answer.",
            anchor="Prompt: Chosen",
        )
        self.assertIsNone(states.find_card_like_control(nodes, prompt))

    def test_photo_prompt_uses_its_photo_card_like_control(self):
        from hinge_auto.profile import Prompt

        nodes = [
            Node(
                desc="Photo prompt: Sunday",
                center=(448, 584),
                bounds=(132, 555, 765, 614),
            ),
            Node(
                desc="Sofia's photo",
                center=(540, 1142),
                bounds=(60, 662, 1020, 1622),
            ),
            Node(
                desc="Like photo prompt",
                center=(918, 1520),
                bounds=(846, 1448, 990, 1592),
                clickable=True,
            ),
            Node(
                desc="Prompt: Next",
                center=(540, 1800),
                bounds=(60, 1682, 1020, 2184),
            ),
            Node(
                desc="Like prompt",
                center=(918, 2099),
                bounds=(846, 2027, 990, 2171),
                clickable=True,
            ),
        ]
        prompt = Prompt(
            kind="photo",
            topic="Sunday",
            anchor="Photo prompt: Sunday",
        )
        selected = states.find_card_like_control(nodes, prompt)
        self.assertIsNotNone(selected)
        self.assertEqual(selected.center, (918, 1520))

    def test_captured_composer_fixture_is_recognized(self):
        self.assertEqual(
            states.classify_screen(composer_nodes()), states.LIKE_COMPOSER
        )

    def test_typed_composer_fixture_is_recognized(self):
        self.assertEqual(
            states.classify_screen(composer_nodes(with_message=True)),
            states.LIKE_COMPOSER,
        )

    def test_composer_overlay_wins_over_underlying_discover(self):
        nodes = discover_nodes() + composer_nodes()
        self.assertEqual(states.classify_screen(nodes), states.LIKE_COMPOSER)

    def test_composer_without_send_control_is_unknown(self):
        nodes = [n for n in composer_nodes() if n.desc != "Send like"]
        self.assertEqual(states.classify_screen(nodes), states.UNKNOWN_SCREEN)

    def test_rose_action_alone_is_not_a_like_send_control(self):
        nodes = [n for n in composer_nodes() if n.desc != "Send like"]
        nodes.append(composer_nodes(send_label="Send a Rose with message")[2])
        self.assertEqual(states.classify_screen(nodes), states.UNKNOWN_SCREEN)

    def test_rose_sent_confirmation_modal_is_recognized(self):
        nodes = rose_sent_confirmation_nodes()
        self.assertEqual(
            states.classify_screen(nodes), states.ROSE_SENT_CONFIRMATION
        )
        dismiss = states.find_label(nodes, states.ROSE_SENT_DISMISS_PATTERNS)
        self.assertIsNotNone(dismiss)
        self.assertEqual(dismiss.label, "Not now")

    def test_captured_send_confirmation_sheet_is_recognized(self):
        self.assertEqual(
            states.classify_screen(send_confirmation_nodes()),
            states.SEND_CONFIRMATION,
        )

    def test_send_confirmation_requires_captured_labels(self):
        self.assertEqual(
            states.classify_screen([composer_nodes(send_label="Send Like")[2]]),
            states.LIKE_COMPOSER,
        )

    def test_composer_send_control_without_input_label_is_still_composer(self):
        nodes = [n for n in composer_nodes() if n.desc != "Edit comment"]
        self.assertEqual(states.classify_screen(nodes), states.LIKE_COMPOSER)

    def test_vitals_only_mid_scroll_screen_is_discover_profile(self):
        nodes = scroll_snapshot(
            vitals_nodes([("Age", "28"), ("Job", "Engineer")], y=800),
            like_labels=(),
        )
        self.assertFalse(states.has_label(nodes, states.LIKE_PATTERNS))
        self.assertEqual(states.classify_screen(nodes), states.DISCOVER_PROFILE)

    def test_mid_scroll_profiles_below_fold_are_still_discover(self):
        # A profile card snapshot scrolled to a prompt with no Like nearby.
        nodes = scroll_snapshot(
            [Node(desc="Photo prompt: La mia foto", center=(540, 800))],
            like_labels=(),
        )
        self.assertEqual(states.classify_screen(nodes), states.DISCOVER_PROFILE)

    def test_overlays_win_over_scrolled_profile_without_like_control(self):
        profile = scroll_snapshot(like_labels=())
        self.assertEqual(
            states.classify_screen(profile + limit_nodes(), ["out of likes"]),
            states.LIMIT_PROMPT,
        )
        self.assertEqual(
            states.classify_screen(profile + composer_nodes()),
            states.LIKE_COMPOSER,
        )
        self.assertEqual(
            states.classify_screen(profile + send_confirmation_nodes()),
            states.SEND_CONFIRMATION,
        )



class StandoutsStateTests(unittest.TestCase):
    def test_carousel_rose_count_is_read(self):
        cards = [{"name": "Ros", "topic": "Q", "answer": "A"}]
        nodes = standouts_carousel_nodes(cards, roses=1)
        self.assertEqual(states.classify_screen(nodes), states.STANDOUTS)
        self.assertEqual(states.rose_count(nodes), 1)
        self.assertEqual(states.find_bottom_nav(nodes, "Standouts").center, (162, 1160))

    def test_zero_roses_still_classifies_as_standouts(self):
        cards = [{"name": "Ros", "topic": "Q", "answer": "A"}]
        nodes = standouts_carousel_nodes(cards, roses=0)
        self.assertEqual(states.rose_count(nodes), 0)
        self.assertEqual(states.classify_screen(nodes), states.STANDOUTS)

    def test_end_screen_has_standout_marker(self):
        nodes = standouts_end_nodes(roses=1)
        self.assertEqual(states.classify_screen(nodes), states.STANDOUTS)
        self.assertTrue(states.has_standout_end_marker(nodes))

    def test_offscreen_end_text_without_back_to_start_is_not_end_screen(self):
        nodes = [
            node
            for node in standouts_end_nodes(roses=1)
            if node.label != "Back to start"
        ]
        self.assertEqual(states.classify_screen(nodes), states.STANDOUTS)
        self.assertFalse(states.has_standout_end_marker(nodes))

    def test_standout_profile_and_composer_states(self):
        self.assertEqual(
            states.classify_screen(standout_profile_nodes()),
            states.STANDOUT_PROFILE,
        )
        clipped = standout_composer_nodes(include_send=False)
        self.assertEqual(states.classify_screen(clipped), states.STANDOUT_COMPOSER)
        self.assertEqual(
            states.classify_screen(standout_composer_nodes()),
            states.STANDOUT_COMPOSER,
        )
        self.assertEqual(
            states.classify_screen(standout_composer_nodes(with_message=True)),
            states.STANDOUT_COMPOSER,
        )

    def test_standout_profile_extracts_title_name_and_excludes_plain_skip(self):
        profile = states.extract_profile(standout_profile_nodes(name="Ros"))
        self.assertEqual(profile.name, "Ros")
        self.assertNotIn("Skip", profile.visible_text)
        self.assertEqual(len(profile.prompts), 1)
        self.assertEqual(profile.prompts[0].answer, "il signore degli anelli è la migliore trilogia")


if __name__ == "__main__":
    unittest.main()
