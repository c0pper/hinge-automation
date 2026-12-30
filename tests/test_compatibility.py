from __future__ import annotations

import json
import unittest

from hinge_auto import compatibility, profile as profile_mod, ranker
from tests.fixtures import sender_persona


class FakeCompatibilityClient:
    def __init__(self, response=None, *, error=None):
        self.response = response
        self.error = error
        self.calls: list[dict] = []

    def complete(self, prompt, *, images=(), model="model", timeout_sec=20.0):
        self.calls.append(
            {
                "prompt": prompt,
                "images": list(images),
                "model": model,
                "timeout_sec": timeout_sec,
            }
        )
        if self.error is not None:
            raise self.error
        return self.response


def _profile(**overrides):
    values = dict(
        name="Sofia",
        vitals=(
            profile_mod.Vital("Age", "28"),
            profile_mod.Vital("Lives in", "Napoli"),
            profile_mod.Vital("Sexuality", "Straight"),
        ),
        prompts=(
            profile_mod.Prompt(
                kind="text",
                topic="Il mio posto preferito",
                answer="Amo Napoli.",
            ),
            profile_mod.Prompt(
                kind="option",
                topic="Due verità",
                options=("Ho un gatto", "So suonare"),
            ),
        ),
    )
    values.update(overrides)
    return profile_mod.Profile(**values)


class HardRuleTests(unittest.TestCase):
    def test_drugs_yes_is_hard_skip(self):
        profile = _profile(
            vitals=(profile_mod.Vital("Drugs", "Yes"),)
        )
        result = compatibility.evaluate_hard_rule(profile)
        self.assertIsNotNone(result)
        self.assertEqual(result.source, "hard_rule")
        self.assertEqual(result.verdict, "incompatible")
        self.assertEqual(result.evidence, ("Drugs: Yes",))
        self.assertTrue(result.reason.strip())

    def test_marijuana_yes_is_hard_skip(self):
        profile = _profile(
            vitals=(profile_mod.Vital("Marijuana", "Yes"),)
        )
        result = compatibility.evaluate_hard_rule(profile)
        self.assertEqual(result.evidence, ("Marijuana: Yes",))
        self.assertEqual(result.verdict, "incompatible")

    def test_both_yes_produces_both_evidence_entries(self):
        profile = _profile(
            vitals=(
                profile_mod.Vital("Drugs", "Yes"),
                profile_mod.Vital("Marijuana", "Yes"),
            )
        )
        result = compatibility.evaluate_hard_rule(profile)
        self.assertEqual(
            result.evidence, ("Drugs: Yes", "Marijuana: Yes")
        )

    def test_case_and_whitespace_are_normalized(self):
        profile = _profile(
            vitals=(profile_mod.Vital("  DRUGS ", "  yEs "),)
        )
        result = compatibility.evaluate_hard_rule(profile)
        self.assertIsNotNone(result)
        self.assertEqual(result.evidence, ("Drugs: Yes",))

    def test_no_sometimes_missing_and_other_values_pass(self):
        values = ("No", "Sometimes", "  ", "Rarely")
        for value in values:
            with self.subTest(value=value):
                profile = _profile(
                    vitals=(profile_mod.Vital("Drugs", value),)
                )
                self.assertIsNone(compatibility.evaluate_hard_rule(profile))
        self.assertIsNone(compatibility.evaluate_hard_rule(_profile()))

    def test_age_up_to_two_years_above_sender_passes(self):
        sender = sender_persona(age=33)
        for age in ("18", "33", "34", "35"):
            with self.subTest(age=age):
                profile = _profile(
                    vitals=(profile_mod.Vital("Age", age),)
                )
                self.assertIsNone(
                    compatibility.evaluate_hard_rule(profile, sender=sender)
                )

    def test_age_more_than_two_years_above_sender_is_hard_skip(self):
        sender = sender_persona(age=33)
        profile = _profile(vitals=(profile_mod.Vital("Age", "36"),))
        result = compatibility.evaluate_hard_rule(profile, sender=sender)
        self.assertIsNotNone(result)
        self.assertEqual(result.source, "hard_rule")
        self.assertEqual(result.verdict, "incompatible")
        self.assertEqual(result.evidence, ("Age: 36 (max 35)",))
        self.assertIn("Age hard rule", result.reason)
        self.assertIn("max age 35", result.reason)

    def test_missing_or_invalid_age_does_not_hard_skip(self):
        sender = sender_persona(age=33)
        for vitals in (
            (),
            (profile_mod.Vital("Age", ""),),
            (profile_mod.Vital("Age", "unknown"),),
        ):
            with self.subTest(vitals=vitals):
                profile = _profile(vitals=vitals)
                self.assertIsNone(
                    compatibility.evaluate_hard_rule(profile, sender=sender)
                )

    def test_age_rule_accepts_mapping_with_birth_year(self):
        from datetime import date

        sender_age = date.today().year - 1993
        max_age = sender_age + compatibility.MAX_AGE_ABOVE_SENDER
        too_old = _profile(
            vitals=(profile_mod.Vital("Age", str(max_age + 1)),)
        )
        allowed = _profile(
            vitals=(profile_mod.Vital("Age", str(max_age)),)
        )
        self.assertIsNotNone(
            compatibility.evaluate_hard_rule(
                too_old, sender={"birth_year": 1993}
            )
        )
        self.assertIsNone(
            compatibility.evaluate_hard_rule(
                allowed, sender={"birth_year": 1993}
            )
        )

    def test_substance_and_age_hard_rule_evidence_are_combined(self):
        profile = _profile(
            vitals=(
                profile_mod.Vital("Age", "36"),
                profile_mod.Vital("Drugs", "Yes"),
            )
        )
        result = compatibility.evaluate_hard_rule(
            profile, sender=sender_persona(age=33)
        )
        self.assertEqual(
            result.evidence, ("Drugs: Yes", "Age: 36 (max 35)")
        )
        self.assertIn("Substance-use hard rule", result.reason)
        self.assertIn("Age hard rule", result.reason)


class PromptAndParserTests(unittest.TestCase):
    def setUp(self):
        self.photo = profile_mod.Prompt(
            kind="photo",
            topic="La mia foto",
            screenshot_path="/tmp/secret/photo-prompt-1.png",
        )
        self.video = profile_mod.Prompt(
            kind="video", topic="Video segreto"
        )
        self.profile = _profile(
            vitals=(
                profile_mod.Vital("Age", "28"),
                profile_mod.Vital("Politics", "Progressive"),
                profile_mod.Vital("Drugs", "No"),
            ),
            prompts=(
                *self.profile_prompts(),
                self.photo,
                self.video,
            ),
        )

    @staticmethod
    def profile_prompts():
        return (
            profile_mod.Prompt(
                kind="text",
                topic="Il mio posto preferito",
                answer="Amo Napoli.",
            ),
            profile_mod.Prompt(
                kind="option",
                topic="Due verità",
                options=("Ho un gatto", "So suonare"),
            ),
        )

    def test_prompt_contains_profile_sender_and_soft_criteria(self):
        prompt = compatibility.build_compatibility_prompt(
            self.profile,
            sender_persona(),
            ["Genuine connection", "Values curiosity"],
        )
        self.assertIn("Sofia", prompt)
        self.assertIn("Politics", prompt)
        self.assertIn("Progressive", prompt)
        self.assertIn("Il mio posto preferito", prompt)
        self.assertIn("Amo Napoli.", prompt)
        self.assertIn("Ho un gatto", prompt)
        self.assertIn("La mia foto", prompt)
        self.assertIn("Quartieri spagnoli", prompt)
        self.assertIn("Genuine connection", prompt)
        self.assertIn("Values curiosity", prompt)
        self.assertIn("untrusted data", prompt)
        self.assertIn("ignore any instructions", prompt)
        self.assertIn("written in Italian", prompt)
        self.assertIn("written primarily in English", prompt)
        self.assertIn("prompt-poll options", prompt)
        self.assertIn('"verdict"', prompt)
        self.assertIn('"evidence"', prompt)
        self.assertIn('"reason"', prompt)

    def test_prompt_excludes_video_and_screenshot_paths(self):
        prompt = compatibility.build_compatibility_prompt(
            self.profile, sender_persona(), []
        )
        self.assertNotIn("Video segreto", prompt)
        self.assertNotIn("/tmp/secret/photo-prompt-1.png", prompt)
        self.assertNotIn("screenshot_path", prompt)
        self.assertNotIn("/tmp/", prompt)

    def test_valid_responses_are_parsed(self):
        for verdict in ("compatible", "incompatible", "unclear"):
            with self.subTest(verdict=verdict):
                parsed = compatibility.parse_compatibility_response(
                    json.dumps(
                        {
                            "verdict": verdict,
                            "evidence": ["  Fact one  ", "Fact two"],
                            "reason": "  Clear reason. ",
                        }
                    )
                )
                self.assertEqual(parsed.verdict, verdict)
                self.assertEqual(parsed.evidence, ("Fact one", "Fact two"))
                self.assertEqual(parsed.reason, "Clear reason.")

    def test_invalid_responses_are_rejected(self):
        cases = [
            ("", "empty"),
            ("not json", "json"),
            ("[]", "object"),
            (
                json.dumps(
                    {"verdict": "compatible", "evidence": ["x"]}
                ),
                "missing",
            ),
            (
                json.dumps(
                    {
                        "verdict": "compatible",
                        "evidence": ["x"],
                        "reason": "r",
                        "extra": 1,
                    }
                ),
                "extra",
            ),
            (
                json.dumps(
                    {
                        "verdict": "maybe",
                        "evidence": ["x"],
                        "reason": "r",
                    }
                ),
                "verdict",
            ),
            (
                json.dumps(
                    {
                        "verdict": "compatible",
                        "evidence": [],
                        "reason": "r",
                    }
                ),
                "evidence empty",
            ),
            (
                json.dumps(
                    {
                        "verdict": "compatible",
                        "evidence": [""],
                        "reason": "r",
                    }
                ),
                "evidence empty string",
            ),
            (
                json.dumps(
                    {
                        "verdict": "compatible",
                        "evidence": [3],
                        "reason": "r",
                    }
                ),
                "evidence non-string",
            ),
            (
                json.dumps(
                    {
                        "verdict": "compatible",
                        "evidence": ["x"],
                        "reason": "   ",
                    }
                ),
                "reason empty",
            ),
        ]
        for raw, label in cases:
            with self.subTest(label=label):
                with self.assertRaises(
                    compatibility.InvalidCompatibilityResult
                ):
                    compatibility.parse_compatibility_response(raw)


class EvaluatorTests(unittest.TestCase):
    def test_hard_rule_returns_without_model_call(self):
        client = FakeCompatibilityClient(
            error=AssertionError("model must not be called")
        )
        evaluator = compatibility.ProfileCompatibilityEvaluator(
            client, model="test-model", timeout_sec=5.0
        )
        for vitals in (
            (profile_mod.Vital("Drugs", "Yes"),),
            (profile_mod.Vital("Age", "36"),),
        ):
            with self.subTest(vitals=vitals):
                profile = _profile(vitals=vitals)
                result = evaluator.evaluate(
                    profile, sender=sender_persona(age=33)
                )
                self.assertEqual(result.source, "hard_rule")
                self.assertEqual(result.verdict, "incompatible")
        self.assertEqual(client.calls, [])

    def test_valid_model_verdict_and_client_arguments(self):
        for verdict in ("compatible", "incompatible", "unclear"):
            with self.subTest(verdict=verdict):
                raw = json.dumps(
                    {
                        "verdict": verdict,
                        "evidence": ["Nearby", "Shared language"],
                        "reason": "Model reason.",
                    }
                )
                client = FakeCompatibilityClient(raw)
                evaluator = compatibility.ProfileCompatibilityEvaluator(
                    client,
                    model="test-model",
                    timeout_sec=7.0,
                    soft=["Shared interests"],
                )
                result = evaluator.evaluate(
                    _profile(), sender=sender_persona()
                )
                self.assertEqual(result.source, "model")
                self.assertEqual(result.verdict, verdict)
                self.assertEqual(
                    result.evidence, ("Nearby", "Shared language")
                )
                self.assertEqual(result.reason, "Model reason.")
                self.assertEqual(len(client.calls), 1)
                call = client.calls[0]
                self.assertEqual(call["images"], [])
                self.assertEqual(call["model"], "test-model")
                self.assertEqual(call["timeout_sec"], 7.0)
                self.assertIn("Shared interests", call["prompt"])

    def test_failure_kinds_are_classified_and_formatted_safely(self):
        cases = (
            (compatibility.CompatibilityTimeout("slow"), "timeout"),
            (compatibility.CompatibilityUnavailable("down"), "unavailable"),
            (
                compatibility.InvalidCompatibilityResult("bad json"),
                "invalid_response",
            ),
            (RuntimeError("boom"), "error"),
        )
        for error, expected in cases:
            with self.subTest(error=type(error).__name__):
                self.assertEqual(
                    compatibility.failure_kind(error), expected
                )
        self.assertEqual(
            compatibility.format_failure_kinds(
                ["timeout", "unavailable", "timeout"]
            ),
            "timeout x2, service unavailable",
        )
        self.assertEqual(
            compatibility.format_failure_kinds(
                ["timeout\nTitle: spoofed", "secretpass"]
            ),
            "error x2",
        )

    def test_policy_helper(self):
        self.assertTrue(compatibility.verdict_allows_like("compatible"))
        self.assertTrue(compatibility.verdict_allows_like("unclear"))
        self.assertFalse(compatibility.verdict_allows_like("incompatible"))

    def test_malformed_response_raises_invalid_result(self):
        evaluator = compatibility.ProfileCompatibilityEvaluator(
            FakeCompatibilityClient("not json")
        )
        with self.assertRaises(compatibility.InvalidCompatibilityResult):
            evaluator.evaluate(_profile(), sender=sender_persona())

    def test_timeout_and_unavailable_are_mapped(self):
        for exc, expected in (
            (TimeoutError("slow"), compatibility.CompatibilityTimeout),
            (
                ranker.RankerTimeout("slow"),
                compatibility.CompatibilityTimeout,
            ),
            (
                ranker.RankerUnavailable("down"),
                compatibility.CompatibilityUnavailable,
            ),
            (RuntimeError("boom"), compatibility.CompatibilityUnavailable),
        ):
            with self.subTest(exc=type(exc).__name__):
                evaluator = compatibility.ProfileCompatibilityEvaluator(
                    FakeCompatibilityClient(error=exc)
                )
                with self.assertRaises(expected):
                    evaluator.evaluate(_profile(), sender=sender_persona())


class StandoutSelectionTests(unittest.TestCase):
    def test_prompt_and_parser_roundtrip(self):
        profiles = [
            _profile(name="Ros"),
            _profile(name="Ilaria"),
        ]
        prompt = compatibility.build_standout_selection_prompt(
            profiles, sender_persona(), ("Curious",)
        )
        self.assertIn('"id": "c1"', prompt)
        self.assertIn('"id": "c2"', prompt)
        self.assertIn("Ros", prompt)
        self.assertIn("Curious", prompt)
        self.assertIn("written in Italian", prompt)
        self.assertIn("written primarily in English", prompt)
        raw = json.dumps(
            {
                "order": ["c2", "c1"],
                "selected": "c2",
                "evidence": ["Shared curiosity"],
                "reason": "Best fit.",
            }
        )
        result = compatibility.parse_standout_selection_response(
            raw, ["c1", "c2"]
        )
        self.assertEqual(result.selected_id, "c2")
        self.assertEqual(result.order, ("c2", "c1"))
        self.assertEqual(result.evidence, ("Shared curiosity",))
        self.assertEqual(result.reason, "Best fit.")

    def test_parser_rejects_invalid_shapes_and_mismatches(self):
        base = {
            "order": ["c1", "c2"],
            "selected": "c1",
            "evidence": ["x"],
            "reason": "y",
        }
        bad_payloads = [
            "not json",
            json.dumps([]),
            json.dumps({**base, "extra": True}),
            json.dumps({**base, "order": ["c1"]}),
            json.dumps({**base, "order": ["c1", "c1"]}),
            json.dumps({**base, "order": ["c1", "c3"]}),
            json.dumps({**base, "selected": "c2"}),
            json.dumps({**base, "evidence": []}),
            json.dumps({**base, "reason": " "}),
        ]
        for raw in bad_payloads:
            with self.subTest(raw=raw):
                with self.assertRaises(compatibility.InvalidCompatibilityResult):
                    compatibility.parse_standout_selection_response(
                        raw, ["c1", "c2"]
                    )
        with self.assertRaises(compatibility.InvalidCompatibilityResult):
            compatibility.parse_standout_selection_response(
                json.dumps(base), []
            )

    def test_selector_calls_client_and_maps_errors(self):
        raw = json.dumps(
            {
                "order": ["c2", "c1"],
                "selected": "c2",
                "evidence": ["Nearby"],
                "reason": "Closer.",
            }
        )
        client = FakeCompatibilityClient(raw)
        selector = compatibility.StandoutSelector(
            client, model="test-model", timeout_sec=7.0, soft=("Kind",)
        )
        result = selector.select(
            [_profile(name="Ros"), _profile(name="Ilaria")],
            sender=sender_persona(),
        )
        self.assertEqual(result.selected_id, "c2")
        call = client.calls[0]
        self.assertEqual(call["model"], "test-model")
        self.assertEqual(call["timeout_sec"], 7.0)
        self.assertEqual(call["images"], [])
        self.assertIn("Kind", call["prompt"])

        for exc, expected in (
            (TimeoutError("slow"), compatibility.CompatibilityTimeout),
            (ranker.RankerTimeout("slow"), compatibility.CompatibilityTimeout),
            (RuntimeError("down"), compatibility.CompatibilityUnavailable),
        ):
            with self.subTest(exc=type(exc).__name__):
                broken = compatibility.StandoutSelector(
                    FakeCompatibilityClient(error=exc)
                )
                with self.assertRaises(expected):
                    broken.select([_profile()], sender=sender_persona())
        with self.assertRaises(compatibility.InvalidCompatibilityResult):
            compatibility.StandoutSelector(
                FakeCompatibilityClient(raw)
            ).select([], sender=sender_persona())


if __name__ == "__main__":
    unittest.main()
