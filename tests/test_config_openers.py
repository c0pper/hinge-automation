from __future__ import annotations

import json
import unittest
from pathlib import Path

from hinge_auto import runner


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.json"
README_PATH = Path(__file__).resolve().parents[1] / "README.md"


def configured_openers() -> list[str]:
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return data["openers"]


def base_config(openers):
    data = {
        "qualification": {
            "model": "opencode-go/deepseek-v4.1-flash",
            "timeout_sec": 20.0,
        },
        "openers": openers,
        "max_likes": 1,
    }
    return data


class ConfigDndTests(unittest.TestCase):
    def test_enable_dnd_defaults_true_and_parses_booleans(self):
        data = base_config(["Ma sei mio padre"])
        self.assertTrue(runner.config_from_dict(data).enable_dnd)
        data["enable_dnd"] = False
        self.assertFalse(runner.config_from_dict(data).enable_dnd)
        data["enable_dnd"] = True
        self.assertTrue(runner.config_from_dict(data).enable_dnd)

    def test_enable_dnd_rejects_non_booleans(self):
        for bad in (None, 0, 1, "true", "", [], {}):
            with self.subTest(bad=bad):
                data = base_config(["Ma sei mio padre"])
                data["enable_dnd"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_shipped_config_enables_dnd(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIs(data["enable_dnd"], True)
        self.assertTrue(runner.config_from_dict(data).enable_dnd)


class ConfigOpenerTests(unittest.TestCase):
    def test_configured_openers_are_proven_inspiration_strings(self):
        examples = configured_openers()
        self.assertIsInstance(examples, list)
        self.assertTrue(examples, "opener inspiration list must not be empty")
        readme = README_PATH.read_text(encoding="utf-8")
        for opener in examples:
            self.assertIsInstance(opener, str)
            self.assertTrue(opener.strip())
            self.assertIn(opener, readme)
            self.assertNotIn("{", opener)
            self.assertNotIn("captured text truncated", opener)

    def test_inspiration_examples_are_loaded_without_template_validation(self):
        # Braces are ordinary text in an inspiration example, not placeholders.
        examples = ["Ciao {name}, che bel profilo!", "Ma sei mio padre"]
        config = runner.config_from_dict(base_config(examples))
        self.assertEqual(config.openers, examples)

    def test_missing_or_empty_inspiration_config_is_rejected(self):
        for bad in (None, [], ["   "], [""], [12], "Ma sei mio padre"):
            with self.subTest(bad=bad):
                data = base_config(bad)
                if bad is None:
                    data.pop("openers")
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_missing_required_opener_list_is_rejected_even_for_inspiration(self):
        data = base_config([])
        with self.assertRaises(runner.ConfigError):
            runner.config_from_dict(data)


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
        self.assertEqual(config.qualification.timeout_sec, 20.0)
        self.assertEqual(config.qualification.extra_places, [])

    def test_qualification_defaults_and_optional_lists(self):
        data = base_config(["Ma sei mio padre"])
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
        base = base_config(["Ma sei mio padre"])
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
        base = base_config(["Ma sei mio padre"])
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
        data = base_config(["Ma sei mio padre"])
        data["signals"] = {"italian_words": ["sono", "cucina"]}
        config = runner.config_from_dict(data)
        self.assertFalse(hasattr(config, "signals"))
        self.assertEqual(config.qualification.model, "opencode-go/deepseek-v4.1-flash")


if __name__ == "__main__":
    unittest.main()
