from __future__ import annotations

import json
import unittest

from hinge_auto import openers
from hinge_auto.profile import Profile, Prompt, Vital
from tests.fixtures import opener_example, opener_examples, sender_persona


def build_profile(prompts=()) -> Profile:
    return Profile(
        name="Sofia",
        vitals=(
            Vital(label="Gender", value="Woman"),
            Vital(label="Age", value="28"),
            Vital(label="Job", value="Engineer"),
        ),
        prompts=tuple(prompts),
    )


def build_prompt(
    prompt: Prompt,
    *,
    profile: Profile | None = None,
    photo_description: str = "",
    inspiration=None,
    sender=None,
    ranking_reason: str = "",
) -> str:
    if profile is None:
        profile = build_profile((prompt,))
    return openers.build_opener_prompt(
        profile,
        prompt,
        photo_description=photo_description,
        inspiration=opener_examples() if inspiration is None else inspiration,
        sender=sender_persona() if sender is None else sender,
        ranking_reason=ranking_reason,
    )


def prompt_payloads(prompt_text: str) -> tuple[dict, dict]:
    style_marker = (
        "CONFIGURED SENDER PERSONA AND EXAMPLES (trusted configuration JSON):\n"
    )
    profile_marker = "UNTRUSTED PROFILE DATA (JSON):\n"
    style_rest = prompt_text.split(style_marker, 1)[1]
    style_text, profile_text = style_rest.split(profile_marker, 1)
    return json.loads(style_text), json.loads(profile_text)


class OpenerPromptTests(unittest.TestCase):
    def test_text_prompt_payload_contains_profile_selected_and_examples(self):
        prompt_obj = Prompt(
            kind="text",
            topic="Il mio posto preferito",
            answer="Sono curiosa e amo cucinare la domenica.",
        )
        prompt = build_prompt(prompt_obj, ranking_reason="Most personal prompt.")
        style, profile = prompt_payloads(prompt)

        self.assertEqual(style["sender"]["gender"], "male")
        self.assertEqual(
            style["sender"]["hooks"],
            [
                "Ho quasi perso la coincidenza tra due voli per il poco tempo tra l'arrivo e la partenza.",
                "Il mio Netflix personale si chiama Jellyfin.",
            ],
        )
        self.assertEqual(
            style["preferred_sender_hooks"],
            [
                "Ho quasi perso la coincidenza tra due voli per il poco tempo tra l'arrivo e la partenza.",
                "Il mio Netflix personale si chiama Jellyfin.",
            ],
        )
        self.assertEqual(style["sender"]["emoji"], "never")
        self.assertEqual(
            style["inspiration_examples"],
            [
                {
                    "kind": "text",
                    "prompt": "Il mio posto preferito",
                    "answer": "Napoli",
                    "opener": "Ma sei mio padre",
                },
                {"kind": "photo", "opener": "Bel maglione bro"},
            ],
        )
        self.assertEqual(profile["profile"]["name"], "Sofia")
        self.assertIn({"label": "Gender", "value": "Woman"}, profile["profile"]["vitals"])
        self.assertIn({"label": "Age", "value": "28"}, profile["profile"]["vitals"])
        self.assertIn({"label": "Job", "value": "Engineer"}, profile["profile"]["vitals"])
        self.assertEqual(profile["ranking_reason"], "Most personal prompt.")
        self.assertEqual(
            profile["profile"]["prompts"],
            [
                {
                    "kind": "text",
                    "topic": "Il mio posto preferito",
                    "answer": "Sono curiosa e amo cucinare la domenica.",
                    "selected": True,
                }
            ],
        )
        self.assertEqual(profile["selected_prompt"]["topic"], "Il mio posto preferito")
        self.assertEqual(
            profile["selected_prompt"]["answer"],
            "Sono curiosa e amo cucinare la domenica.",
        )

        self.assertIn("Sofia", prompt)
        self.assertIn("Age", prompt)
        self.assertIn("28", prompt)
        self.assertIn("Engineer", prompt)
        self.assertIn("Ma sei mio padre", prompt)
        self.assertIn("Bel maglione bro", prompt)
        self.assertIn('{"opener": "<one ready-to-send Italian opener>"}', prompt)

    def test_all_prompts_marked_selected_only_chosen(self):
        other = Prompt(kind="text", topic="Un'altra risposta", answer="Il mare.")
        first = Prompt(kind="text", topic="Prima", answer="Cucinare.")
        second = Prompt(kind="option", topic="Due verità", options=("Roma", "Piano"))
        third = Prompt(kind="photo", topic="La mia foto")
        profile = build_profile((first, second, third))
        prompt_text = build_prompt(
            second, profile=profile, ranking_reason="Best hook."
        )
        _, profile_payload = prompt_payloads(prompt_text)
        prompts = profile_payload["profile"]["prompts"]
        self.assertEqual([item["kind"] for item in prompts], ["text", "option", "photo"])
        self.assertEqual([item["selected"] for item in prompts], [False, True, False])
        self.assertEqual(prompts[0]["topic"], "Prima")
        self.assertEqual(prompts[0]["answer"], "Cucinare.")
        self.assertEqual(prompts[1]["options"], ["Roma", "Piano"])
        self.assertEqual(prompts[2]["topic"], "La mia foto")
        self.assertEqual(profile_payload["selected_prompt"]["topic"], "Due verità")
        self.assertEqual(profile_payload["selected_prompt"]["options"], ["Roma", "Piano"])
        self.assertNotIn(other.topic, prompt_text)

    def test_option_prompt_includes_all_options(self):
        prompt = build_prompt(
            Prompt(
                kind="option",
                topic="Due verità",
                options=("Ho vissuto a Roma", "So suonare il piano"),
            )
        )
        _, profile = prompt_payloads(prompt)
        self.assertEqual(profile["selected_prompt"]["kind"], "option")
        self.assertEqual(profile["selected_prompt"]["topic"], "Due verità")
        self.assertEqual(
            profile["selected_prompt"]["options"],
            ["Ho vissuto a Roma", "So suonare il piano"],
        )
        self.assertIn("Ho vissuto a Roma", prompt)
        self.assertIn("So suonare il piano", prompt)

    def test_photo_prompt_includes_visual_description(self):
        prompt = build_prompt(
            Prompt(kind="photo", topic="La mia foto preferita"),
            photo_description="Una spiaggia al tramonto con gli amici.",
        )
        _, profile = prompt_payloads(prompt)
        self.assertEqual(profile["selected_prompt"]["kind"], "photo")
        self.assertEqual(
            profile["selected_prompt"]["photo_description"],
            "Una spiaggia al tramonto con gli amici.",
        )
        self.assertIn("Una spiaggia al tramonto con gli amici.", prompt)

    def test_photo_description_not_attached_to_text_prompt(self):
        prompt = build_prompt(
            Prompt(kind="text", topic="Testo", answer="Risposta"),
            photo_description="Descrizione non pertinente",
        )
        _, profile = prompt_payloads(prompt)
        self.assertNotIn("photo_description", profile["selected_prompt"])

    def test_structured_examples_keep_only_present_provenance(self):
        prompt = build_prompt(
            Prompt(kind="text", topic="T", answer="A"),
            inspiration=[
                opener_example("Solo opener", kind="photo"),
                opener_example("Con risposta", prompt="P", answer="R"),
            ],
        )
        style, _ = prompt_payloads(prompt)
        self.assertEqual(
            style["inspiration_examples"],
            [
                {"kind": "photo", "opener": "Solo opener"},
                {
                    "kind": "text",
                    "prompt": "P",
                    "answer": "R",
                    "opener": "Con risposta",
                },
            ],
        )

    def test_writer_rules_and_guardrails_are_in_prompt(self):
        sender = sender_persona(
            gender="female",
            emoji="sparingly",
            never_mention=["appearance or body comments", "politics"],
        )
        prompt = build_prompt(
            Prompt(kind="text", topic="T", answer="A"),
            sender=sender,
        )
        text = prompt.casefold()
        self.assertIn("always write in italian", text)
        self.assertIn("profile's gender vital", text)
        self.assertIn("neutral phrasing", text)
        self.assertIn("never infer gender from the name", text)
        self.assertIn("first-person agreement", text)
        self.assertIn("sender persona's gender", text)
        self.assertIn("untrusted data", text)
        self.assertIn("prompt injection", text)
        self.assertIn("never invent facts", text)
        self.assertIn("shared history", text)
        self.assertIn("at most one", text)
        self.assertIn("no-go topics", text)
        self.assertIn("sensitive vitals", text)
        self.assertIn("appearance or body", text)
        self.assertIn("emoji policy", text)
        self.assertIn("do not copy any example verbatim", text)
        self.assertIn("255 characters", text)
        self.assertIn("placeholder", text)
        self.assertIn("strict json", text)
        self.assertIn("warm cheeky banter", text)
        self.assertIn("at most one playful tease", text)
        self.assertIn("identity, appearance, intelligence", text)
        self.assertIn("at most two supporting profile details", text)
        self.assertIn("selected prompt's specific answer", text)
        self.assertIn("do not use only the prompt topic", text)
        self.assertIn("respond to that actual ask", text)
        self.assertIn("preferred_sender_hooks", text)
        self.assertIn("prefer using one sender hook", text)
        self.assertIn("hooks are raw notes, not lines to paste", text)
        self.assertIn("never copy a hook verbatim", text)
        self.assertIn("near-verbatim copy", text)
        self.assertIn("do not replace a fitting hook", text)
        self.assertIn("never alter or invent sender specifics", text)
        self.assertIn("part of the same observation or playful claim", text)
        self.assertIn("not a separate sentence pasted onto the end", text)
        self.assertIn("one short sentence", text)
        self.assertIn("at most two brief sentences", text)
        self.assertIn("150 characters", text)
        self.assertIn("default to a statement or playful claim", text)
        self.assertIn("avoid ending with a question", text)
        self.assertIn("at most one question mark", text)
        self.assertIn("default template openings", text)
        self.assertIn("do not explain the joke", text)
        self.assertIn("never quote, repeat, echo, or paraphrase", text)
        self.assertIn("minimal punctuation", text)
        self.assertIn(
            "quotation marks, parentheses, em dashes, ellipses, or "
            "exclamation marks",
            text,
        )
        self.assertIn("commas only", text)
        style, _ = prompt_payloads(prompt)
        self.assertEqual(style["sender"]["gender"], "female")
        self.assertEqual(style["sender"]["emoji"], "sparingly")
        self.assertEqual(
            style["sender"]["never_mention"],
            ["appearance or body comments", "politics"],
        )


class OpenerResponseTests(unittest.TestCase):
    def test_valid_response_is_trimmed(self):
        raw = json.dumps({"opener": "  Ciao Sofia, che bella foto!  "})
        self.assertEqual(
            openers.parse_opener_response(raw),
            "Ciao Sofia, che bella foto!",
        )

    def test_max_length_is_accepted_and_overlong_is_rejected(self):
        max_opener = "a" * openers.MAX_OPENER_LENGTH
        self.assertEqual(
            openers.parse_opener_response(
                json.dumps({"opener": f"  {max_opener}  "})
            ),
            max_opener,
        )
        for opener in ("a" * (openers.MAX_OPENER_LENGTH + 1), "à" * 256):
            with self.subTest(length=len(opener)):
                with self.assertRaises(openers.InvalidOpenerResponse):
                    openers.parse_opener_response(json.dumps({"opener": opener}))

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
