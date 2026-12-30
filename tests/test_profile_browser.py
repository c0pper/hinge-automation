from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from hinge_auto import importer
from hinge_auto.profile_browser import ProfileBrowser, parse_height_value
from hinge_auto.stats import StatsScanner
from tests import db_fixtures
from tests.test_stats import profile_record, write_log

try:
    from fastapi.testclient import TestClient

    from hinge_auto.web.app import create_app
    from hinge_auto.web.auth import DashboardAuthConfig

    HAVE_WEB_EXTRA = True
except ModuleNotFoundError:  # pragma: no cover - exercised without uv extra
    HAVE_WEB_EXTRA = False


NOW = datetime(2026, 12, 24, 13, 0, 0)
RUN_A = "run-20261223-120000-000000"
RUN_B = "run-20261224-120000-000000"
STAMP_A = "20261223-120000-000000"
STAMP_B = "20261224-120000-000000"
RUN_C = "run-20261224-130000-000000"
STAMP_C = "20261224-130000-000000"


def _seed_photo_profiles(artifacts: Path) -> None:
    photo_relative = f"profile-photos/{RUN_C}/1.png"
    target = artifacts / photo_relative
    target.parent.mkdir(parents=True)
    target.write_bytes(b"\x89PNG\r\n\x1a\nphoto")
    (artifacts.parent / "outside.png").write_bytes(b"secret")
    profiles = []
    for sequence, name, photo in (
        (1, "Photo Person", photo_relative),
        (2, "Missing Photo", f"profile-photos/{RUN_C}/2.png"),
        (3, "Unsafe Photo", "../outside.png"),
    ):
        record = profile_record(sequence, name, vitals=[])
        record["photo"] = photo
        profiles.append(record)
    write_log(artifacts, STAMP_C, profiles)


def _vitals(**values: str) -> list[dict[str, str]]:
    return [{"label": label.replace("_", " "), "value": value} for label, value in values.items()]


def _seed_artifacts(artifacts: Path) -> None:
    write_log(
        artifacts,
        STAMP_A,
        [
            profile_record(
                1,
                "Alice",
                status="sent",
                verdict="in_campania",
                scrolls=10,
                complete=True,
                opener="Hi Alice",
                compatibility={
                    "source": "model",
                    "verdict": "compatible",
                    "evidence": ["Secret shared detail"],
                    "reason": "Private compatibility reason",
                },
                vitals=_vitals(
                    Age="30",
                    Gender="Woman",
                    Height="168 cm",
                    Drinking="Sometimes",
                    Education="Bachelor's degree",
                    Children="Don't have children",
                    Family_plans="Want children",
                    Languages_Spoken="English, Italian",
                    Zodiac_Sign="Aries",
                    Location="Napoli",
                ),
            ),
            profile_record(
                2,
                "bob",
                status="skipped",
                verdict="not_campania",
                scrolls=4,
                complete=False,
                opener=None,
                compatibility={
                    "source": "hard_rule",
                    "verdict": "incompatible",
                    "evidence": ["Drugs: Yes"],
                    "reason": "Substance-use hard rule skipped.",
                },
                vitals=_vitals(
                    Age="25",
                    Gender="Man",
                    Height="5'7\"",
                    Drinking="No",
                    Education="High School",
                    Children="Have children",
                    Family_plans="Don't want children",
                    Languages_Spoken="English",
                    Zodiac_Sign="Pisces",
                    Location="Rome",
                ),
            ),
            profile_record(
                3,
                "",
                status="unknown_screen",
                verdict=None,
                scrolls=2,
                complete=False,
                prompt_kind=None,
                opener=None,
                vitals=[],
            ),
        ],
    )
    write_log(
        artifacts,
        STAMP_B,
        [
            profile_record(
                1,
                "Carla",
                status="sent",
                verdict="in_campania",
                scrolls=7,
                complete=True,
                opener="Ciao Carla",
                compatibility={
                    "source": "model",
                    "verdict": "unclear",
                    "evidence": ["Sparse prompts"],
                    "reason": "Not enough profile detail.",
                },
                vitals=_vitals(
                    Age="30",
                    Gender="Woman",
                    Height="tall",
                    Drinking="Yes",
                    Education="PhD",
                    Children="Don't have children",
                    Family_plans="Not sure yet",
                    Languages_Spoken="English, Italian, French",
                    Zodiac_Sign="Aquarius",
                    Location="napoli",
                ),
            ),
            profile_record(
                2,
                "alice",
                status="sent",
                verdict="in_campania",
                scrolls=12,
                complete=True,
                opener="Hi again",
                compatibility={
                    "source": "model",
                    "verdict": "compatible",
                    "evidence": ["Local"],
                    "reason": "Aligned enough.",
                },
                vitals=_vitals(
                    Gender="Man",
                    Height="160 cm",
                    Education="Some wizard school",
                    Location="Rome",
                ),
            ),
            profile_record(
                3,
                "Dino",
                status="sent",
                verdict="in_campania",
                scrolls=1,
                complete=True,
                opener="Hey Dino",
                compatibility={
                    "source": "hard_rule",
                    "verdict": "incompatible",
                    "evidence": ["Marijuana: Yes"],
                    "reason": "Hard rule rejected.",
                },
                vitals=_vitals(
                    Age="unknown",
                    Drinking="Occasionally",
                    Education="Some wizard school",
                ),
            ),
        ],
    )


class ProfileBrowserTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()
        _seed_artifacts(self.artifacts)
        self.scanner = StatsScanner(self.artifacts)
        self.browser = ProfileBrowser(self.scanner)

    def _identities(self, **kwargs):
        result = self.browser.list_profiles(now=NOW, **kwargs)
        return [
            (item["run_id"], item["sequence"]) for item in result["profiles"]
        ]

    def test_malformed_imported_records_are_skipped(self):
        mixed = Path(self.tmp.name) / "mixed"
        mixed.mkdir()
        (mixed / f"run-{STAMP_A}.jsonl").write_text(
            json.dumps(profile_record(1, "Valid", vitals=[]))
            + "\n"
            + "not json\n"
            + '{"record": "profile", "sequence": 2\n',
            encoding="utf-8",
        )
        report = importer.import_artifacts(mixed)
        self.assertEqual(report.runs_imported, 1)
        self.assertEqual(report.profiles_imported, 1)
        self.assertEqual(report.skipped, 2)
        listing = ProfileBrowser(StatsScanner(mixed)).list_profiles(
            now=NOW
        )
        self.assertEqual(listing["total"], 1)
        self.assertEqual(
            listing["profiles"][0]["profile_name"], "Valid"
        )

    def test_height_parser_supports_metric_and_imperial(self):
        self.assertEqual(parse_height_value("168 cm"), 168)
        self.assertEqual(parse_height_value("5'7\""), 170)
        self.assertEqual(parse_height_value("5 feet 4 inches"), 163)
        self.assertEqual(parse_height_value("5 ft 11 in"), 180)
        self.assertEqual(parse_height_value("70 inches"), 178)
        self.assertIsNone(parse_height_value("tall"))

    def test_height_band_filter_includes_imperial_heights(self):
        result = self.browser.list_profiles(
            now=NOW,
            vital_filter="Height",
            vital_value="170-174 cm",
        )
        self.assertEqual(
            [(item["run_id"], item["sequence"]) for item in result["profiles"]],
            [(RUN_A, 2)],
        )

    def test_empty_artifacts_and_index_reuse_until_revision_changes(self):
        empty_dir = Path(self.tmp.name) / "empty"
        empty_dir.mkdir()
        empty_browser = ProfileBrowser(StatsScanner(empty_dir))
        empty = empty_browser.list_profiles(now=NOW)
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["profiles"], [])
        self.assertEqual(empty["options"]["runs"], [])

        first_rows, first_revision, _ = self.browser._snapshot_rows(now=NOW)
        second_rows, second_revision, _ = self.browser._snapshot_rows(now=NOW)
        self.assertIs(first_rows, second_rows)
        self.assertEqual(first_revision, second_revision)

        write_log(
            self.artifacts,
            "20261224-130000-000000",
            [profile_record(1, "Ewa", vitals=[])],
        )
        third_rows, third_revision, _ = self.browser._snapshot_rows(now=NOW)
        self.assertIsNot(first_rows, third_rows)
        self.assertNotEqual(first_revision, third_revision)

    def test_summary_excludes_full_details_but_detail_includes_them(self):
        listing = self.browser.list_profiles(now=NOW)
        summary = listing["profiles"][0]
        self.assertNotIn("ranking", summary)
        self.assertNotIn("selected_prompt", summary)
        self.assertNotIn("opener", summary)
        self.assertNotIn("qualification", summary)

        detail = self.browser.get_profile(RUN_A, 1, now=NOW)
        self.assertEqual(detail["run"]["run_id"], RUN_A)
        self.assertEqual(detail["profile"]["profile_name"], "Alice")
        self.assertEqual(detail["profile"]["opener"], "Hi Alice")
        self.assertEqual(
            detail["profile"]["selected_prompt"]["topic"], "Prompt"
        )

    def test_profiles_include_photo_url_only_when_thumbnail_is_valid(self):
        _seed_photo_profiles(self.artifacts)
        listing = self.browser.list_profiles(now=NOW, run_id=RUN_C)
        by_sequence = {
            item["sequence"]: item for item in listing["profiles"]
        }
        expected_url = f"/api/runs/{RUN_C}/profiles/1/photo"
        self.assertEqual(by_sequence[1]["photo_url"], expected_url)
        self.assertIsNone(by_sequence[2]["photo_url"])
        self.assertIsNone(by_sequence[3]["photo_url"])

        redacted = self.browser.list_profiles(
            now=NOW, run_id=RUN_C, redact=True
        )
        self.assertTrue(
            all(item["photo_url"] is None for item in redacted["profiles"])
        )

        detail = self.browser.get_profile(RUN_C, 1, now=NOW)
        self.assertEqual(detail["profile"]["photo_url"], expected_url)
        self.assertNotIn("photo", detail["profile"])
        self.assertIsNone(
            self.browser.get_profile(RUN_C, 2, now=NOW)["profile"][
                "photo_url"
            ]
        )
        redacted_detail = self.browser.get_profile(
            RUN_C, 1, now=NOW, redact=True
        )
        self.assertIsNone(redacted_detail["profile"]["photo_url"])
        self.assertNotIn("photo", redacted_detail["profile"])

    def test_age_sort_numeric_unknown_and_missing_last(self):
        self.assertEqual(
            self._identities(sort="vital", vital="Age", direction="asc"),
            [
                (RUN_A, 2),
                (RUN_A, 1),
                (RUN_B, 1),
                (RUN_B, 3),
                (RUN_A, 3),
                (RUN_B, 2),
            ],
        )
        self.assertEqual(
            self._identities(sort="vital", vital="Age", direction="desc"),
            [
                (RUN_B, 1),
                (RUN_A, 1),
                (RUN_A, 2),
                (RUN_B, 3),
                (RUN_B, 2),
                (RUN_A, 3),
            ],
        )

    def test_height_numeric_sort_uses_imperial_and_keeps_missing_last(self):
        identities = self._identities(
            sort="vital", vital="Height", direction="asc"
        )
        self.assertEqual(
            identities,
            [
                (RUN_B, 2),  # 160 cm
                (RUN_A, 1),  # 168 cm
                (RUN_A, 2),  # 5'7" = 170 cm
                (RUN_B, 1),  # tall (unrecognized)
                (RUN_A, 3),  # missing
                (RUN_B, 3),  # missing? no vitals
            ],
        )

    def test_frequency_ordered_sort_with_unknown_before_missing(self):
        expected_asc = [
            (RUN_A, 2),  # No
            (RUN_A, 1),  # Sometimes
            (RUN_B, 1),  # Yes
            (RUN_B, 3),  # Occasionally (unknown)
            (RUN_A, 3),
            (RUN_B, 2),
        ]
        self.assertEqual(
            self._identities(sort="vital", vital="Drinking", direction="asc"),
            expected_asc,
        )
        # Unknown and missing stay at the end even when descending.
        self.assertEqual(
            self._identities(sort="vital", vital="Drinking", direction="desc"),
            [
                (RUN_B, 1),
                (RUN_A, 1),
                (RUN_A, 2),
                (RUN_B, 3),
                (RUN_B, 2),
                (RUN_A, 3),
            ],
        )

    def test_ordered_scales_education_children_family_plans(self):
        education = self._identities(
            sort="vital", vital="Education", direction="asc"
        )
        self.assertEqual(
            education[:3],
            [(RUN_A, 2), (RUN_A, 1), (RUN_B, 1)],
        )
        self.assertEqual(set(education[3:]), {(RUN_B, 2), (RUN_B, 3), (RUN_A, 3)})

        children = self._identities(
            sort="vital", vital="Children", direction="asc"
        )
        self.assertEqual(
            children[:3], [(RUN_A, 1), (RUN_B, 1), (RUN_A, 2)]
        )

        family = self._identities(
            sort="vital", vital="Family plans", direction="asc"
        )
        self.assertEqual(
            family[:3],
            [(RUN_A, 2), (RUN_B, 1), (RUN_A, 1)],
        )

    def test_languages_count_then_alphabetical_and_zodiac_order(self):
        languages = self._identities(
            sort="vital", vital="Languages Spoken", direction="asc"
        )
        self.assertEqual(
            languages[:3],
            [(RUN_A, 2), (RUN_A, 1), (RUN_B, 1)],
        )
        self.assertEqual(set(languages[3:]), {(RUN_A, 3), (RUN_B, 2), (RUN_B, 3)})

        zodiac = self._identities(
            sort="vital", vital="Zodiac Sign", direction="asc"
        )
        self.assertEqual(
            zodiac[:3],
            [(RUN_A, 1), (RUN_B, 1), (RUN_A, 2)],
        )

    def test_alphabetical_vital_grouping_and_aliases(self):
        locations = self._identities(
            sort="vital", vital="Lives in", direction="asc"
        )
        # Napoli and napoli group together before Rome.
        self.assertEqual(locations[:4], [(RUN_A, 1), (RUN_B, 1), (RUN_A, 2), (RUN_B, 2)])
        self.assertEqual(set(locations[4:]), {(RUN_A, 3), (RUN_B, 3)})

        # Aliased canonical labels resolve to the same vital.
        sexuality_alias = self.browser.list_profiles(
            sort="vital", vital="Sexual orientation", now=NOW
        )
        self.assertEqual(len(sexuality_alias["profiles"]), 6)

    def test_profile_field_sorts_and_directions(self):
        recent_desc = self._identities(sort="recent", direction="desc")
        self.assertEqual(
            recent_desc,
            [
                (RUN_B, 3),
                (RUN_B, 2),
                (RUN_B, 1),
                (RUN_A, 3),
                (RUN_A, 2),
                (RUN_A, 1),
            ],
        )
        recent_asc = self._identities(sort="recent", direction="asc")
        self.assertEqual(recent_asc[0], (RUN_A, 1))

        names_asc = self._identities(sort="name", direction="asc")
        self.assertEqual(
            names_asc[:4],
            [(RUN_A, 1), (RUN_B, 2), (RUN_A, 2), (RUN_B, 1)],
        )
        self.assertEqual(names_asc[-2:], [(RUN_B, 3), (RUN_A, 3)])

        status_asc = self._identities(sort="status", direction="asc")
        self.assertEqual(
            status_asc,
            [
                (RUN_A, 1),
                (RUN_B, 1),
                (RUN_B, 2),
                (RUN_B, 3),
                (RUN_A, 2),
                (RUN_A, 3),
            ],
        )

        extraction_asc = self._identities(
            sort="extraction", direction="asc"
        )
        self.assertEqual(
            extraction_asc,
            [
                (RUN_A, 3),
                (RUN_A, 2),
                (RUN_B, 3),
                (RUN_B, 1),
                (RUN_A, 1),
                (RUN_B, 2),
            ],
        )

        vitals_desc = self._identities(sort="vitals_count", direction="desc")
        self.assertEqual(vitals_desc[0], (RUN_B, 1))
        self.assertEqual(vitals_desc[1], (RUN_A, 2))
        self.assertEqual(vitals_desc[-1], (RUN_A, 3))

    def test_search_and_and_combined_filters(self):
        result = self.browser.list_profiles(q="ALI", now=NOW)
        self.assertEqual(
            sorted(
                (item["run_id"], item["sequence"])
                for item in result["profiles"]
            ),
            sorted([(RUN_A, 1), (RUN_B, 2)]),
        )

        result = self.browser.list_profiles(q="20261224", now=NOW)
        self.assertEqual(result["total"], 3)
        self.assertTrue(
            all(item["run_id"] == RUN_B for item in result["profiles"])
        )

        combined = self.browser.list_profiles(
            run_id=RUN_B,
            status="sent",
            gender="Woman",
            min_age=30,
            max_age=30,
            extraction="complete",
            verdict="in_campania",
            now=NOW,
        )
        self.assertEqual(
            [(item["run_id"], item["sequence"]) for item in combined["profiles"]],
            [(RUN_B, 1)],
        )

        incomplete = self.browser.list_profiles(
            run_id=RUN_A, extraction="incomplete", now=NOW
        )
        self.assertEqual(incomplete["total"], 2)

        result = self.browser.list_profiles(
            verdict="not_reached", now=NOW
        )
        self.assertEqual(
            [(item["run_id"], item["sequence"]) for item in result["profiles"]],
            [(RUN_A, 3)],
        )

    def test_location_and_hometown_read_canonicalization_and_filtering(self):
        alias_artifacts = Path(self.tmp.name) / "alias-artifacts"
        alias_artifacts.mkdir()
        stamp = "20261224-140000-000000"
        run_id = f"run-{stamp}"
        write_log(
            alias_artifacts,
            stamp,
            [
                profile_record(
                    1,
                    "Alias One",
                    vitals=_vitals(
                        Location="Naples",
                        Hometown="napoli",
                    ),
                ),
                profile_record(
                    2,
                    "Alias Two",
                    vitals=_vitals(
                        Location="Royal Naples",
                        Hometown="Naples italy",
                    ),
                ),
                profile_record(
                    3,
                    "Alias Three",
                    vitals=_vitals(
                        Location="Napoli",
                        Hometown="Napoli, Italy",
                    ),
                ),
                profile_record(
                    4,
                    "Other Place",
                    vitals=_vitals(
                        Location="Rome",
                        Hometown="Berlin",
                    ),
                ),
            ],
        )
        browser = ProfileBrowser(StatsScanner(alias_artifacts))
        listing = browser.list_profiles(
            vital_filter="Location",
            vital_value="Napoli",
            now=NOW,
        )
        self.assertEqual(listing["total"], 3)
        for item in listing["profiles"]:
            values = {
                vital["label"]: vital["value"] for vital in item["vitals"]
            }
            self.assertEqual(values["Location"], "Napoli")
            self.assertEqual(values["Hometown"], "Napoli")
        alias_listing = browser.list_profiles(
            vital_filter="Location",
            vital_value="Naples",
            now=NOW,
        )
        self.assertEqual(alias_listing["total"], 3)
        hometown_listing = browser.list_profiles(
            vital_filter="Hometown",
            vital_value="Royal Naples",
            now=NOW,
        )
        self.assertEqual(hometown_listing["total"], 3)
        hometown_listing = browser.list_profiles(
            vital_filter="Hometown",
            vital_value="Napoli",
            now=NOW,
        )
        self.assertEqual(hometown_listing["total"], 3)
        self.assertEqual(
            browser.list_profiles(
                sort="vital", vital="Location", direction="asc", now=NOW
            )["profiles"][-1]["profile_name"],
            "Other Place",
        )
        detail = browser.get_profile(run_id, 1, now=NOW)
        self.assertEqual(
            detail["profile"]["vitals"],
            [
                {"label": "Location", "value": "Napoli"},
                {"label": "Hometown", "value": "Napoli"},
            ],
        )

    def test_vital_value_filters_match_stats_buckets(self):
        def identities(**kwargs):
            return sorted(self._identities(**kwargs))

        self.assertEqual(
            identities(vital_filter="Location", vital_value="napoli"),
            sorted([(RUN_A, 1), (RUN_B, 1)]),
        )
        self.assertEqual(
            identities(vital_filter="Lives in", vital_value="Rome"),
            sorted([(RUN_A, 2), (RUN_B, 2)]),
        )
        self.assertEqual(
            identities(vital_filter="Gender", vital_value="woman"),
            sorted([(RUN_A, 1), (RUN_B, 1)]),
        )
        self.assertEqual(
            identities(vital_filter="Languages Spoken", vital_value="italian"),
            sorted([(RUN_A, 1), (RUN_B, 1)]),
        )
        self.assertEqual(
            identities(vital_filter="Age", vital_value="30-34"),
            sorted([(RUN_A, 1), (RUN_B, 1)]),
        )
        self.assertEqual(
            identities(vital_filter="Age", vital_value="unknown"),
            [(RUN_B, 3)],
        )
        self.assertEqual(
            identities(vital_filter="Height", vital_value="unknown"),
            [(RUN_B, 1)],
        )
        self.assertEqual(
            identities(vital_filter="Height", vital_value="160-164 cm"),
            [(RUN_B, 2)],
        )
        self.assertEqual(
            identities(vital_filter="Height", vital_value="170-174 cm"),
            [(RUN_A, 2)],
        )
        combined = self.browser.list_profiles(
            vital_filter="Gender",
            vital_value="Woman",
            status="sent",
            run_id=RUN_B,
            now=NOW,
        )
        self.assertEqual(
            [(item["run_id"], item["sequence"]) for item in combined["profiles"]],
            [(RUN_B, 1)],
        )
        self.assertEqual(
            self.browser.list_profiles(
                vital_filter="Drinking", vital_value="Occasionally", now=NOW
            )["total"],
            1,
        )

    def test_vital_filter_validation(self):
        with self.assertRaises(ValueError):
            self.browser.list_profiles(
                vital_filter="Drinking", now=NOW
            )
        with self.assertRaises(ValueError):
            self.browser.list_profiles(
                vital_value="Yes", now=NOW
            )
        with self.assertRaises(ValueError):
            self.browser.list_profiles(
                vital_filter="Not a vital", vital_value="Yes", now=NOW
            )

    def test_compatibility_summary_detail_and_redaction(self):
        listing = self.browser.list_profiles(now=NOW)
        by_identity = {
            (item["run_id"], item["sequence"]): item
            for item in listing["profiles"]
        }
        self.assertEqual(
            by_identity[(RUN_A, 1)]["compatibility_verdict"], "compatible"
        )
        self.assertEqual(
            by_identity[(RUN_A, 1)]["compatibility_source"], "model"
        )
        self.assertIsNone(by_identity[(RUN_A, 3)]["compatibility_verdict"])
        self.assertIsNone(by_identity[(RUN_A, 3)]["compatibility_source"])

        detail = self.browser.get_profile(RUN_A, 1, now=NOW)["profile"]
        self.assertEqual(
            detail["compatibility"],
            {
                "source": "model",
                "verdict": "compatible",
                "evidence": ["Secret shared detail"],
                "reason": "Private compatibility reason",
            },
        )
        legacy = self.browser.get_profile(RUN_A, 3, now=NOW)["profile"]
        self.assertIsNone(legacy["compatibility"])

        redacted = self.browser.get_profile(
            RUN_A, 1, now=NOW, redact=True
        )["profile"]
        self.assertEqual(
            redacted["compatibility"],
            {"source": "model", "verdict": "compatible"},
        )
        serialized = json.dumps(redacted, ensure_ascii=False)
        self.assertNotIn("Secret shared detail", serialized)
        self.assertNotIn("Private compatibility reason", serialized)

    def test_compatibility_filters_not_reached_and_cursor(self):
        def identities(**kwargs):
            result = self.browser.list_profiles(now=NOW, **kwargs)
            return [
                (item["run_id"], item["sequence"])
                for item in result["profiles"]
            ]

        self.assertEqual(
            identities(compatibility_verdict="compatible"),
            [(RUN_B, 2), (RUN_A, 1)],
        )
        self.assertEqual(
            identities(compatibility_source="hard_rule"),
            [(RUN_B, 3), (RUN_A, 2)],
        )
        self.assertEqual(
            identities(
                compatibility_verdict="incompatible",
                compatibility_source="hard_rule",
                status="skipped",
            ),
            [(RUN_A, 2)],
        )
        self.assertEqual(
            identities(compatibility_verdict="not_reached"), [(RUN_A, 3)]
        )
        self.assertEqual(
            identities(compatibility_source="not_reached"), [(RUN_A, 3)]
        )
        self.assertEqual(
            identities(
                run_id=RUN_B, compatibility_verdict="unclear"
            ),
            [(RUN_B, 1)],
        )
        self.assertEqual(
            identities(compatibility_verdict="COMPATIBLE"),
            [(RUN_B, 2), (RUN_A, 1)],
        )

        first = self.browser.list_profiles(
            compatibility_verdict="compatible", limit=1, now=NOW
        )
        second = self.browser.list_profiles(
            compatibility_verdict="compatible",
            limit=1,
            cursor=first["next_cursor"],
            now=NOW,
        )
        seen = [
            (item["run_id"], item["sequence"])
            for item in first["profiles"] + second["profiles"]
        ]
        self.assertEqual(seen, [(RUN_B, 2), (RUN_A, 1)])
        with self.assertRaises(ValueError):
            self.browser.list_profiles(
                compatibility_verdict="unclear",
                cursor=first["next_cursor"],
                now=NOW,
            )

    def test_options_are_derived_from_data(self):
        options = self.browser.list_profiles(now=NOW)["options"]
        self.assertEqual(
            [run["run_id"] for run in options["runs"]], [RUN_B, RUN_A]
        )
        self.assertEqual(
            options["statuses"], ["sent", "skipped", "unknown_screen"]
        )
        self.assertEqual(
            options["verdicts"],
            ["in_campania", "not_campania", "not_reached"],
        )
        self.assertEqual(options["genders"], ["Man", "Woman"])
        self.assertEqual(
            options["compatibility_verdicts"],
            ["compatible", "incompatible", "not_reached", "unclear"],
        )
        self.assertEqual(
            options["compatibility_sources"],
            ["hard_rule", "model", "not_reached"],
        )

    def test_cursor_pagination_without_duplicates_during_live_arrival(self):
        first = self.browser.list_profiles(
            sort="recent", direction="desc", limit=2, now=NOW
        )
        self.assertEqual(first["total"], 6)
        self.assertEqual(len(first["profiles"]), 2)
        self.assertIsNotNone(first["next_cursor"])

        db_fixtures.seed_records(
            self.artifacts,
            STAMP_B,
            [profile_record(4, "Ewa", vitals=[])],
        )

        seen = [
            (item["run_id"], item["sequence"]) for item in first["profiles"]
        ]
        cursor = first["next_cursor"]
        while cursor:
            page = self.browser.list_profiles(
                sort="recent",
                direction="desc",
                limit=2,
                cursor=cursor,
                now=NOW,
            )
            seen.extend(
                (item["run_id"], item["sequence"]) for item in page["profiles"]
            )
            cursor = page["next_cursor"]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(
            seen,
            [
                (RUN_B, 3),
                (RUN_B, 2),
                (RUN_B, 1),
                (RUN_A, 3),
                (RUN_A, 2),
                (RUN_A, 1),
            ],
        )

    def test_redaction_masks_before_search_sort_and_limit(self):
        redacted = self.browser.list_profiles(redact=True, now=NOW)
        self.assertEqual(redacted["total"], 6)
        self.assertNotIn("Alice", json.dumps(redacted))
        self.assertNotIn("Ciao", json.dumps(redacted))
        self.assertTrue(
            all(
                item["profile_name"].startswith("Profile ")
                for item in redacted["profiles"]
            )
        )

        search_real = self.browser.list_profiles(q="Alice", redact=True, now=NOW)
        self.assertEqual(search_real["total"], 0)
        search_masked = self.browser.list_profiles(
            q="Profile 2", redact=True, now=NOW
        )
        self.assertGreaterEqual(search_masked["total"], 1)

        sorted_redacted = self.browser.list_profiles(
            sort="name", direction="asc", redact=True, now=NOW
        )
        names = [item["profile_name"] for item in sorted_redacted["profiles"]]
        self.assertEqual(names, sorted(names, key=str.casefold))

        detail = self.browser.get_profile(RUN_A, 1, redact=True, now=NOW)
        self.assertEqual(detail["profile"]["profile_name"], "Profile 1")
        self.assertIsNone(detail["profile"]["opener"])
        self.assertEqual(detail["profile"]["selected_prompt"]["topic"], "Prompt")
        self.assertNotIn("Hi Alice", json.dumps(detail))

    def test_invalid_sort_vital_direction_extraction_cursor_and_range(self):
        with self.assertRaises(ValueError):
            self.browser.list_profiles(sort="bogus", now=NOW)
        with self.assertRaises(ValueError):
            self.browser.list_profiles(sort="vital", now=NOW)
        with self.assertRaises(ValueError):
            self.browser.list_profiles(
                sort="vital", vital="Not a vital", now=NOW
            )
        with self.assertRaises(ValueError):
            self.browser.list_profiles(direction="sideways", now=NOW)
        with self.assertRaises(ValueError):
            self.browser.list_profiles(extraction="maybe", now=NOW)
        with self.assertRaises(ValueError):
            self.browser.list_profiles(min_age=40, max_age=20, now=NOW)
        with self.assertRaises(ValueError):
            self.browser.list_profiles(cursor="not-a-cursor", now=NOW)
        first = self.browser.list_profiles(limit=1, now=NOW)
        with self.assertRaises(ValueError):
            self.browser.list_profiles(
                q="different", cursor=first["next_cursor"], now=NOW
            )


@unittest.skipUnless(HAVE_WEB_EXTRA, "web extra not installed")
class ProfilesApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.dist = self.root / "dist"
        self.dist.mkdir()
        (self.dist / "index.html").write_text("dashboard", encoding="utf-8")
        _seed_artifacts(self.artifacts)
        self.app = create_app(
            artifacts_dir=self.artifacts,
            dist_dir=self.dist,
            auth_config=DashboardAuthConfig(
                password="test-password", secret="test-secret"
            ),
        )
        self.client = TestClient(self.app, base_url="https://testserver")
        login = self.client.post(
            "/api/login", json={"password": "test-password"}
        )
        self.assertEqual(login.status_code, 200)

    def test_profiles_list_endpoint_filters_and_options(self):
        response = self.client.get("/api/profiles")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total"], 6)
        self.assertEqual(data["limit"], 50)
        self.assertIsNone(data["next_cursor"])
        self.assertTrue(data["revision"])
        self.assertEqual(data["options"]["genders"], ["Man", "Woman"])
        self.assertEqual(
            data["options"]["compatibility_verdicts"],
            ["compatible", "incompatible", "not_reached", "unclear"],
        )
        self.assertEqual(
            data["options"]["compatibility_sources"],
            ["hard_rule", "model", "not_reached"],
        )
        self.assertEqual(len(data["profiles"]), 6)
        by_sequence = {
            item["sequence"]: item for item in data["profiles"]
            if item["run_id"] == RUN_A
        }
        self.assertEqual(
            by_sequence[1]["compatibility_verdict"], "compatible"
        )
        self.assertEqual(by_sequence[1]["compatibility_source"], "model")
        self.assertIsNone(by_sequence[3]["compatibility_verdict"])
        self.assertIsNone(by_sequence[3]["compatibility_source"])

        filtered = self.client.get(
            "/api/profiles",
            params={
                "run_id": RUN_B,
                "status": "sent",
                "gender": "Woman",
                "min_age": 30,
                "max_age": 30,
                "extraction": "complete",
                "verdict": "in_campania",
                "q": "carl",
                "sort": "vital",
                "vital": "Age",
                "dir": "desc",
            },
        )
        self.assertEqual(filtered.status_code, 200)
        body = filtered.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["profiles"][0]["sequence"], 1)
        self.assertEqual(body["profiles"][0]["profile_name"], "Carla")

        bad = self.client.get("/api/profiles?sort=nope")
        self.assertEqual(bad.status_code, 400)
        bad_vital = self.client.get("/api/profiles?sort=vital&vital=nope")
        self.assertEqual(bad_vital.status_code, 400)
        bad_cursor = self.client.get("/api/profiles?cursor=garbage")
        self.assertEqual(bad_cursor.status_code, 400)

    def test_profiles_compatibility_filters_and_redaction(self):
        compatible = self.client.get(
            "/api/profiles",
            params={"compatibility_verdict": "compatible"},
        )
        self.assertEqual(compatible.status_code, 200)
        self.assertEqual(
            {
                (item["run_id"], item["sequence"])
                for item in compatible.json()["profiles"]
            },
            {(RUN_A, 1), (RUN_B, 2)},
        )

        hard_rule = self.client.get(
            "/api/profiles",
            params={
                "compatibility_source": "hard_rule",
                "status": "skipped",
            },
        )
        self.assertEqual(hard_rule.status_code, 200)
        self.assertEqual(hard_rule.json()["total"], 1)
        self.assertEqual(hard_rule.json()["profiles"][0]["sequence"], 2)

        legacy = self.client.get(
            "/api/profiles",
            params={"compatibility_verdict": "not_reached"},
        )
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.json()["total"], 1)
        self.assertEqual(legacy.json()["profiles"][0]["sequence"], 3)

        detail = self.client.get(f"/api/profiles/{RUN_A}/1").json()
        self.assertEqual(
            detail["profile"]["compatibility"],
            {
                "source": "model",
                "verdict": "compatible",
                "evidence": ["Secret shared detail"],
                "reason": "Private compatibility reason",
            },
        )
        legacy_detail = self.client.get(f"/api/profiles/{RUN_A}/3").json()
        self.assertIsNone(legacy_detail["profile"]["compatibility"])

        redacted = self.client.get(
            f"/api/profiles/{RUN_A}/1", params={"redact": "true"}
        ).json()
        self.assertEqual(
            redacted["profile"]["compatibility"],
            {"source": "model", "verdict": "compatible"},
        )
        serialized = json.dumps(redacted)
        self.assertNotIn("Secret shared detail", serialized)
        self.assertNotIn("Private compatibility reason", serialized)

    def test_profiles_list_vital_value_filter(self):
        response = self.client.get(
            "/api/profiles",
            params={"vital_filter": "Drinking", "vital_value": "Sometimes"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["profiles"][0]["run_id"], RUN_A)
        self.assertEqual(body["profiles"][0]["sequence"], 1)

        alias = self.client.get(
            "/api/profiles",
            params={
                "vital_filter": "Languages Spoken",
                "vital_value": "italian",
                "status": "sent",
            },
        )
        self.assertEqual(alias.status_code, 200)
        self.assertEqual(alias.json()["total"], 2)

        missing_value = self.client.get(
            "/api/profiles", params={"vital_filter": "Drinking"}
        )
        self.assertEqual(missing_value.status_code, 400)
        invalid_label = self.client.get(
            "/api/profiles",
            params={"vital_filter": "Not a vital", "vital_value": "Yes"},
        )
        self.assertEqual(invalid_label.status_code, 400)

    def test_profiles_pagination_and_limit_clamp(self):
        first = self.client.get("/api/profiles?limit=2").json()
        self.assertEqual(len(first["profiles"]), 2)
        self.assertEqual(first["limit"], 2)
        self.assertIsNotNone(first["next_cursor"])
        second = self.client.get(
            "/api/profiles", params={"limit": 2, "cursor": first["next_cursor"]}
        ).json()
        seen = {
            (item["run_id"], item["sequence"])
            for item in first["profiles"] + second["profiles"]
        }
        self.assertEqual(len(seen), 4)

        clamped_low = self.client.get("/api/profiles?limit=0").json()
        self.assertEqual(clamped_low["limit"], 1)
        clamped_high = self.client.get("/api/profiles?limit=500").json()
        self.assertEqual(clamped_high["limit"], 100)

    def test_profile_detail_and_redaction_endpoints(self):
        response = self.client.get(f"/api/profiles/{RUN_A}/1")
        self.assertEqual(response.status_code, 200)
        detail = response.json()
        self.assertEqual(detail["run"]["run_id"], RUN_A)
        self.assertEqual(detail["profile"]["profile_name"], "Alice")
        self.assertEqual(detail["profile"]["opener"], "Hi Alice")

        missing = self.client.get(f"/api/profiles/{RUN_A}/99")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["detail"], "Profile not found")

        redacted_list = self.client.get("/api/profiles?redact=true").json()
        self.assertEqual(redacted_list["total"], 6)
        self.assertNotIn("Alice", json.dumps(redacted_list))
        names = {item["sequence"] for item in redacted_list["profiles"]}
        self.assertTrue(names)
        self.assertTrue(
            all(
                item["profile_name"].startswith("Profile ")
                for item in redacted_list["profiles"]
            )
        )

        redacted_detail = self.client.get(
            f"/api/profiles/{RUN_A}/1?redact=true"
        ).json()
        self.assertEqual(redacted_detail["profile"]["profile_name"], "Profile 1")
        self.assertIsNone(redacted_detail["profile"]["opener"])
        self.assertNotIn("Hi Alice", json.dumps(redacted_detail))

        hidden = self.client.get("/api/profiles?redact=true&q=Alice").json()
        self.assertEqual(hidden["total"], 0)

    def test_existing_run_endpoints_still_work(self):
        run = self.client.get(f"/api/runs/{RUN_A}")
        self.assertEqual(run.status_code, 200)
        self.assertIn("profiles", run.json())
        redacted = self.client.get(f"/api/runs/{RUN_A}?redact=true").json()
        self.assertEqual(redacted["profiles"][0]["profile_name"], "Profile 1")
        self.assertIsNone(redacted["profiles"][0]["opener"])

    def test_profiles_photo_urls_and_redaction(self):
        _seed_photo_profiles(self.artifacts)
        response = self.client.get("/api/profiles", params={"run_id": RUN_C})
        self.assertEqual(response.status_code, 200)
        by_sequence = {
            item["sequence"]: item for item in response.json()["profiles"]
        }
        expected_url = f"/api/runs/{RUN_C}/profiles/1/photo"
        self.assertEqual(by_sequence[1]["photo_url"], expected_url)
        self.assertIsNone(by_sequence[2]["photo_url"])
        self.assertIsNone(by_sequence[3]["photo_url"])

        image = self.client.get(expected_url)
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.content, b"\x89PNG\r\n\x1a\nphoto")

        detail = self.client.get(f"/api/profiles/{RUN_C}/1")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["profile"]["photo_url"], expected_url)
        self.assertNotIn("photo", detail.json()["profile"])

        redacted_list = self.client.get(
            "/api/profiles", params={"run_id": RUN_C, "redact": "true"}
        ).json()
        self.assertTrue(
            all(
                item["photo_url"] is None
                for item in redacted_list["profiles"]
            )
        )
        redacted_detail = self.client.get(
            f"/api/profiles/{RUN_C}/1", params={"redact": "true"}
        ).json()
        self.assertIsNone(redacted_detail["profile"]["photo_url"])
        self.assertNotIn("photo", redacted_detail["profile"])
        self.assertNotIn(expected_url, json.dumps(redacted_detail))


if __name__ == "__main__":
    unittest.main()
