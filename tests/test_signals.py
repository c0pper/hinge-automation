from __future__ import annotations

import unittest

from hinge_auto import location, states
from hinge_auto.ui import Node
from tests.fixtures import (
    FakeQualificationClient,
    discover_nodes,
    option_prompt_nodes,
    photo_prompt_nodes,
    scroll_snapshot,
    video_card_nodes,
    vitals_nodes,
)


def qualify(profile):
    return location.ProfileQualifier(None).qualify(profile)


class LocationGateOnExtractedProfileTests(unittest.TestCase):
    def test_italian_language_italy_and_flag_do_not_qualify(self):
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
        result = qualify(extracted)
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.verdict, "not_campania")

    def test_captured_shape_dump_italian_references_do_not_qualify(self):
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
        result = qualify(profile)
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.cues, ())

    def test_campania_vital_in_extracted_profile_qualifies_deterministically(self):
        nodes = scroll_snapshot(
            [
                *vitals_nodes([("Lives in", "Pollena Trocchia")], y=600),
                *option_prompt_nodes(
                    "Due verità", ["I love hiking", "Coffee"], y=800
                ),
                *photo_prompt_nodes("Weekend", name="Sofia", y=1100),
            ],
            name="Sofia",
        )
        extracted = states.extract_profile(nodes)
        result = qualify(extracted)
        self.assertTrue(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.verdict, "in_campania")
        self.assertIn("Lives in: Pollena Trocchia", result.evidence)

    def test_video_only_campania_cue_does_not_qualify(self):
        nodes = scroll_snapshot(
            video_card_nodes("I live in Napoli", name="Sofia", y=800),
            name="Sofia",
            like_labels=("Like video prompt",),
        )
        extracted = states.extract_profile(nodes)
        self.assertEqual(extracted.prompts, ())
        self.assertNotIn("napoli", extracted.visible_text.casefold())
        result = qualify(extracted)
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertEqual(result.cues, ())

    def test_extracted_tie_only_cues_skip_without_model(self):
        nodes = scroll_snapshot(
            [
                *vitals_nodes([("Hometown", "Napoli")], y=600),
                *option_prompt_nodes(
                    "Guilty pleasure",
                    ["SSC Napoli fan", "I would love to visit Vomero"],
                    y=800,
                ),
            ],
            name="Sofia",
        )
        extracted = states.extract_profile(nodes)
        result = qualify(extracted)
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "deterministic")
        self.assertTrue(result.cues)
        self.assertTrue(
            all(cue.category == "tie_only" for cue in result.cues),
            result.cues,
        )

    def test_extracted_institution_cue_uses_model_adjudication(self):
        nodes = scroll_snapshot(
            [
                *vitals_nodes([("Job", "Engineer at Federico II")], y=600),
                *option_prompt_nodes("Weekend", ["Hiking", "Coffee"], y=800),
            ],
            name="Sofia",
        )
        extracted = states.extract_profile(nodes)
        client = FakeQualificationClient(
            FakeQualificationClient.verdict(
                "not_campania",
                evidence=("Works remotely at Federico II",),
                reason="No current Campania residence evidence.",
            )
        )
        result = location.ProfileQualifier(client).qualify(extracted)
        self.assertFalse(result.qualified)
        self.assertEqual(result.source, "model")
        self.assertEqual(result.verdict, "not_campania")
        self.assertEqual(len(client.calls), 1)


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

    def test_profile_text_excludes_chrome_and_video_but_keeps_options_and_vitals(self):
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
