from __future__ import annotations

import unittest

from hinge_auto import location
from hinge_auto import profile as profile_mod
from hinge_auto.ui import Node
from tests.fixtures import (
    option_prompt_nodes,
    photo_prompt_nodes,
    pos_node,
    scroll_snapshot,
    text_prompt_nodes,
    video_card_nodes,
    vitals_nodes,
    vitals_strip_page,
)


class StableLabelExtractionTests(unittest.TestCase):
    def test_orders_content_and_filters_chrome_and_volatile_media(self):
        content = [
            *text_prompt_nodes("La mia domenica", "Sono felice.", y=800),
            pos_node(desc="Unmute video", y=1000),
            pos_node(desc="Elapsed time: 2 seconds", y=1040),
        ]
        nodes = scroll_snapshot(content)
        # Pass nodes in deliberately shuffled order: ordering is by position.
        shuffled = list(reversed(nodes))
        stable = profile_mod.extract_stable_tokens(shuffled)
        labels = [token.label for token in stable]

        self.assertEqual(
            labels,
            ["Sofia", "Prompt: La mia domenica", "Answer: Sono felice."],
        )
        for excluded in (
            "Discover",
            "Standouts",
            "Signals filter, Off",
            "More",
            "Undo last skip",
            "Like photo",
            "Skip Sofia",
            "Save Sofia's profile for later",
            "Unmute video",
            "Elapsed time: 2 seconds",
        ):
            self.assertNotIn(excluded, labels)
        self.assertTrue(profile_mod.is_chrome_label("Like photo prompt"))
        self.assertTrue(profile_mod.is_chrome_label("Matches, 1 new message"))
        self.assertTrue(
            profile_mod.is_chrome_label("Dating intentions filter options")
        )
        self.assertTrue(profile_mod.is_volatile_label("Elapsed time: 9 seconds"))
        self.assertFalse(profile_mod.is_volatile_label("Prompt: La mia domenica"))

    def test_all_three_node_label_sources_are_emitted_in_position_order(self):
        nodes = [
            pos_node(desc="Second", y=200),
            pos_node(text="First", y=100),
            Node(text="Third", desc="ThirdDesc", bounds=(400, 300, 500, 320)),
        ]
        labels = [token.label for token in profile_mod.ordered_tokens(nodes)]
        self.assertEqual(labels, ["First", "Second", "Third", "ThirdDesc"])


class StitchingTests(unittest.TestCase):
    def test_overlapping_snapshots_stitch_without_duplicates(self):
        first = profile_mod.tokens_from_labels(
            ["Prompt: A", "Answer: one", "Prompt: B"]
        )
        second = profile_mod.tokens_from_labels(
            ["Prompt: B", "Answer: two", "Prompt: C"]
        )
        stitched = profile_mod.stitch_snapshots([first, second])
        self.assertEqual(
            [token.label for token in stitched],
            [
                "Prompt: A",
                "Answer: one",
                "Prompt: B",
                "Answer: two",
                "Prompt: C",
            ],
        )

    def test_split_card_stitches_across_snapshots(self):
        first = profile_mod.tokens_from_labels(["Prompt: A"])
        second = profile_mod.tokens_from_labels(
            ["Prompt: A", "Answer: split answer"]
        )
        stitched = profile_mod.stitch_snapshots([first, second])
        self.assertEqual(
            [token.label for token in stitched],
            ["Prompt: A", "Answer: split answer"],
        )

    def test_repeated_labels_keep_distinct_occurrence_indexes(self):
        first = profile_mod.tokens_from_labels(
            ["Prompt: Same", "Answer: same", "Prompt: Same"]
        )
        second = profile_mod.tokens_from_labels(
            ["Prompt: Same", "Answer: same"]
        )
        stitched = profile_mod.stitch_snapshots([first, second])
        self.assertEqual(
            [token.label for token in stitched],
            ["Prompt: Same", "Answer: same", "Prompt: Same", "Answer: same"],
        )
        self.assertEqual(
            [token.occurrence for token in stitched if token.label == "Prompt: Same"],
            [0, 1],
        )
        self.assertEqual(
            [token.occurrence for token in stitched if token.label == "Answer: same"],
            [0, 1],
        )

    def test_persistent_badged_nav_and_filter_chips_do_not_duplicate_prompts(self):
        first = scroll_snapshot(
            [
                pos_node(desc="Dating intentions filter options", y=149),
                pos_node(desc="Prompt: A life goal of mine.", y=700),
                pos_node(desc="Answer: Conhecer o mundo", y=760),
                pos_node(desc="Matches, 1 new message", y=1121, x=324),
            ],
            name="Lara",
            include_name=False,
        )
        second = scroll_snapshot(
            [
                pos_node(desc="Prompt: A life goal of mine.", y=428),
                pos_node(desc="Answer: Conhecer o mundo", y=488),
                pos_node(desc="Prompt: I hype myself up by.", y=828),
                pos_node(desc="Answer: Boa comida", y=888),
                pos_node(desc="Matches, 1 new message", y=1121, x=324),
            ],
            name="Lara",
            include_name=False,
        )
        profile = profile_mod.extract_profile_from_snapshots([first, second])
        self.assertEqual(
            [prompt.topic for prompt in profile.prompts],
            ["A life goal of mine.", "I hype myself up by."],
        )

    def test_row_jitter_between_snapshots_does_not_duplicate_prompts(self):
        first = scroll_snapshot(
            [
                *text_prompt_nodes("A life goal of mine.", "Un mondo", y=700),
                pos_node(desc="School", y=1000, x=100),
                pos_node(text="Uninassau", y=994, x=300),
            ],
            name="Lara",
            include_name=False,
        )
        second = scroll_snapshot(
            [
                *text_prompt_nodes("A life goal of mine.", "Un mondo", y=428),
                pos_node(desc="School", y=742, x=100),
                pos_node(text="Uninassau", y=748, x=300),
            ],
            name="Lara",
            include_name=False,
        )
        profile = profile_mod.extract_profile_from_snapshots([first, second])
        self.assertEqual(
            [prompt.topic for prompt in profile.prompts],
            ["A life goal of mine."],
        )

    def test_video_gap_between_snapshots_stitches_both_cards(self):
        first = profile_mod.tokens_from_labels(
            [
                "Prompt: A",
                "Answer: one",
                "Video prompt: Clip",
                "Elapsed time: 2 seconds",
            ]
        )
        second = profile_mod.tokens_from_labels(
            ["Prompt: B", "Answer: two"]
        )
        stitched = profile_mod.stitch_snapshots([first, second])
        labels = [token.label for token in stitched]
        self.assertIn("Prompt: A", labels)
        self.assertIn("Answer: one", labels)
        self.assertIn("Prompt: B", labels)
        self.assertIn("Answer: two", labels)
        self.assertNotIn("Elapsed time: 2 seconds", labels)


class CardParsingTests(unittest.TestCase):
    def full_snapshot(self):
        content = [
            *vitals_nodes([("Age", "28"), ("Job", "Engineer")], y=600),
            *text_prompt_nodes(
                "Il mio posto preferito",
                "Sono curiosa e amo cucinare.",
                y=800,
            ),
            *option_prompt_nodes(
                "Due verità e una bugia",
                ["Ho vissuto a Roma", "So suonare il piano", "Amo il caffè"],
                y=1000,
            ),
            *photo_prompt_nodes("La mia foto preferita", name="Sofia", y=1300),
            *video_card_nodes("Un breve video", name="Sofia", y=1500),
        ]
        return scroll_snapshot(content, name="Sofia")

    def test_classifies_text_option_photo_and_vitals_in_order(self):
        parsed = profile_mod.extract_profile_from_snapshots([self.full_snapshot()])

        self.assertEqual(parsed.name, "Sofia")
        self.assertEqual(
            [prompt.kind for prompt in parsed.prompts],
            ["text", "option", "photo"],
        )
        text_prompt, option_prompt, photo_prompt = parsed.prompts
        self.assertEqual(text_prompt.topic, "Il mio posto preferito")
        self.assertEqual(text_prompt.answer, "Sono curiosa e amo cucinare.")
        self.assertEqual(option_prompt.topic, "Due verità e una bugia")
        self.assertEqual(
            option_prompt.options,
            ("Ho vissuto a Roma", "So suonare il piano", "Amo il caffè"),
        )
        self.assertEqual(photo_prompt.topic, "La mia foto preferita")
        self.assertEqual(photo_prompt.photo_index, 0)
        self.assertEqual(parsed.photo_card_count, 1)
        self.assertEqual(
            [(vital.label, vital.value) for vital in parsed.vitals],
            [("Age", "28"), ("Job", "Engineer")],
        )
        self.assertEqual(parsed.prompts[0].anchor, "Prompt: Il mio posto preferito")
        self.assertEqual(
            photo_prompt.anchor, "Photo prompt: La mia foto preferita"
        )

    def test_video_cards_and_video_answers_are_excluded(self):
        content = [
            *video_card_nodes("Clip segreto", name="Sofia", y=700),
            *text_prompt_nodes("Prompt vero", "Risposta vera", y=1100),
            *video_card_nodes("Altro video", name="Sofia", y=1400),
        ]
        parsed = profile_mod.extract_profile_from_snapshots(
            [scroll_snapshot(content, name="Sofia")]
        )
        self.assertEqual([p.topic for p in parsed.prompts], ["Prompt vero"])
        self.assertNotIn("Clip segreto", parsed.visible_text)
        self.assertNotIn("Altro video", parsed.visible_text)
        self.assertGreaterEqual(parsed.video_cards_excluded, 2)

    def test_split_vitals_with_separate_label_and_value(self):
        content = [
            *vitals_nodes(
                [("Age", "31"), ("Religion", "Catholic")],
                y=700,
                combined=False,
            ),
            *text_prompt_nodes("Weekend", "Caffè e mare", y=1000),
        ]
        parsed = profile_mod.extract_profile_from_snapshots(
            [scroll_snapshot(content, name="Sofia")]
        )
        self.assertEqual(
            [(vital.label, vital.value) for vital in parsed.vitals],
            [("Age", "31"), ("Religion", "Catholic")],
        )

        self.assertIn("Caffè e mare", parsed.visible_text)

    def test_multicolumn_vital_grid_pairs_each_label_with_its_own_value(self):
        content = [
            pos_node(desc="Age", y=1721, x=132),
            pos_node(desc="Gender", y=1721, x=391),
            pos_node(desc="Sexuality", y=1721, x=758),
            pos_node(text="28", y=1728, x=231),
            pos_node(text="Woman", y=1728, x=544),
            pos_node(text="Straight", y=1728, x=917),
            pos_node(text="Documentarista", y=1919, x=378),
            pos_node(desc="Job", y=1948, x=132),
            pos_node(text="Accademia delle Belle Arti di Napoli", y=2074, x=582),
            pos_node(desc="School", y=2098, x=132),
        ]
        parsed = profile_mod.extract_profile_from_snapshots(
            [scroll_snapshot(content, name="Dalila")]
        )
        self.assertEqual(
            [(vital.label, vital.value) for vital in parsed.vitals],
            [
                ("Age", "28"),
                ("Gender", "Woman"),
                ("Sexuality", "Straight"),
                ("Job", "Documentarista"),
                ("School", "Accademia delle Belle Arti di Napoli"),
            ],
        )

    def test_horizontal_vitals_strip_pages_add_hidden_vitals(self):
        visible = vitals_strip_page(
            [("Age", "28"), ("Gender", "Woman"), ("Sexuality", "Straight")]
        )
        hidden_pages = [
            vitals_strip_page(
                [("Height", "170 cm"), ("Location", "Napoli"), ("Pets", "Dog, Cat")]
            ),
            vitals_strip_page(
                [
                    ("Zodiac Sign", "Virgo"),
                    ("Drinking", "Yes"),
                    ("Smoking", "Sometimes"),
                ]
            ),
            vitals_strip_page([("Marijuana", "Sometimes")]),
        ]
        content = [
            *visible,
            *vitals_nodes([("Job", "Documentarista")], y=1800, combined=False),
        ]
        parsed = profile_mod.extract_profile_from_snapshots(
            [scroll_snapshot(content, name="Dalila")],
            vitals_snapshots=hidden_pages,
        )
        self.assertEqual(
            [(vital.label, vital.value) for vital in parsed.vitals],
            [
                ("Age", "28"),
                ("Gender", "Woman"),
                ("Sexuality", "Straight"),
                ("Job", "Documentarista"),
                ("Height", "170 cm"),
                ("Location", "Napoli"),
                ("Pets", "Dog, Cat"),
                ("Zodiac Sign", "Virgo"),
                ("Drinking", "Yes"),
                ("Smoking", "Sometimes"),
                ("Marijuana", "Sometimes"),
            ],
        )
        for expected in ("Location", "Napoli", "Marijuana", "Zodiac Sign"):
            self.assertIn(expected, parsed.visible_text)

    def test_finds_horizontal_vitals_container_only_when_scrollable(self):
        strip = vitals_strip_page([("Age", "28"), ("Gender", "Woman")])
        container = profile_mod.find_horizontal_vitals_container(strip)
        self.assertIsNotNone(container)
        self.assertEqual(container.bounds, (60, 1464, 1020, 1692))
        self.assertTrue(container.scrollable)
        not_scrollable = [
            Node(
                text=node.text,
                desc=node.desc,
                center=node.center,
                bounds=node.bounds,
                scrollable=False,
            )
            for node in strip
        ]
        self.assertIsNone(
            profile_mod.find_horizontal_vitals_container(not_scrollable)
        )
        blocker = Node(
            desc="Save Dalila 's profile for later",
            center=(132, 1590),
            bounds=(60, 1500, 204, 1680),
            clickable=True,
        )
        self.assertIsNone(
            profile_mod.find_horizontal_vitals_container([*strip, blocker])
        )
        corner = Node(
            desc="More",
            center=(990, 1456),
            bounds=(918, 1400, 1062, 1462),
            clickable=True,
        )
        self.assertIsNotNone(
            profile_mod.find_horizontal_vitals_container([*strip, corner])
        )

    def test_lives_in_vital_extracts_and_qualifies_deterministically(self):
        content = [
            *vitals_nodes([("Lives in", "Somma Vesuviana")], y=700),
            *text_prompt_nodes("Weekend", "I love hiking.", y=1000),
        ]
        parsed = profile_mod.extract_profile_from_snapshots(
            [scroll_snapshot(content, name="Sofia")]
        )
        self.assertIn(
            ("Lives in", "Somma Vesuviana"),
            [(vital.label, vital.value) for vital in parsed.vitals],
        )
        result = location.ProfileQualifier(None).qualify(parsed)
        self.assertTrue(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.verdict, "in_campania")

    def test_incomplete_flag_is_reported(self):
        parsed = profile_mod.extract_profile_from_snapshots(
            [self.full_snapshot()], incomplete=True
        )
        self.assertTrue(parsed.incomplete)


if __name__ == "__main__":
    unittest.main()
