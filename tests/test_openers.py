from __future__ import annotations

import json
import unittest

from hinge_auto import openers
from hinge_auto.profile import Profile, Prompt, Vital


def build_prompt(prompt: Prompt, *, photo_description: str = "") -> str:
    profile = Profile(
        name="Sofia",
        vitals=(Vital(label="Age", value="28"), Vital(label="Job", value="Engineer")),
    )
    return openers.build_opener_prompt(
        profile,
        prompt,
        photo_description=photo_description,
        inspiration=["Ma sei mio padre", "Bel maglione bro"],
    )


class OpenerPromptTests(unittest.TestCase):
    def test_text_prompt_prompt_contains_profile_prompt_and_inspiration(self):
        prompt = build_prompt(
            Prompt(
                kind="text",
                topic="Il mio posto preferito",
                answer="Sono curiosa e amo cucinare la domenica.",
            )
        )
        self.assertIn("Sofia", prompt)
        self.assertIn("Age", prompt)
        self.assertIn("28", prompt)
        self.assertIn("Engineer", prompt)
        self.assertIn("text", prompt)
        self.assertIn("Il mio posto preferito", prompt)
        self.assertIn("Sono curiosa e amo cucinare la domenica.", prompt)
        self.assertIn("Ma sei mio padre", prompt)
        self.assertIn("Bel maglione bro", prompt)
        self.assertIn('{"opener": "<one ready-to-send Italian opener>"}', prompt)
        self.assertIn("strict JSON", prompt)
        self.assertIn("Italian", prompt)
        self.assertIn("do not copy", prompt)
        self.assertIn("placeholder", prompt)

    def test_option_prompt_includes_all_options(self):
        prompt = build_prompt(
            Prompt(
                kind="option",
                topic="Due verità",
                options=("Ho vissuto a Roma", "So suonare il piano"),
            )
        )
        self.assertIn("option", prompt)
        self.assertIn("Due verità", prompt)
        self.assertIn("Ho vissuto a Roma", prompt)
        self.assertIn("So suonare il piano", prompt)

    def test_photo_prompt_includes_visual_description(self):
        prompt = build_prompt(
            Prompt(kind="photo", topic="La mia foto preferita"),
            photo_description="Una spiaggia al tramonto con gli amici.",
        )
        self.assertIn("photo", prompt)
        self.assertIn("La mia foto preferita", prompt)
        self.assertIn("Una spiaggia al tramonto con gli amici.", prompt)


class OpenerResponseTests(unittest.TestCase):
    def test_valid_response_is_trimmed(self):
        raw = json.dumps({"opener": "  Ciao Sofia, che bella foto!  "})
        self.assertEqual(
            openers.parse_opener_response(raw),
            "Ciao Sofia, che bella foto!",
        )

    def test_malformed_or_invalid_shapes_are_rejected(self):
        bad_responses = [
            "",
            "   ",
            "not json",
            "{",
            "[]",
            json.dumps({}),
            json.dumps({"opener": ""}),
            json.dumps({"opener": "   "}),
            json.dumps({"opener": None}),
            json.dumps({"opener": 12}),
            json.dumps({"opener": "Ciao", "extra": "field"}),
            '```json\n{"opener": "Ciao"}\n```',
        ]
        for raw in bad_responses:
            with self.subTest(raw=raw):
                with self.assertRaises(openers.InvalidOpenerResponse):
                    openers.parse_opener_response(raw)

    def test_placeholder_syntax_is_rejected(self):
        for opener in (
            "Ciao {name}, che bel profilo!",
            "Guarda {detail}",
            "A {topic} piace questo",
            "{}",
        ):
            with self.subTest(opener=opener):
                raw = json.dumps({"opener": opener})
                with self.assertRaises(openers.InvalidOpenerResponse):
                    openers.parse_opener_response(raw)


if __name__ == "__main__":
    unittest.main()
