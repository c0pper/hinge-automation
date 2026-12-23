from __future__ import annotations

import unittest

from hinge_auto import signals, states
from hinge_auto.ui import Node
from tests.fixtures import discover_nodes


class NormalizationAndSignalTests(unittest.TestCase):
    def test_normalize_strips_accents_case_and_extra_whitespace(self):
        self.assertEqual(signals.normalize("  Perché   È  BELLO "), "perche e bello")
        self.assertEqual(signals.normalize("CAFFÈ"), "caffe")

    def test_italian_stopword_matches_as_whole_word(self):
        groups = {"italian_words": ["sono", "cucina"]}
        matches = signals.match_signals("Ciao, sono Marco e amo la cucina.", groups)
        self.assertEqual(matches, ["sono", "cucina"])

    def test_accent_insensitive_signal_matches_accented_text(self):
        groups = {"italian_words": ["perche", "caffe"]}
        self.assertEqual(
            signals.match_signals("PERCHÉ prendiamo un caffè?", groups),
            ["perche", "caffe"],
        )

    def test_italy_reference_and_flag_match(self):
        self.assertEqual(
            signals.match_signals(
                "Living in Italy for work", {"italy_references": ["italy"]}
            ),
            ["italy"],
        )
        self.assertEqual(
            signals.match_signals("Neapolitan roots 🇮🇹", {"flags": ["🇮🇹"]}),
            ["🇮🇹"],
        )

    def test_english_only_profile_does_not_qualify(self):
        groups = {
            "italian_words": ["sono", "ciao", "cucina"],
            "italy_references": ["italy"],
            "flags": ["🇮🇹"],
        }
        self.assertEqual(
            signals.match_signals("I love hiking and coffee on weekends.", groups),
            [],
        )
        self.assertFalse(
            signals.is_qualified("I love hiking and coffee on weekends.", groups)
        )

    def test_signal_inside_longer_word_is_rejected(self):
        groups = {"italian_words": ["per"]}
        self.assertEqual(signals.match_signals("I am super excited", groups), [])
        self.assertEqual(signals.match_signals("per favore", groups), ["per"])


class ProfileExtractionTests(unittest.TestCase):
    def test_synthetic_fixture_extracts_fields_and_excludes_chrome(self):
        profile = states.extract_profile(discover_nodes())

        self.assertEqual(profile.name, "Sofia")
        self.assertEqual(profile.topic, "Il mio posto preferito")
        self.assertEqual(
            profile.detail,
            "Sono una persona curiosa e amo cucinare la domenica sera",
        )
        self.assertEqual(
            profile.visible_text,
            "Sofia\n"
            "Il mio posto preferito\n"
            "Sono una persona curiosa e amo cucinare la domenica sera.",
        )
        for chrome in ("Like photo", "Skip Sofia", "Discover", "Undo last skip", "More"):
            self.assertNotIn(chrome, profile.visible_text)
        self.assertEqual(
            profile.fields(),
            {
                "name": "Sofia",
                "topic": "Il mio posto preferito",
                "detail": "Sono una persona curiosa e amo cucinare la domenica sera",
            },
        )

    def test_captured_shape_dump_extracts_fields_and_excludes_chrome(self):
        topic = "Il mio viaggio preferito"
        answer = "Vorrei visitare l'Italy 🇮🇹 e mangiare pizza ogni domenica."
        nodes = [
            Node(desc="Sofia's photo"),
            Node(desc="Like photo"),
            Node(desc=f"Prompt: {topic} Answer: {answer}"),
            Node(text="Sofia"),
            Node(desc="Undo last skip"),
            Node(desc="More"),
            Node(desc="Save Sofia's profile for later"),
            Node(desc="Skip Sofia"),
            Node(desc="Dating Preferences"),
            Node(desc="Signals filter, Off"),
            Node(desc="Gender filter options"),
            Node(desc="Age filter options"),
            Node(desc="Height filter options"),
            Node(desc="Discover"),
            Node(desc="Standouts"),
            Node(desc="Likes You"),
            Node(desc="Matches"),
            Node(desc="Profile Hub"),
        ]
        self.assertEqual(states.classify_screen(nodes), states.DISCOVER_PROFILE)
        profile = states.extract_profile(nodes)
        self.assertEqual(profile.name, "Sofia")
        self.assertEqual(profile.topic, topic)
        self.assertEqual(
            profile.detail,
            "Vorrei visitare l'Italy 🇮🇹 e mangiare pizza ogni domenica",
        )
        self.assertEqual(
            profile.visible_text,
            "Sofia\n"
            f"{topic}\n"
            "Vorrei visitare l'Italy 🇮🇹 e mangiare pizza ogni domenica.",
        )
        self.assertEqual(
            signals.match_signals(
                profile.visible_text,
                {"italy_references": ["italy"], "flags": ["🇮🇹"]},
            ),
            ["italy", "🇮🇹"],
        )

    def test_combined_prompt_node_is_parsed(self):
        fixture = discover_nodes(
            name="Giulia",
            topic="La mia domenica",
            answer="Mi piace viaggiare. Amo il mare.",
            combined_prompt=True,
        )
        profile = states.extract_profile(fixture)
        self.assertEqual(profile.name, "Giulia")
        self.assertEqual(profile.topic, "La mia domenica")
        self.assertEqual(profile.detail, "Mi piace viaggiare")
        self.assertIn("Mi piace viaggiare.", profile.visible_text)
        self.assertNotIn("Prompt:", profile.visible_text)
        self.assertNotIn("Answer:", profile.visible_text)

    def test_name_from_skip_label_is_included_even_without_name_node(self):
        nodes = [n for n in discover_nodes(name="Lucia") if n.text != "Lucia"]
        profile = states.extract_profile(nodes)
        self.assertEqual(profile.name, "Lucia")
        self.assertTrue(profile.visible_text.startswith("Lucia\n"))

    def test_detail_is_capped_on_word_boundary(self):
        answer = "parola " * 30
        detail = states.shorten_detail(answer, max_len=40)
        self.assertLessEqual(len(detail), 40)
        self.assertFalse(detail.endswith(" "))
        self.assertTrue(answer.startswith(detail))


class FullProfileQualificationTests(unittest.TestCase):
    def test_signals_in_options_vitals_and_photo_titles_qualify(self):
        from tests.fixtures import (
            option_prompt_nodes,
            photo_prompt_nodes,
            scroll_snapshot,
            vitals_nodes,
        )

        nodes = scroll_snapshot(
            [
                *vitals_nodes([("Job", "Ingegnere")], y=600),
                *option_prompt_nodes(
                    "Due verità", ["Ho vissuto a Roma", "Suono il piano"], y=800
                ),
                *photo_prompt_nodes("Cucina della domenica", name="Sofia", y=1100),
                *option_prompt_nodes("Preferenze", ["Pizza"], y=1400),
            ],
            name="Sofia",
        )
        extracted = states.extract_profile(nodes)
        matches = signals.match_signals(
            extracted.visible_text,
            {
                "italian_words": ["cucina"],
                "italian_cities": ["roma"],
                "vitals": ["ingegnere"],
            },
        )
        self.assertEqual(matches, ["cucina", "roma", "ingegnere"])
        for expected in (
            "Ingegnere",
            "Ho vissuto a Roma",
            "Cucina della domenica",
        ):
            self.assertIn(expected, extracted.visible_text)

    def test_video_only_signal_does_not_qualify(self):
        from tests.fixtures import scroll_snapshot, video_card_nodes

        nodes = scroll_snapshot(
            video_card_nodes("Sono un video segreto", name="Sofia", y=800),
            name="Sofia",
            like_labels=("Like video prompt",),
        )
        extracted = states.extract_profile(nodes)
        self.assertEqual(extracted.prompts, ())
        self.assertEqual(
            signals.match_signals(
                extracted.visible_text,
                {"italian_words": ["sono", "segreto"]},
            ),
            [],
        )
        self.assertNotIn("segreto", extracted.visible_text)

    def test_profile_text_excludes_chrome_and_video_but_keeps_options_and_vitals(self):
        from tests.fixtures import (
            option_prompt_nodes,
            scroll_snapshot,
            video_card_nodes,
            vitals_nodes,
        )

        nodes = scroll_snapshot(
            [
                *vitals_nodes([("Age", "28"), ("Job", "Engineer")], y=600),
                *option_prompt_nodes("Weekend", ["Hiking", "Coffee"], y=800),
                *video_card_nodes("Secret clip", name="Sofia", y=1100),
            ],
            name="Sofia",
        )
        extracted = states.extract_profile(nodes)
        self.assertIn("Age", extracted.visible_text)
        self.assertIn("28", extracted.visible_text)
        self.assertIn("Hiking", extracted.visible_text)
        self.assertIn("Coffee", extracted.visible_text)
        self.assertNotIn("Secret clip", extracted.visible_text)
        self.assertNotIn("Like photo", extracted.visible_text)
        self.assertNotIn("Skip Sofia", extracted.visible_text)


if __name__ == "__main__":
    unittest.main()
