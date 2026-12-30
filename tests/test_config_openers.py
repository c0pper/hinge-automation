from __future__ import annotations

import copy
import json
import unittest
from datetime import date
from pathlib import Path

from hinge_auto import runner


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.json"
README_PATH = Path(__file__).resolve().parents[1] / "README.md"

VALID_EXAMPLE = {
    "kind": "text",
    "prompt": "Il mio posto preferito",
    "answer": "Napoli",
    "opener": "Ma sei mio padre",
}


def sample_sender(**overrides):
    sender = {
        "gender": "female",
        "age": 29,
        "city_or_neighbourhood": "Vomero",
        "languages": ["Italiano", "English"],
        "job_or_study": "Architect",
        "looking_for": "A relationship",
        "interests": ["Cooking", "Hiking"],
        "bio": "Curious and direct.",
        "hooks": ["So suonare il pianoforte.", "Ho vissuto a Roma."],
        "tone": ["Playful", "Direct"],
        "emoji": "never",
        "use_my_details": "Only when genuinely connected.",
        "never_mention": ["politics"],
    }
    sender.update(overrides)
    return sender


def configured_openers() -> list[dict]:
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return data["openers"]


def curated_readme_examples() -> list[dict]:
    readme = README_PATH.read_text(encoding="utf-8")
    section = readme.split("### Proven opener sample")[1].split(
        "### Prompt ranking"
    )[0]
    examples: list[dict] = []
    for line in section.splitlines():
        if (
            not line.startswith("|")
            or line.startswith("| ---")
            or line.startswith("| #")
        ):
            continue
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        if len(parts) != 5:
            continue
        _, _, prompt, answer, opener = parts
        if prompt == "(photo like)":
            examples.append({"kind": "photo", "opener": opener})
            continue
        entry: dict = {"kind": "text", "prompt": prompt}
        if answer and answer != "—":
            entry["answer"] = answer
        entry["opener"] = opener
        examples.append(entry)
    return examples


def base_config(openers=None, sender=None):
    data = {
        "qualification": {
            "model": "opencode-go/deepseek-v4.1-flash",
            "timeout_sec": 20.0,
        },
        "compatibility": {
            "model": "opencode-go/deepseek-v4.1-flash",
            "timeout_sec": 20.0,
            "soft": ["Genuine connection"],
        },
        "openers": [copy.deepcopy(VALID_EXAMPLE)] if openers is None else openers,
        "sender": sample_sender() if sender is None else sender,
        "max_likes": 1,
    }
    return data


class ConfigDndTests(unittest.TestCase):
    def test_enable_dnd_defaults_true_and_parses_booleans(self):
        data = base_config()
        self.assertTrue(runner.config_from_dict(data).enable_dnd)
        data["enable_dnd"] = False
        self.assertFalse(runner.config_from_dict(data).enable_dnd)
        data["enable_dnd"] = True
        self.assertTrue(runner.config_from_dict(data).enable_dnd)

    def test_enable_dnd_rejects_non_booleans(self):
        for bad in (None, 0, 1, "true", "", [], {}):
            with self.subTest(bad=bad):
                data = base_config()
                data["enable_dnd"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_shipped_config_enables_dnd(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIs(data["enable_dnd"], True)
        self.assertTrue(runner.config_from_dict(data).enable_dnd)


class ConfigStandoutRoseTests(unittest.TestCase):
    def test_prioritize_standout_rose_defaults_false_and_parses_booleans(self):
        data = base_config()
        self.assertFalse(runner.config_from_dict(data).prioritize_standout_rose)
        data["prioritize_standout_rose"] = True
        self.assertTrue(runner.config_from_dict(data).prioritize_standout_rose)
        data["prioritize_standout_rose"] = False
        self.assertFalse(runner.config_from_dict(data).prioritize_standout_rose)

    def test_prioritize_standout_rose_rejects_non_booleans(self):
        for bad in (None, 0, 1, "true", "", [], {}):
            with self.subTest(bad=bad):
                data = base_config()
                data["prioritize_standout_rose"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_shipped_config_prioritizes_standout_rose(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIs(data["prioritize_standout_rose"], True)
        self.assertTrue(
            runner.config_from_dict(data).prioritize_standout_rose
        )

    def test_max_standout_profiles_defaults_to_four_and_validates(self):
        data = base_config()
        self.assertEqual(runner.config_from_dict(data).max_standout_profiles, 4)
        data["max_standout_profiles"] = 0
        self.assertEqual(runner.config_from_dict(data).max_standout_profiles, 0)
        data["max_standout_profiles"] = 6
        self.assertEqual(runner.config_from_dict(data).max_standout_profiles, 6)
        for bad in (-1, 1.5, "4", True, []):
            with self.subTest(bad=bad):
                invalid = base_config()
                invalid["max_standout_profiles"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(invalid)
        shipped = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(shipped["max_standout_profiles"], 4)

    def test_standout_timeout_default_and_validation(self):
        data = base_config()
        self.assertEqual(runner.config_from_dict(data).standout_timeout_sec, 180.0)
        data["standout_timeout_sec"] = 240
        self.assertEqual(runner.config_from_dict(data).standout_timeout_sec, 240.0)
        for bad in (0, -1, "180", True, None):
            with self.subTest(bad=bad):
                invalid = base_config()
                invalid["standout_timeout_sec"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(invalid)
        shipped = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(shipped["standout_timeout_sec"], 180.0)


class ConfigMaxLikesTests(unittest.TestCase):
    def test_missing_or_null_max_likes_means_unlimited(self):
        data = base_config()
        data.pop("max_likes")
        self.assertIsNone(runner.config_from_dict(data).max_likes)
        data["max_likes"] = None
        self.assertIsNone(runner.config_from_dict(data).max_likes)

    def test_max_likes_accepts_non_negative_integer(self):
        data = base_config()
        for value in (0, 1, 8):
            with self.subTest(value=value):
                data["max_likes"] = value
                self.assertEqual(
                    runner.config_from_dict(data).max_likes, value
                )

    def test_invalid_max_likes_rejected(self):
        for bad in (-1, 1.5, "3", True, []):
            with self.subTest(bad=bad):
                data = base_config()
                data["max_likes"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_shipped_config_has_no_default_like_cap(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIsNone(data.get("max_likes"))
        self.assertIsNone(runner.config_from_dict(data).max_likes)


class ConfigOpenerTests(unittest.TestCase):
    def test_configured_openers_match_curated_readme_provenance(self):
        examples = configured_openers()
        self.assertIsInstance(examples, list)
        self.assertEqual(len(examples), 13)
        self.assertEqual(examples, curated_readme_examples())
        for example in examples:
            self.assertIn(example["kind"], {"text", "photo"})
            opener = example["opener"]
            self.assertIsInstance(opener, str)
            self.assertTrue(opener.strip())
            self.assertIn(opener, README_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("{", opener)
            self.assertNotIn("captured text truncated", opener)
            self.assertLessEqual(len(opener), 255)
            if example["kind"] == "text":
                self.assertTrue(example["prompt"].strip())
            else:
                self.assertEqual(set(example), {"kind", "opener"})
        joined = " ".join(example["opener"] for example in examples)
        self.assertNotIn("Hello?à", joined)
        self.assertNotIn("Dove hai incontrato i BTS", joined)
        self.assertNotIn("Teresa, per favore", joined)
        self.assertNotIn("Riconosco una JoJo pose", joined)
        self.assertNotIn("Approvo pienamente", joined)

    def test_readme_opener_json_block_matches_config(self):
        readme = README_PATH.read_text(encoding="utf-8")
        marker = "Current `config.json` opener inspiration examples:\n\n```json\n"
        start = readme.index(marker) + len(marker)
        end = readme.index("\n```", start)
        self.assertEqual(
            json.loads(readme[start:end]), configured_openers()
        )

    def test_readme_documents_structured_example_and_sender_keys(self):
        readme = README_PATH.read_text(encoding="utf-8")
        for key in ("kind", "prompt", "answer", "opener", "sender"):
            self.assertIn(f"`{key}`", readme)
        for key in (
            "gender",
            "age",
            "city_or_neighbourhood",
            "languages",
            "job_or_study",
            "looking_for",
            "interests",
            "bio",
            "hooks",
            "tone",
            "emoji",
            "use_my_details",
            "never_mention",
        ):
            self.assertIn(f"`{key}`", readme)

    def test_structured_examples_are_loaded_without_template_validation(self):
        # Braces are ordinary text in an inspiration example, not placeholders.
        examples = [
            {
                "kind": "text",
                "prompt": "Prompt",
                "answer": "Answer",
                "opener": "Ciao {name}, che bel profilo!",
            },
            {"kind": "photo", "opener": "Bel maglione bro"},
        ]
        config = runner.config_from_dict(base_config(examples))
        self.assertEqual(
            [example.opener for example in config.openers],
            ["Ciao {name}, che bel profilo!", "Bel maglione bro"],
        )
        self.assertEqual(config.openers[0].prompt, "Prompt")
        self.assertEqual(config.openers[0].answer, "Answer")
        self.assertEqual(config.openers[1].kind, "photo")
        self.assertEqual(config.openers[1].prompt, "")

    def test_missing_or_empty_inspiration_config_is_rejected(self):
        for bad in (None, [], ["   "], [""], [12], "Ma sei mio padre", [{}]):
            with self.subTest(bad=bad):
                data = base_config()
                if bad is None:
                    data.pop("openers")
                else:
                    data["openers"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_missing_required_opener_list_is_rejected_even_for_inspiration(self):
        data = base_config([])
        with self.assertRaises(runner.ConfigError):
            runner.config_from_dict(data)

    def test_malformed_structured_examples_are_rejected(self):
        malformed_entries = [
            {"kind": "video", "prompt": "P", "opener": "O"},
            {"kind": "text", "opener": "O"},
            {"kind": "text", "prompt": "  ", "opener": "O"},
            {"kind": "text", "prompt": "P", "answer": "", "opener": "O"},
            {"kind": "text", "prompt": "P", "answer": 3, "opener": "O"},
            {"kind": "text", "prompt": "P", "opener": "  "},
            {"kind": "text", "prompt": "P", "opener": 3},
            {"kind": "text", "prompt": "P", "opener": "O", "extra": "x"},
            {"kind": "photo", "opener": "O", "prompt": "P"},
            {"kind": "photo", "opener": "O", "answer": "A"},
            {"kind": "photo", "opener": ""},
            {"kind": 3, "opener": "O"},
            "not an object",
        ]
        for entry in malformed_entries:
            with self.subTest(entry=entry):
                data = base_config([copy.deepcopy(VALID_EXAMPLE)])
                data["openers"].append(entry)
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)


class ConfigSenderTests(unittest.TestCase):
    def test_shipped_sender_persona_is_valid_and_preserved(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["sender"].get("birth_year"), 1993)
        self.assertNotIn("age", data["sender"])
        config = runner.config_from_dict(data)
        sender = config.sender
        self.assertEqual(sender.gender, "male")
        self.assertEqual(sender.age, date.today().year - 1993)
        self.assertEqual(sender.city_or_neighbourhood, "Quartieri spagnoli")
        self.assertEqual(
            sender.languages,
            ("Italiano", "english", "russian", "spanish", "japanese"),
        )
        self.assertIn("Software engineer", sender.job_or_study)
        self.assertEqual(sender.looking_for, "conoscere nuove persone")
        self.assertTrue(sender.bio.strip())
        self.assertEqual(len(sender.hooks), 8)
        self.assertIn(
            "Ho il mio servizio di streaming tipo Netflix che gira a casa.",
            sender.hooks,
        )
        self.assertEqual(sender.emoji, "never")
        self.assertTrue(sender.use_my_details.strip())
        self.assertTrue(sender.never_mention)
        self.assertEqual(
            set(sender.to_payload()),
            {
                "gender",
                "age",
                "city_or_neighbourhood",
                "languages",
                "job_or_study",
                "looking_for",
                "interests",
                "bio",
                "hooks",
                "tone",
                "emoji",
                "use_my_details",
                "never_mention",
            },
        )
        self.assertEqual(
            sender.to_payload()["hooks"], list(sender.hooks)
        )

    def test_missing_or_malformed_sender_is_rejected(self):
        bad_senders = [
            None,
            [],
            "sender",
            {},
            {key: value for key, value in sample_sender().items() if key != "bio"},
            {**sample_sender(), "unknown": "x"},
            sample_sender(gender=""),
            sample_sender(gender=3),
            sample_sender(age=True),
            sample_sender(age=-1),
            sample_sender(age="33"),
            sample_sender(birth_year=1993),
            {
                key: value
                for key, value in sample_sender().items()
                if key != "age"
            },
            {
                **{
                    key: value
                    for key, value in sample_sender().items()
                    if key != "age"
                },
                "birth_year": True,
            },
            {
                **{
                    key: value
                    for key, value in sample_sender().items()
                    if key != "age"
                },
                "birth_year": "1993",
            },
            {
                **{
                    key: value
                    for key, value in sample_sender().items()
                    if key != "age"
                },
                "birth_year": date.today().year + 1,
            },
            sample_sender(city_or_neighbourhood=" "),
            sample_sender(languages=[]),
            sample_sender(languages="Italiano"),
            sample_sender(languages=["Italiano", ""]),
            sample_sender(job_or_study=""),
            sample_sender(looking_for=""),
            sample_sender(interests=[]),
            sample_sender(interests=["Cooking", None]),
            sample_sender(bio=""),
            sample_sender(tone=[]),
            sample_sender(tone=[""]),
            sample_sender(emoji=""),
            sample_sender(use_my_details=3),
            sample_sender(never_mention="politics"),
            sample_sender(never_mention=[""]),
        ]
        for bad in bad_senders:
            with self.subTest(bad=bad):
                data = base_config()
                if bad is None:
                    data.pop("sender")
                else:
                    data["sender"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_missing_or_malformed_sender_hooks_are_rejected(self):
        for bad in (None, [], [""], ["   "], ["ok", None], "hook", 3):
            with self.subTest(bad=bad):
                sender = sample_sender()
                if bad is None:
                    sender.pop("hooks")
                else:
                    sender["hooks"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(base_config(sender=sender))

    def test_birth_year_computes_sender_age(self):
        sender = sample_sender()
        sender.pop("age")
        sender["birth_year"] = 1993
        config = runner.config_from_dict(base_config(sender=sender))
        self.assertEqual(config.sender.age, date.today().year - 1993)
        self.assertEqual(
            config.sender.to_payload()["age"], date.today().year - 1993
        )

    def test_empty_never_mention_list_is_allowed(self):
        config = runner.config_from_dict(
            base_config(sender=sample_sender(never_mention=[]))
        )
        self.assertEqual(config.sender.never_mention, ())


class ConfigQualificationTests(unittest.TestCase):
    def test_config_json_has_qualification_block_and_no_signals(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIn("qualification", data)
        self.assertNotIn("signals", data)
        config = runner.config_from_dict(data)
        self.assertEqual(
            config.qualification.model,
            "opencode-go/deepseek-v4.1-flash",
        )
        self.assertEqual(config.qualification.timeout_sec, 60.0)
        self.assertEqual(config.qualification.extra_places, [])

    def test_qualification_defaults_and_optional_lists(self):
        data = base_config()
        config = runner.config_from_dict(data)
        self.assertEqual(config.qualification.model, "opencode-go/deepseek-v4.1-flash")
        self.assertEqual(config.qualification.timeout_sec, 20.0)
        self.assertEqual(config.qualification.extra_places, [])
        self.assertEqual(config.qualification.extra_institutions, [])
        self.assertEqual(config.qualification.extra_tie_only_cues, [])

        data["qualification"].update(
            {
                "model": "opencode-go/other",
                "timeout_sec": 5,
                "extra_places": ["Borgo"],
                "extra_institutions": ["Azienda"],
                "extra_tie_only_cues": ["Forza"],
            }
        )
        config = runner.config_from_dict(data)
        self.assertEqual(config.qualification.model, "opencode-go/other")
        self.assertEqual(config.qualification.timeout_sec, 5.0)
        self.assertEqual(config.qualification.extra_places, ["Borgo"])
        self.assertEqual(config.qualification.extra_institutions, ["Azienda"])
        self.assertEqual(config.qualification.extra_tie_only_cues, ["Forza"])

    def test_missing_or_invalid_qualification_block_is_rejected(self):
        base = base_config()
        bad_blocks = (None, {}, [], "opencode-go/model", 3)
        for bad in bad_blocks:
            with self.subTest(bad=bad):
                data = dict(base)
                if bad is None:
                    data.pop("qualification")
                else:
                    data["qualification"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_invalid_qualification_fields_are_rejected(self):
        base = base_config()
        bad_fields = (
            ("model", None),
            ("model", ""),
            ("model", "   "),
            ("model", 5),
            ("timeout_sec", None),
            ("timeout_sec", 0),
            ("timeout_sec", -1),
            ("timeout_sec", "20"),
            ("timeout_sec", True),
            ("extra_places", "Napoli"),
            ("extra_places", [""]),
            ("extra_places", [12]),
            ("extra_institutions", "Federico II"),
            ("extra_institutions", [" "]),
            ("extra_tie_only_cues", "SSC Napoli"),
            ("extra_tie_only_cues", [None]),
        )
        for key, value in bad_fields:
            with self.subTest(key=key, value=value):
                data = json.loads(json.dumps(base))
                data["qualification"][key] = value
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_legacy_signals_are_ignored(self):
        data = base_config()
        data["signals"] = {"italian_words": ["sono", "cucina"]}
        config = runner.config_from_dict(data)
        self.assertFalse(hasattr(config, "signals"))
        self.assertEqual(config.qualification.model, "opencode-go/deepseek-v4.1-flash")


class ConfigCompatibilityTests(unittest.TestCase):
    def test_shipped_compatibility_block_is_valid(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIn("compatibility", data)
        config = runner.config_from_dict(data)
        self.assertEqual(
            set(data["compatibility"]), {"model", "timeout_sec", "soft"}
        )
        self.assertEqual(
            config.compatibility.model,
            "opencode-go/deepseek-v4.1-flash",
        )
        self.assertEqual(config.compatibility.timeout_sec, 180.0)
        self.assertEqual(
            config.compatibility.soft,
            (
                "Looking for a genuine connection and getting to know new people.",
                "Values curiosity, passion for their own interests, and good conversation.",
                "Nerdy/geeky interests (gaming, board games, anime, tech, comics) are a plus, not a requirement.",
                "Enjoys playful banter and dry humor; dislikes scripted small talk and cheesy lines.",
            ),
        )

    def test_empty_soft_criteria_and_custom_values_are_accepted(self):
        data = base_config()
        data["compatibility"] = {
            "model": "opencode-go/other",
            "timeout_sec": 5,
            "soft": [],
        }
        config = runner.config_from_dict(data)
        self.assertEqual(config.compatibility.model, "opencode-go/other")
        self.assertEqual(config.compatibility.timeout_sec, 5.0)
        self.assertEqual(config.compatibility.soft, ())

        data["compatibility"]["soft"] = ["  Shared curiosity  "]
        config = runner.config_from_dict(data)
        self.assertEqual(config.compatibility.soft, ("Shared curiosity",))

    def test_missing_or_malformed_compatibility_block_is_rejected(self):
        base = base_config()
        bad_blocks = (None, {}, [], "opencode-go/model", 3)
        for bad in bad_blocks:
            with self.subTest(bad=bad):
                data = dict(base)
                if bad is None:
                    data.pop("compatibility")
                else:
                    data["compatibility"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_invalid_compatibility_fields_are_rejected(self):
        base = base_config()
        bad_fields = (
            ("model", None),
            ("model", ""),
            ("model", "   "),
            ("model", 5),
            ("timeout_sec", None),
            ("timeout_sec", 0),
            ("timeout_sec", -1),
            ("timeout_sec", "20"),
            ("timeout_sec", True),
            ("soft", "criterion"),
            ("soft", ["criterion", ""]),
            ("soft", [12]),
            ("soft", None),
        )
        for key, value in bad_fields:
            with self.subTest(key=key, value=value):
                data = json.loads(json.dumps(base))
                data["compatibility"][key] = value
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_extra_or_missing_compatibility_keys_are_rejected(self):
        base = base_config()
        missing = json.loads(json.dumps(base))
        missing["compatibility"].pop("soft")
        with self.assertRaises(runner.ConfigError):
            runner.config_from_dict(missing)
        extra = json.loads(json.dumps(base))
        extra["compatibility"]["enabled"] = True
        with self.assertRaises(runner.ConfigError):
            runner.config_from_dict(extra)


if __name__ == "__main__":
    unittest.main()
