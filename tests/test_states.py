from __future__ import annotations

import unittest

from hinge_auto import states
from hinge_auto.ui import Node
from tests.fixtures import (
    composer_nodes,
    discover_nodes,
    limit_nodes,
    scroll_snapshot,
    send_confirmation_nodes,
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

    def test_captured_send_confirmation_sheet_is_recognized(self):
        self.assertEqual(
            states.classify_screen(send_confirmation_nodes()),
            states.SEND_CONFIRMATION,
        )

    def test_send_confirmation_requires_captured_labels(self):
        self.assertEqual(
            states.classify_screen([composer_nodes(send_label="Send Like")[2]]),
            states.UNKNOWN_SCREEN,
        )

    def test_unmatched_composer_like_screen_is_unknown(self):
        nodes = [n for n in composer_nodes() if n.desc != "Edit comment"]
        self.assertEqual(states.classify_screen(nodes), states.UNKNOWN_SCREEN)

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


if __name__ == "__main__":
    unittest.main()
