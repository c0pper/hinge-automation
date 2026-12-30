from __future__ import annotations

import unittest

from hinge_auto import vitals
from hinge_auto.vital_labels import canonical_vital_label


def _profile(
    sequence: int = 1,
    *,
    vitals_list: list[dict[str, str]] | None = None,
    status: str = "sent",
    verdict: str | None = "in_campania",
) -> dict:
    qualification = (
        {
            "source": "deterministic",
            "verdict": verdict,
            "cues": [],
            "evidence": [],
            "reason": "",
        }
        if verdict is not None
        else None
    )
    return {
        "sequence": sequence,
        "profile_name": f"Profile {sequence}",
        "vitals": vitals_list or [],
        "extraction": {"complete": True, "scrolls": 5},
        "qualification": qualification,
        "ranking": None,
        "selected_prompt": None,
        "opener": None,
        "status": status,
    }


def _vitals(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"label": label, "value": value} for label, value in pairs]


def _bucket(dimension: dict, value: str) -> dict | None:
    for bucket in dimension["buckets"]:
        if bucket["value"] == value:
            return bucket
    return None


class ParsingTests(unittest.TestCase):
    def test_aliases_merge_into_canonical_dimensions(self) -> None:
        profiles = [
            _profile(1, vitals_list=_vitals(("Sexuality", "Straight"))),
            _profile(
                2,
                vitals_list=_vitals(("Sexual orientation", "Straight")),
            ),
            _profile(3, vitals_list=_vitals(("Star sign", "Aries"))),
            _profile(4, vitals_list=_vitals(("Zodiac Sign", "Aries"))),
        ]
        stats = vitals.build_vitals_stats(profiles)
        sexuality = stats["distributions"]["Sexuality"]
        self.assertEqual(sexuality["total"], 2)
        self.assertEqual(_bucket(sexuality, "Straight")["seen"], 2)
        self.assertNotIn("Sexual orientation", stats["distributions"])
        zodiac = stats["distributions"]["Zodiac Sign"]
        self.assertEqual(_bucket(zodiac, "Aries")["seen"], 2)

    def test_location_and_hometown_aliases_merge_at_read_time(self) -> None:
        profiles = [
            _profile(
                1,
                vitals_list=_vitals(
                    ("Location", "Naples"),
                    ("Hometown", "napoli"),
                ),
            ),
            _profile(
                2,
                vitals_list=_vitals(
                    ("Lives in", "Royal Naples"),
                    ("From", "Napoli, Italy"),
                ),
            ),
            _profile(
                3,
                vitals_list=_vitals(
                    ("Location", "Napoli"),
                    ("Hometown", "Naples italy"),
                ),
            ),
            _profile(
                4,
                vitals_list=_vitals(
                    ("Location", "Rome"),
                    ("Hometown", "Berlin"),
                ),
            ),
        ]
        stats = vitals.build_vitals_stats(profiles)
        location = stats["distributions"]["Location"]
        hometown = stats["distributions"]["Hometown"]
        self.assertEqual(_bucket(location, "Napoli")["seen"], 3)
        self.assertIsNone(_bucket(location, "Naples"))
        self.assertIsNone(_bucket(location, "Royal Naples"))
        self.assertEqual(_bucket(location, "Rome")["seen"], 1)
        self.assertEqual(_bucket(hometown, "Napoli")["seen"], 3)
        self.assertIsNone(_bucket(hometown, "napoli"))
        self.assertEqual(_bucket(hometown, "Berlin")["seen"], 1)
        # Analytics must not mutate the raw profile records.
        self.assertEqual(profiles[0]["vitals"][0]["value"], "Naples")
        self.assertEqual(profiles[0]["vitals"][1]["value"], "napoli")

    def test_canonical_vital_label_rejects_unknown(self) -> None:
        self.assertIsNone(canonical_vital_label("Favorite pizza"))
        self.assertEqual(
            canonical_vital_label("  sexual   orientation "), "Sexuality"
        )

    def test_age_and_height_parse_and_invalid_values_become_unknown(self) -> None:
        self.assertEqual(vitals.parse_age("33"), 33)
        self.assertEqual(vitals.parse_age(" 33 years "), 33)
        self.assertIsNone(vitals.parse_age("unknown"))
        self.assertIsNone(vitals.parse_age("12"))
        self.assertEqual(vitals.parse_height_cm("168 cm"), 168)
        self.assertEqual(vitals.parse_height_cm("170"), 170)
        self.assertEqual(vitals.parse_height_cm("1.68 m"), 168)
        self.assertEqual(vitals.parse_height_cm("5 feet 4 inches"), 163)
        self.assertEqual(vitals.parse_height_cm("5 feet and 4 inches"), 163)
        self.assertEqual(vitals.parse_height_cm("5 ft 4 in"), 163)
        self.assertEqual(vitals.parse_height_cm("5'4\""), 163)
        self.assertEqual(vitals.parse_height_cm("5′4″"), 163)
        self.assertEqual(vitals.parse_height_cm("5 feet 4"), 163)
        self.assertEqual(vitals.parse_height_cm("5'"), 152)
        self.assertEqual(vitals.parse_height_cm("64 inches"), 163)
        self.assertEqual(vitals.parse_height_cm("64\""), 163)
        self.assertIsNone(vitals.parse_height_cm("5 feet 12 inches"))
        self.assertIsNone(vitals.parse_height_cm("tall"))

        stats = vitals.build_vitals_stats(
            [
                _profile(
                    1,
                    vitals_list=_vitals(
                        ("Age", "unknown"), ("Height", "tall")
                    ),
                )
            ]
        )
        age_bucket = _bucket(stats["distributions"]["Age"], "unknown")
        height_bucket = _bucket(
            stats["distributions"]["Height"], "unknown"
        )
        self.assertEqual(age_bucket["seen"], 1)
        self.assertEqual(height_bucket["seen"], 1)
        self.assertEqual(stats["quality"]["invalid_values"]["Age"], 1)
        self.assertEqual(stats["quality"]["invalid_values"]["Height"], 1)
        self.assertEqual(stats["age_summary"]["count"], 0)
        self.assertEqual(stats["age_summary"]["unknown"], 1)

    def test_historical_imperial_heights_are_normalized_to_centimeters(self) -> None:
        stats = vitals.build_vitals_stats(
            [
                _profile(1, vitals_list=_vitals(("Height", "5 feet 4 inches"))),
                _profile(2, vitals_list=_vitals(("Height", "5'11\""))),
                _profile(3, vitals_list=_vitals(("Height", "66 inches"))),
            ]
        )
        height = stats["distributions"]["Height"]
        self.assertEqual(_bucket(height, "160-164 cm")["seen"], 1)
        self.assertEqual(_bucket(height, "180+ cm")["seen"], 1)
        self.assertEqual(_bucket(height, "165-169 cm")["seen"], 1)
        self.assertNotIn("unknown", {b["value"] for b in height["buckets"]})
        self.assertEqual(stats["quality"]["invalid_values"]["Height"], 0)
        self.assertEqual(stats["height_summary"]["count"], 3)
        self.assertEqual(stats["height_summary"]["unknown"], 0)

    def test_multi_select_values_split_while_jobs_stay_intact(self) -> None:
        self.assertEqual(
            vitals.split_multi_values("English, Italian"), ["English", "Italian"]
        )
        self.assertEqual(
            vitals.job_keywords("Comic Artist / Editor / Professor"),
            ("comic", "artist", "editor", "professor"),
        )
        stats = vitals.build_vitals_stats(
            [
                _profile(
                    1,
                    vitals_list=_vitals(
                        ("Dating intentions", "Long-term relationship, open to short"),
                        ("Job", "Comic Artist, Editor"),
                    ),
                )
            ]
        )
        intents = stats["distributions"]["Dating intentions"]
        values = {bucket["value"] for bucket in intents["buckets"]}
        self.assertEqual(
            values, {"Long-term relationship", "open to short"}
        )
        job_values = [bucket["value"] for bucket in stats["jobs"]["values"]]
        self.assertEqual(job_values, ["Comic Artist, Editor"])
        keyword_values = {bucket["value"] for bucket in stats["jobs"]["keywords"]}
        self.assertEqual(keyword_values, {"comic", "artist", "editor"})


class AggregationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profiles = [
            _profile(
                1,
                vitals_list=_vitals(
                    ("Age", "30"),
                    ("Gender", "Woman"),
                    ("Sexuality", "Straight"),
                    ("Religion", "Agnostic"),
                    ("Dating intentions", "Long-term relationship, open to short"),
                    ("Relationship type", "Monogamy"),
                    ("Children", "Don't have children"),
                    ("Family plans", "Want children"),
                    ("Job", "Comic Artist, Editor"),
                    ("Languages Spoken", "English, Italian"),
                ),
                status="sent",
            ),
            _profile(
                2,
                vitals_list=_vitals(
                    ("Age", "31"),
                    ("Gender", "Woman"),
                    ("Sexual orientation", "Straight"),
                    ("Religion", "Agnostic"),
                    ("Dating intentions", "Long-term relationship"),
                    ("Relationship type", "Monogamy"),
                    ("Children", "Don't have children"),
                    ("Family plans", "Want children"),
                    ("Languages Spoken", "English, Italian"),
                ),
                status="sent",
            ),
            _profile(
                3,
                vitals_list=_vitals(
                    ("Age", "32"),
                    ("Gender", "Man"),
                    ("Sexuality", "Straight"),
                    ("Religion", "Atheist"),
                    ("Dating intentions", "Short-term relationship"),
                    ("Relationship type", "Non-monogamy"),
                    ("Children", "Don't have children"),
                    ("Family plans", "Not sure"),
                    ("Languages Spoken", "Italian"),
                ),
                status="skipped",
                verdict="not_campania",
            ),
            _profile(
                4,
                vitals_list=_vitals(
                    ("Age", "40"),
                    ("Gender", "Woman"),
                    ("Sexuality", "Pansexual"),
                    ("Dating intentions", "Long-term relationship, open to short"),
                    ("Relationship type", "Monogamy"),
                    ("Children", "Don't have children"),
                    ("Family plans", "Don't want children"),
                ),
                status="sent",
            ),
        ]

    def test_distribution_buckets_include_outcome_counts(self) -> None:
        stats = vitals.build_vitals_stats(self.profiles)
        self.assertTrue(stats["available"])
        self.assertEqual(stats["profile_count"], 4)
        self.assertEqual(
            stats["outcome_counts"],
            {"seen": 4, "qualified": 3, "sent": 3},
        )
        age = stats["distributions"]["Age"]
        bucket = _bucket(age, "30-34")
        self.assertEqual(bucket["seen"], 3)
        self.assertEqual(bucket["qualified"], 2)
        self.assertEqual(bucket["sent"], 2)
        self.assertEqual(stats["age_summary"]["count"], 4)
        self.assertEqual(stats["age_summary"]["median"], 31.5)
        self.assertEqual(stats["age_summary"]["min"], 30)
        self.assertEqual(stats["age_summary"]["max"], 40)

    def test_missing_vitals_and_coverage(self) -> None:
        stats = vitals.build_vitals_stats(self.profiles)
        self.assertEqual(stats["distributions"]["Religion"]["total"], 3)
        self.assertEqual(
            stats["coverage"]["Religion"],
            {"count": 3, "total": 4, "rate": 0.75},
        )
        self.assertEqual(
            stats["coverage"]["Politics"],
            {"count": 0, "total": 4, "rate": 0.0},
        )
        self.assertEqual(
            stats["quality"]["completeness"],
            [
                {"vitals_count": 7, "profiles": 1},
                {"vitals_count": 9, "profiles": 2},
                {"vitals_count": 10, "profiles": 1},
            ],
        )
        self.assertIn(
            {"label": "Gender", "count": 4},
            stats["quality"]["raw_labels"],
        )

    def test_unknown_raw_label_is_surfaced(self) -> None:
        stats = vitals.build_vitals_stats(
            [
                _profile(
                    1,
                    vitals_list=_vitals(
                        ("Favorite pizza", "Margherita"),
                        ("Age", "30"),
                    ),
                )
            ]
        )
        self.assertEqual(
            stats["quality"]["unmapped_labels"],
            [{"label": "Favorite pizza", "count": 1}],
        )
        self.assertIn(
            {"label": "Favorite pizza", "count": 1},
            stats["quality"]["raw_labels"],
        )
        self.assertNotIn("Favorite pizza", stats["distributions"])

    def test_empty_profiles_returns_zeroed_vitals(self) -> None:
        stats = vitals.build_vitals_stats([])
        self.assertFalse(stats["available"])
        self.assertEqual(stats["profile_count"], 0)
        self.assertEqual(stats["distributions"], {})
        self.assertEqual(stats["jobs"], {"values": [], "keywords": []})
        self.assertEqual(stats["age_summary"]["count"], 0)
        self.assertEqual(
            stats["coverage"]["Age"], {"count": 0, "total": 0, "rate": 0.0}
        )
        self.assertEqual(stats["quality"]["raw_labels"], [])
        self.assertEqual(stats["quality"]["completeness"], [])
        self.assertEqual(stats["drift"], [])

    def test_cooccurrence_and_per_run_drift(self) -> None:
        first_run = {
            "run_id": "run-1",
            "profiles": [
                _profile(
                    1,
                    vitals_list=_vitals(
                        ("Age", "30"),
                        ("Relationship type", "Monogamy"),
                        ("Dating intentions", "Long-term relationship, open to short"),
                        ("Children", "Don't have children"),
                        ("Family plans", "Want children"),
                    ),
                ),
                _profile(
                    2,
                    vitals_list=_vitals(
                        ("Age", "34"),
                        ("Relationship type", "Monogamy"),
                        ("Dating intentions", "Long-term relationship"),
                        ("Children", "Don't have children"),
                        ("Family plans", "Want children"),
                    ),
                ),
            ],
        }
        second_run = {
            "run_id": "run-2",
            "profiles": [
                _profile(
                    3,
                    vitals_list=_vitals(
                        ("Age", "40"),
                        ("Relationship type", "Non-monogamy"),
                        ("Dating intentions", "Short-term relationship"),
                        ("Children", "Don't have children"),
                        ("Family plans", "Not sure"),
                    ),
                )
            ],
        }
        profiles = first_run["profiles"] + second_run["profiles"]
        stats = vitals.build_vitals_stats(
            profiles, runs=[second_run, first_run]
        )
        pair = stats["cooccurrence"][0]
        self.assertEqual(pair["first_vital"], "Relationship type")
        self.assertEqual(pair["second_vital"], "Dating intentions")
        cell_counts = {
            (cell["first"], cell["second"]): cell["count"]
            for cell in pair["cells"]
        }
        self.assertEqual(
            cell_counts[("Monogamy", "Long-term relationship")], 2
        )
        self.assertEqual(cell_counts[("Monogamy", "open to short")], 1)
        self.assertEqual(cell_counts[("Non-monogamy", "Short-term relationship")], 1)

        drift = {entry["run_id"]: entry for entry in stats["drift"]}
        self.assertEqual(drift["run-1"]["profiles"], 2)
        self.assertEqual(drift["run-1"]["median_age"], 32.0)
        self.assertEqual(
            drift["run-1"]["top_dating_intention"], "Long-term relationship"
        )
        self.assertEqual(
            drift["run-1"]["top_relationship_type"], "Monogamy"
        )
        self.assertGreater(drift["run-1"]["coverage_rate"], 0)
        self.assertEqual(len(stats["quality"]["per_run"]), 2)

    def test_sender_comparisons_and_invalid_context(self) -> None:
        sender = vitals.SenderContext(
            age=32,
            languages=("English", "Italian"),
            looking_for="Long-term relationship",
        )
        stats = vitals.build_vitals_stats(self.profiles, sender=sender)
        sender_stats = stats["sender"]
        self.assertTrue(sender_stats["available"])
        gap_buckets = {
            bucket["value"]: bucket["seen"]
            for bucket in sender_stats["age_gap"]["buckets"]
        }
        self.assertEqual(
            gap_buckets,
            {
                "1-2 years younger": 2,
                "Same age": 1,
                "3+ years older": 1,
            },
        )
        self.assertEqual(
            sender_stats["shared_languages"]["profiles_with_languages"], 3
        )
        self.assertEqual(sender_stats["shared_languages"]["matched_profiles"], 3)
        self.assertEqual(sender_stats["intent_overlap"]["matched_profiles"], 3)

        unavailable = vitals.build_vitals_stats(self.profiles, sender=None)
        self.assertFalse(unavailable["sender"]["available"])
        self.assertIsNone(unavailable["sender"]["age_gap"])

        invalid = vitals.build_vitals_stats(
            self.profiles, sender={"age": "thirty"}
        )
        self.assertFalse(invalid["sender"]["available"])

    def test_sender_context_from_config_validation(self) -> None:
        config = {
            "sender": {
                "age": 32,
                "languages": ["English", "Italian"],
                "looking_for": "Long-term relationship",
                "bio": "secret bio",
            }
        }
        parsed = vitals.sender_context_from_config(config)
        self.assertEqual(
            parsed,
            vitals.SenderContext(
                age=32,
                languages=("English", "Italian"),
                looking_for="Long-term relationship",
            ),
        )
        from datetime import date

        birth_year_config = {
            "sender": {
                "birth_year": 1993,
                "languages": ["English", "Italian"],
                "looking_for": "Long-term relationship",
            }
        }
        from_birth_year = vitals.sender_context_from_config(
            birth_year_config
        )
        self.assertEqual(
            from_birth_year,
            vitals.SenderContext(
                age=date.today().year - 1993,
                languages=("English", "Italian"),
                looking_for="Long-term relationship",
            ),
        )
        self.assertIsNone(vitals.sender_context_from_config({}))
        self.assertIsNone(
            vitals.sender_context_from_config({"sender": {"age": True}})
        )

    def test_redaction_omits_sensitive_dimensions_and_small_buckets(self) -> None:
        default_stats = vitals.build_vitals_stats(self.profiles)
        self.assertIn("Sexuality", default_stats["distributions"])
        self.assertIn("Religion", default_stats["distributions"])
        self.assertFalse(default_stats["redaction"]["redacted"])

        redacted = vitals.build_vitals_stats(self.profiles, redact=True)
        self.assertNotIn("Sexuality", redacted["distributions"])
        self.assertNotIn("Religion", redacted["distributions"])
        self.assertEqual(
            redacted["redaction"]["omitted_dimensions"],
            ["Religion", "Sexuality"],
        )
        self.assertTrue(redacted["redaction"]["redacted"])
        self.assertGreater(redacted["redaction"]["hidden_buckets"], 0)
        self.assertGreater(redacted["redaction"]["hidden_profiles"], 0)
        # Gender Woman has 3 profiles and survives; Man (1) is hidden.
        gender = redacted["distributions"]["Gender"]
        self.assertEqual([bucket["value"] for bucket in gender["buckets"]], ["Woman"])
        # Coverage diagnostics remain available.
        self.assertEqual(redacted["coverage"]["Religion"]["total"], 4)


if __name__ == "__main__":
    unittest.main()
