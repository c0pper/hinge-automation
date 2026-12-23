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
        "signals": {"italian_words": ["sono"]},
        "openers": openers,
        "max_likes": 1,
    }
    return data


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


if __name__ == "__main__":
    unittest.main()
