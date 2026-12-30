from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from hinge_auto import db as db_mod
from hinge_auto import importer, stats, storage
from hinge_auto.profile_browser import ProfileBrowser
from tests import db_fixtures


NOW = datetime(2026, 12, 24, 12, 20, 0)


def profile_record(
    sequence: int,
    name: str,
    *,
    status: str = "sent",
    verdict: str | None = "in_campania",
    prompt_kind: str | None = "text",
    scrolls: int = 10,
    complete: bool = True,
    opener: str | None = "Ciao!",
    vitals: list[dict[str, str]] | None = None,
    compatibility: dict | None = None,
) -> dict:
    qualification = None
    if verdict is not None:
        qualification = {
            "source": "deterministic",
            "verdict": verdict,
            "cues": [f"Location: {verdict}"],
            "evidence": [],
            "reason": "test fixture",
        }
    selected_prompt = None
    if prompt_kind == "text":
        selected_prompt = {
            "kind": "text",
            "topic": "Prompt",
            "answer": "Answer",
            "options": [],
        }
    elif prompt_kind == "photo":
        selected_prompt = {
            "kind": "photo",
            "topic": "Photo",
            "photo_description": "A photo",
        }
    record = {
        "record": "profile",
        "sequence": sequence,
        "profile_name": name,
        "vitals": vitals
        if vitals is not None
        else [
            {"label": "Age", "value": "30"},
            {"label": "Location", "value": "Napoli"},
        ],
        "extraction": {"complete": complete, "scrolls": scrolls},
        "qualification": qualification,
        "ranking": {"order": [], "reason": "fixture"},
        "selected_prompt": selected_prompt,
        "opener": opener,
        "status": status,
    }
    if compatibility is not None:
        record["compatibility"] = compatibility
    return record


def run_record(
    *,
    profiles_seen: int,
    qualified: int,
    skipped: int,
    likes_sent: int,
    stop_reason: str,
    stop_ts: str | None = None,
) -> dict:
    screenshot_path = None
    if stop_ts is not None:
        screenshot_path = f"artifacts/stop-{stop_reason}-{stop_ts}.png"
    return {
        "record": "run",
        "profiles_seen": profiles_seen,
        "qualified": qualified,
        "skipped": skipped,
        "likes_sent": likes_sent,
        "stop_reason": stop_reason,
        "screenshot_path": screenshot_path,
        "log_path": "artifacts/run-fixture.jsonl",
    }


def rose_record(
    name: str = "Ilaria",
    *,
    card_index: int = 1,
    status: str = "sent",
    opener: str | None = "Ciao!",
) -> dict:
    return {
        "record": "rose",
        "sequence": 1,
        "profile_name": name,
        "card_index": card_index,
        "status": status,
        "extraction": {"complete": True, "scrolls": 3},
        "vitals": [{"label": "Lives in", "value": "Napoli"}],
        "prompts": [
            {
                "kind": "text",
                "topic": "First round is on me if",
                "answer": "Fingi di farmi una proposta.",
            }
        ],
        "qualification": {
            "source": "deterministic",
            "verdict": "in_campania",
            "cues": ["Lives in: Napoli"],
            "evidence": [],
            "reason": "fixture",
        },
        "selection": {
            "selected_id": "c2",
            "order": ["c2", "c1"],
            "evidence": ["Shared humor"],
            "reason": "Most compatible.",
            "candidate_count": 2,
        },
        "ranking": {
            "order": [
                {
                    "id": "p1",
                    "kind": "text",
                    "topic": "First round is on me if",
                    "answer": "Fingi di farmi una proposta.",
                }
            ],
            "reason": "fixture",
        },
        "selected_prompt": {
            "kind": "text",
            "topic": "First round is on me if",
            "answer": "Fingi di farmi una proposta.",
            "options": [],
        },
        "opener": opener,
    }


def write_legacy_log(
    directory: Path, stamp: str, records: list[dict | str]
) -> Path:
    path = directory / f"run-{stamp}.jsonl"
    lines = [
        record if isinstance(record, str) else json.dumps(record, ensure_ascii=False)
        for record in records
    ]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return path


def write_log(directory: Path, stamp: str, records: list[dict | str]) -> Path:
    """Write a legacy JSONL fixture and import it into the artifact DB."""
    path = write_legacy_log(directory, stamp, records)
    importer.import_artifacts(directory)
    return path


class StatsScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()

    def test_skips_malformed_partial_and_unrelated_files(self):
        write_log(
            self.artifacts,
            "20261223-120000-000001",
            [
                profile_record(1, "Sofia"),
                "not json",
                '{"record": "profile", "sequence": 2',
                "[1, 2, 3]",
                {"record": "other", "value": "ignored"},
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261223-120100-000000",
                ),
            ],
        )
        (self.artifacts / "notes.txt").write_text("unrelated", encoding="utf-8")
        (self.artifacts / "run-directory.jsonl").mkdir()
        scanner = stats.StatsScanner(self.artifacts)

        runs = scanner.scan(now=NOW)

        self.assertEqual(len(runs), 1)
        self.assertEqual(len(runs[0]["profiles"]), 1)
        self.assertEqual(runs[0]["profiles"][0]["profile_name"], "Sofia")

    def test_missing_directory_returns_empty_stats(self):
        scanner = stats.StatsScanner(Path(self.tmp.name) / "missing")
        self.assertEqual(scanner.scan(now=NOW), [])
        result = scanner.get_stats(now=NOW)
        self.assertEqual(result["totals"]["runs"], 0)
        self.assertEqual(result["totals"]["likes_sent"], 0)
        self.assertEqual(result["breakdowns"]["profile_statuses"], {})
        self.assertIsNone(result["extraction"]["average_scrolls"])
        self.assertEqual(result["runs"], [])
        self.assertFalse(result["vitals"]["available"])
        self.assertEqual(result["vitals"]["distributions"], {})
        self.assertEqual(
            result["vitals"]["coverage"]["Age"],
            {"count": 0, "total": 0, "rate": 0.0},
        )

    def test_unreadable_path_parse_failure_is_skipped(self):
        write_legacy_log(
            self.artifacts, "20261223-120000-000001", ["not json"]
        )
        importer.import_artifacts(self.artifacts)
        self.assertEqual(
            stats.StatsScanner(self.artifacts).scan(now=NOW), []
        )

    def test_completed_run_metadata_and_profile_order(self):
        write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                profile_record(2, "Second"),
                profile_record(1, "First"),
                run_record(
                    profiles_seen=2,
                    qualified=2,
                    skipped=0,
                    likes_sent=2,
                    stop_reason="limit_reached",
                    stop_ts="20261223-120130-500000",
                ),
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)

        run = scanner.scan(now=NOW)[0]

        self.assertEqual(run["run_id"], "run-20261223-120000-000000")
        self.assertEqual(run["state"], "completed")
        self.assertEqual(run["start_time"], "2026-12-23T12:00:00")
        self.assertEqual(run["stop_time"], "2026-12-23T12:01:30.500000")
        self.assertEqual(run["duration_seconds"], 90.5)
        self.assertEqual(run["stop_reason"], "limit_reached")
        self.assertEqual(
            [p["profile_name"] for p in run["profiles"]], ["First", "Second"]
        )
        self.assertEqual(run["summary"]["likes_sent"], 2)
        self.assertEqual(run["profile_counts"]["likes_sent"], 2)
        self.assertFalse(run["summary_mismatch"])

    def test_existing_imperial_heights_are_normalized_for_display(self) -> None:
        write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                profile_record(
                    1,
                    "Fabrizia",
                    vitals=[
                        {"label": "Height", "value": "5 feet 4 inches"},
                        {"label": "Height", "value": "tall"},
                    ],
                )
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)

        run = scanner.scan(now=NOW)[0]

        self.assertEqual(
            run["profiles"][0]["vitals"],
            [
                {"label": "Height", "value": "163 cm"},
                {"label": "Height", "value": "tall"},
            ],
        )

    def test_location_and_hometown_read_canonicalization_preserves_raw_db(self):
        write_log(
            self.artifacts,
            "20261224-150000-000000",
            [
                profile_record(
                    1,
                    "Canonical Display",
                    vitals=[
                        {"label": "Location", "value": "Naples"},
                        {"label": "Hometown", "value": "Royal Naples"},
                    ],
                )
            ],
        )
        conn = db_mod.open_database(
            db_mod.resolve_db_path(self.artifacts), create=False, readonly=True
        )
        assert conn is not None
        try:
            raw = json.loads(
                conn.execute(
                    "SELECT vitals_json FROM profiles WHERE sequence = 1"
                ).fetchone()[0]
            )
        finally:
            conn.close()
        self.assertEqual(
            [vital["value"] for vital in raw], ["Naples", "Royal Naples"]
        )
        run = stats.StatsScanner(self.artifacts).scan(now=NOW)[0]
        self.assertEqual(
            run["profiles"][0]["vitals"],
            [
                {"label": "Location", "value": "Napoli"},
                {"label": "Hometown", "value": "Napoli"},
            ],
        )

    def test_in_progress_run_uses_now_for_elapsed_duration(self):
        write_log(
            self.artifacts,
            "20261224-120000-000000",
            [profile_record(1, "Live")],
        )
        scanner = stats.StatsScanner(self.artifacts)
        now = datetime(2026, 12, 24, 12, 2, 0)

        run = scanner.scan(now=now)[0]

        self.assertEqual(run["state"], "in_progress")
        self.assertIsNone(run["stop_time"])
        self.assertIsNone(run["stop_reason"])
        self.assertIsNone(run["summary"])
        self.assertEqual(run["duration_seconds"], 120.0)

    def test_summary_mismatch_reports_both_sources(self):
        write_log(
            self.artifacts,
            "20261224-114026-000000",
            [
                profile_record(1, "Acre"),
                run_record(
                    profiles_seen=0,
                    qualified=0,
                    skipped=0,
                    likes_sent=0,
                    stop_reason="unknown_screen",
                    stop_ts="20261224-114101-000000",
                ),
            ],
        )

        run = stats.StatsScanner(self.artifacts).scan(now=NOW)[0]

        self.assertTrue(run["summary_mismatch"])
        self.assertEqual(run["summary"]["profiles_seen"], 0)
        self.assertEqual(run["profile_counts"]["profiles_seen"], 1)

    def test_ranking_preserves_candidate_answers_and_enriches_selected_legacy_entry(self):
        record = profile_record(1, "Sofia")
        record["selected_prompt"] = {
            "kind": "text",
            "topic": "Selected prompt",
            "answer": "Selected answer",
            "options": [],
        }
        record["ranking"] = {
            "order": [
                {"id": "p1", "kind": "text", "topic": "Selected prompt"},
                {
                    "id": "p2",
                    "kind": "text",
                    "topic": "Other prompt",
                    "answer": "Other answer",
                },
                {
                    "id": "p3",
                    "kind": "option",
                    "topic": "Option prompt",
                    "options": ["Choice A", "Choice B"],
                },
            ],
            "reason": "Ranked.",
        }
        write_log(self.artifacts, "20261224-120000-000000", [record])

        profile = stats.StatsScanner(self.artifacts).scan(now=NOW)[0]["profiles"][0]
        order = profile["ranking"]["order"]

        self.assertEqual(order[0]["answer"], "Selected answer")
        self.assertEqual(order[1]["answer"], "Other answer")
        self.assertEqual(order[2]["options"], ["Choice A", "Choice B"])

    def test_profile_prompts_are_preserved_and_legacy_records_default_empty(self):
        record = profile_record(
            1,
            "Sofia",
            status="skipped",
            prompt_kind=None,
            opener=None,
            compatibility={
                "source": "model",
                "verdict": "incompatible",
                "evidence": ["Mismatch"],
                "reason": "Not a fit.",
            },
        )
        record["ranking"] = None
        record["selected_prompt"] = None
        record["prompts"] = [
            {
                "kind": "text",
                "topic": "Weekend plans",
                "answer": "Hiking and coffee.",
            },
            {
                "kind": "option",
                "topic": "Pick one",
                "options": ["A", "B"],
            },
            {"kind": "photo", "topic": "Sunset"},
        ]
        legacy = profile_record(2, "Legacy")
        write_log(
            self.artifacts,
            "20261224-120000-000000",
            [record, legacy],
        )

        profiles = stats.StatsScanner(self.artifacts).scan(now=NOW)[0]["profiles"]

        self.assertEqual(profiles[0]["prompts"], record["prompts"])
        self.assertIsNone(profiles[0]["ranking"])
        self.assertIsNone(profiles[0]["selected_prompt"])
        self.assertEqual(profiles[1]["prompts"], [])

    def test_duplicate_ranking_and_prompt_entries_are_collapsed(self):
        record = profile_record(1, "Raffaella", prompt_kind=None)
        repeated_prompts = [
            {
                "kind": "text",
                "topic": "My simple pleasures.",
                "answer": "Mangiare, Mare, Tramonto, Famiglia",
            },
        ]
        record["prompts"] = repeated_prompts * 3
        record["selected_prompt"] = repeated_prompts[0]
        record["ranking"] = {
            "order": [
                {"id": f"p{index}", **repeated_prompts[0]}
                for index in range(1, 10)
            ],
            "reason": "Repeated prompt cards.",
        }
        write_log(self.artifacts, "20261224-120000-000000", [record])

        profile = stats.StatsScanner(self.artifacts).scan(now=NOW)[0]["profiles"][0]

        self.assertEqual(len(profile["prompts"]), 1)
        self.assertEqual(len(profile["ranking"]["order"]), 1)
        self.assertEqual(
            profile["ranking"]["order"][0]["topic"], "My simple pleasures."
        )

    def test_aggregate_metrics_and_breakdowns(self):
        write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                profile_record(
                    1,
                    "Sofia",
                    status="sent",
                    verdict="in_campania",
                    prompt_kind="text",
                    scrolls=10,
                    complete=True,
                ),
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261223-120100-000000",
                ),
            ],
        )
        write_log(
            self.artifacts,
            "20261224-120000-000000",
            [
                profile_record(
                    1,
                    "Anna",
                    status="sent",
                    verdict="in_campania",
                    prompt_kind="photo",
                    scrolls=20,
                    complete=False,
                ),
                profile_record(
                    2,
                    "Bea",
                    status="skipped",
                    verdict="not_campania",
                    prompt_kind=None,
                    scrolls=0,
                    complete=True,
                    opener=None,
                ),
                run_record(
                    profiles_seen=2,
                    qualified=1,
                    skipped=1,
                    likes_sent=1,
                    stop_reason="limit_reached",
                    stop_ts="20261224-120500-000000",
                ),
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)

        result = scanner.get_stats(now=NOW)

        totals = result["totals"]
        self.assertEqual(totals["runs"], 2)
        self.assertEqual(totals["completed_runs"], 2)
        self.assertEqual(totals["in_progress_runs"], 0)
        self.assertEqual(totals["profiles_seen"], 3)
        self.assertEqual(totals["likes_sent"], 2)
        self.assertEqual(totals["qualified"], 2)
        self.assertEqual(totals["skipped"], 1)
        self.assertEqual(totals["summary_likes_sent"], 2)
        self.assertEqual(totals["summary_profiles_seen"], 3)
        self.assertEqual(
            result["breakdowns"]["stop_reasons"],
            {"limit_reached": 1, "max_likes_reached": 1},
        )
        self.assertEqual(
            result["breakdowns"]["profile_statuses"], {"sent": 2, "skipped": 1}
        )
        self.assertEqual(
            result["breakdowns"]["qualification_verdicts"],
            {"in_campania": 2, "not_campania": 1},
        )
        self.assertEqual(
            result["breakdowns"]["prompt_kinds"], {"none": 1, "photo": 1, "text": 1}
        )
        self.assertEqual(result["extraction"]["complete"], 2)
        self.assertEqual(result["extraction"]["incomplete"], 1)
        self.assertAlmostEqual(result["extraction"]["complete_rate"], 2 / 3)
        self.assertAlmostEqual(result["extraction"]["average_scrolls"], 10.0)
        self.assertEqual(len(result["runs"]), 2)
        self.assertNotIn("profiles", result["runs"][0])
        vitals = result["vitals"]
        self.assertEqual(vitals["profile_count"], 3)
        age_buckets = {
            bucket["value"]: bucket
            for bucket in vitals["distributions"]["Age"]["buckets"]
        }
        self.assertEqual(age_buckets["30-34"]["seen"], 3)
        self.assertEqual(
            age_buckets["30-34"],
            {"value": "30-34", "seen": 3, "qualified": 2, "sent": 2},
        )
        self.assertEqual(vitals["coverage"]["Age"]["count"], 3)
        self.assertEqual(len(vitals["drift"]), 2)
        self.assertFalse(vitals["redaction"]["redacted"])

    def test_stats_vitals_tolerate_profiles_without_vitals(self):
        write_log(
            self.artifacts,
            "20261224-120000-000000",
            [profile_record(1, "NoVitals", vitals=[])],
        )
        scanner = stats.StatsScanner(self.artifacts)

        result = scanner.get_stats(now=NOW)

        self.assertTrue(result["vitals"]["available"])
        self.assertEqual(result["vitals"]["profile_count"], 1)
        self.assertEqual(result["vitals"]["distributions"], {})
        self.assertEqual(result["vitals"]["coverage"]["Age"]["count"], 0)
        self.assertEqual(
            result["vitals"]["quality"]["completeness"],
            [{"vitals_count": 0, "profiles": 1}],
        )

    def test_stats_vitals_support_sender_comparisons(self):
        from hinge_auto.vitals import SenderContext

        write_log(
            self.artifacts,
            "20261224-120000-000000",
            [
                profile_record(
                    1,
                    "Sofia",
                    vitals=[
                        {"label": "Age", "value": "30"},
                        {"label": "Languages Spoken", "value": "English, Italian"},
                        {"label": "Dating intentions", "value": "Long-term relationship"},
                    ],
                )
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)

        result = scanner.get_stats(
            now=NOW,
            sender=SenderContext(
                age=32,
                languages=("English", "Italian"),
                looking_for="Long-term relationship",
            ),
        )

        sender = result["vitals"]["sender"]
        self.assertTrue(sender["available"])
        self.assertEqual(sender["shared_languages"]["matched_profiles"], 1)
        self.assertEqual(sender["intent_overlap"]["matched_profiles"], 1)
        self.assertEqual(
            sender["age_gap"]["buckets"][0]["value"], "1-2 years younger"
        )


class StatsCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()

    def test_revision_changes_on_add_update_and_delete(self):
        write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                profile_record(1, "First"),
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261223-120100-000000",
                ),
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)

        runs, first_revision = scanner.snapshot(now=NOW)
        self.assertEqual(len(runs), 1)
        self.assertEqual(len(runs[0]["profiles"]), 1)

        again, second_revision = scanner.snapshot(now=NOW)
        self.assertEqual(second_revision, first_revision)

        db_fixtures.seed_records(
            self.artifacts,
            "20261223-120000-000000",
            [profile_record(2, "Appended")],
        )
        runs, third_revision = scanner.snapshot(now=NOW)
        self.assertNotEqual(third_revision, first_revision)
        self.assertEqual(len(runs), 1)
        self.assertEqual(len(runs[0]["profiles"]), 2)

        db_fixtures.seed_records(
            self.artifacts,
            "20261224-120000-000000",
            [profile_record(1, "New")],
        )
        runs, fourth_revision = scanner.snapshot(now=NOW)
        self.assertNotEqual(fourth_revision, third_revision)
        self.assertEqual(len(runs), 2)

        scanner.delete_run("run-20261223-120000-000000", now=NOW)
        runs, fifth_revision = scanner.snapshot(now=NOW)
        self.assertNotEqual(fifth_revision, fourth_revision)
        self.assertEqual(
            [r["run_id"] for r in runs],
            ["run-20261224-120000-000000"],
        )


class StatsRedactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()

    def test_redaction_masks_names_and_removes_openers_without_changing_counts(self):
        write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                profile_record(
                    1,
                    "Sofia",
                    opener="Ciao bella",
                    vitals=[
                        {"label": "Age", "value": "30"},
                        {"label": "Sexuality", "value": "Straight"},
                    ],
                ),
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261223-120100-000000",
                ),
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)
        original = scanner.get_run("run-20261223-120000-000000", now=NOW)
        self.assertIsNotNone(original)

        redacted = stats.redact_run(original)

        self.assertEqual(redacted["profiles"][0]["profile_name"], "Profile 1")
        self.assertIsNone(redacted["profiles"][0]["opener"])
        self.assertEqual(redacted["profile_counts"], original["profile_counts"])
        self.assertEqual(redacted["summary"], original["summary"])
        self.assertEqual(original["profiles"][0]["profile_name"], "Sofia")
        self.assertEqual(original["profiles"][0]["opener"], "Ciao bella")

        serialized_stats = json.dumps(scanner.get_stats(now=NOW), ensure_ascii=False)
        self.assertNotIn("Sofia", serialized_stats)
        self.assertNotIn("Ciao bella", serialized_stats)
        self.assertEqual(scanner.get_stats(now=NOW)["totals"]["likes_sent"], 1)

        full_vitals = scanner.get_stats(now=NOW)["vitals"]
        self.assertIn("Sexuality", full_vitals["distributions"])
        redacted_vitals = scanner.get_stats(now=NOW, redact=True)["vitals"]
        self.assertNotIn("Sexuality", redacted_vitals["distributions"])
        self.assertTrue(redacted_vitals["redaction"]["redacted"])
        self.assertEqual(
            redacted_vitals["redaction"]["omitted_dimensions"], ["Sexuality"]
        )
        self.assertEqual(scanner.get_stats(now=NOW, redact=True)["totals"], scanner.get_stats(now=NOW)["totals"])

    def test_redact_run_clears_profile_photo_reference(self):
        profile = profile_record(1, "Sofia")
        profile["photo"] = "profile-photos/run-20261223-120000-000000/1.png"
        run = stats._build_run(
            self.artifacts / "run-20261223-120000-000000.jsonl",
            {"profiles": [profile], "run_record": None},
            now=NOW,
        )
        redacted = stats.redact_run(run)
        redacted_profile = redacted["profiles"][0]
        self.assertNotIn("photo", redacted_profile)
        self.assertNotIn("photo_url", redacted_profile)
        self.assertEqual(
            run["profiles"][0]["photo"],
            "profile-photos/run-20261223-120000-000000/1.png",
        )


class ProfilePhotoStatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()

    def test_normalize_profile_preserves_optional_photo_only_when_valid(self):
        with_photo = profile_record(1, "Sofia")
        with_photo["photo"] = "profile-photos/run-x/1.png"
        normalized = stats._normalize_profile(with_photo)
        self.assertEqual(
            normalized["photo"], "profile-photos/run-x/1.png"
        )
        without = stats._normalize_profile(profile_record(2, "Alex"))
        self.assertNotIn("photo", without)
        for bad in ("", "   ", None, 42, ["x"]):
            with self.subTest(photo=bad):
                record = profile_record(3, "Marco")
                record["photo"] = bad
                self.assertNotIn("photo", stats._normalize_profile(record))

    def test_scan_preserves_photo_reference(self):
        record = profile_record(1, "Sofia")
        record["photo"] = "profile-photos/run-20261223-120000-000001/1.png"
        write_log(
            self.artifacts,
            "20261223-120000-000001",
            [
                record,
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261223-120100-000000",
                ),
            ],
        )
        run = stats.StatsScanner(self.artifacts).scan(now=NOW)[0]
        self.assertEqual(
            run["profiles"][0]["photo"],
            "profile-photos/run-20261223-120000-000001/1.png",
        )

    def test_resolve_profile_photo_accepts_existing_relative_file(self):
        target = self.artifacts / "profile-photos" / "run-x" / "1.png"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"png")
        resolved = stats.resolve_profile_photo(
            self.artifacts, "profile-photos/run-x/1.png"
        )
        self.assertEqual(resolved, target.resolve())

    def test_resolve_profile_photo_rejects_missing_and_invalid_paths(self):
        outside = self.root / "outside.png"
        outside.write_bytes(b"secret")
        target = self.artifacts / "profile-photos" / "run-x" / "1.png"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"png")
        symlink = self.artifacts / "profile-photos" / "escape.png"
        symlink.symlink_to(outside)
        for bad in (
            None,
            "",
            "   ",
            "profile-photos/missing.png",
            str(target),
            str(outside),
            "../outside.png",
            "profile-photos/../../outside.png",
            "profile-photos/escape.png",
            "profile-photos",
            "profile-photos/run-x/1.png\x00trailing",
        ):
            with self.subTest(photo=bad):
                self.assertIsNone(
                    stats.resolve_profile_photo(self.artifacts, bad)
                )


class CompatibilityStatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()

    def test_compatibility_normalization_full_partial_and_missing(self):
        full = {
            "source": "model",
            "verdict": "compatible",
            "evidence": ["Shared city", "Shared interests"],
            "reason": "Aligned enough.",
        }
        self.assertEqual(
            stats._normalize_compatibility(full),
            {
                "source": "model",
                "verdict": "compatible",
                "evidence": ["Shared city", "Shared interests"],
                "reason": "Aligned enough.",
            },
        )
        self.assertEqual(
            stats._normalize_compatibility(
                {"source": "hard_rule", "verdict": "incompatible"}
            ),
            {
                "source": "hard_rule",
                "verdict": "incompatible",
                "evidence": [],
                "reason": "",
            },
        )
        for missing in (None, {}, [], "compatible"):
            if missing == {}:
                self.assertEqual(
                    stats._normalize_compatibility(missing),
                    {
                        "source": "",
                        "verdict": "",
                        "evidence": [],
                        "reason": "",
                    },
                )
            else:
                self.assertIsNone(stats._normalize_compatibility(missing))

        legacy = stats._normalize_profile(profile_record(1, "Legacy"))
        self.assertIsNone(legacy["compatibility"])
        with_compat = stats._normalize_profile(
            profile_record(2, "Modeled", compatibility=full)
        )
        self.assertEqual(with_compat["compatibility"], full)

    def test_compatibility_breakdowns_include_legacy_not_reached(self):
        write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                profile_record(
                    1,
                    "Compatible",
                    compatibility={
                        "source": "model",
                        "verdict": "compatible",
                        "evidence": ["Shared city"],
                        "reason": "Aligned.",
                    },
                ),
                profile_record(
                    2,
                    "HardSkip",
                    compatibility={
                        "source": "hard_rule",
                        "verdict": "incompatible",
                        "evidence": ["Drugs: Yes"],
                        "reason": "Hard rule.",
                    },
                ),
                profile_record(3, "Legacy"),
                profile_record(
                    4,
                    "Unclear",
                    compatibility={
                        "source": "model",
                        "verdict": "unclear",
                        "evidence": ["Sparse"],
                        "reason": "Undecided.",
                    },
                ),
                run_record(
                    profiles_seen=4,
                    qualified=4,
                    skipped=1,
                    likes_sent=2,
                    stop_reason="max_likes_reached",
                    stop_ts="20261223-120100-000000",
                ),
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)
        data = scanner.get_stats(now=NOW)
        self.assertEqual(
            data["breakdowns"]["compatibility_verdicts"],
            {
                "compatible": 1,
                "incompatible": 1,
                "not_reached": 1,
                "unclear": 1,
            },
        )
        self.assertEqual(
            data["breakdowns"]["compatibility_sources"],
            {"hard_rule": 1, "model": 2, "not_reached": 1},
        )
        redacted = scanner.get_stats(now=NOW, redact=True)
        self.assertEqual(
            redacted["breakdowns"]["compatibility_verdicts"],
            data["breakdowns"]["compatibility_verdicts"],
        )
        self.assertEqual(
            redacted["breakdowns"]["compatibility_sources"],
            data["breakdowns"]["compatibility_sources"],
        )

    def test_redaction_keeps_compatibility_verdict_source_and_hides_prose(self):
        write_log(
            self.artifacts,
            "20261223-120000-000000",
            [
                profile_record(
                    1,
                    "Sofia",
                    compatibility={
                        "source": "model",
                        "verdict": "compatible",
                        "evidence": ["Private profile detail"],
                        "reason": "Private reason text",
                    },
                ),
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261223-120100-000000",
                ),
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)
        run = scanner.get_run("run-20261223-120000-000000", now=NOW)
        original = run["profiles"][0]["compatibility"]
        self.assertEqual(original["evidence"], ["Private profile detail"])
        self.assertEqual(original["reason"], "Private reason text")

        redacted = stats.redact_run(run)
        compat = redacted["profiles"][0]["compatibility"]
        self.assertEqual(compat, {"source": "model", "verdict": "compatible"})
        serialized = json.dumps(redacted, ensure_ascii=False)
        self.assertNotIn("Private profile detail", serialized)
        self.assertNotIn("Private reason text", serialized)
        self.assertEqual(
            run["profiles"][0]["compatibility"]["evidence"],
            ["Private profile detail"],
        )
        normalized_legacy = stats._normalize_profile(profile_record(2, "Legacy"))
        self.assertIsNone(stats.redact_profile(normalized_legacy)["compatibility"])


class StatsDeleteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()

    def _make_completed_run(
        self,
        stamp: str,
        *,
        screenshot: bool = True,
        photos: bool = True,
        screenshot_path: str | None = None,
    ) -> tuple[Path, Path | None, Path | None]:
        run_id = f"run-{stamp}"
        profile = profile_record(1, "Sofia")
        if photos:
            profile["photo"] = f"profile-photos/{run_id}/1.png"
        record = run_record(
            profiles_seen=1,
            qualified=1,
            skipped=0,
            likes_sent=1,
            stop_reason="max_likes_reached",
            stop_ts=stamp,
        )
        if screenshot_path is not None:
            record["screenshot_path"] = screenshot_path
        log_path = write_log(self.artifacts, stamp, [profile, record])
        shot_path = None
        if screenshot:
            shot_path = (
                self.artifacts / f"stop-max_likes_reached-{stamp}.png"
            )
            shot_path.write_bytes(b"stop-png")
        photo_dir = None
        if photos:
            photo_dir = self.artifacts / "profile-photos" / run_id
            photo_dir.mkdir(parents=True)
            (photo_dir / "1.png").write_bytes(b"profile-png")
        return log_path, shot_path, photo_dir

    def test_delete_run_removes_owned_artifacts_and_preserves_others(self):
        stamp = "20261223-120000-000000"
        run_id = f"run-{stamp}"
        log_path, shot_path, photo_dir = self._make_completed_run(stamp)
        other_log, other_shot, other_photo = self._make_completed_run(
            "20261223-130000-000000"
        )
        preserved = {
            self.artifacts / "model-cache" / "v1" / "ranking" / "a.json": b"cache",
            self.artifacts / "debug" / stamp / "events.jsonl": b"debug",
            self.artifacts / "timer" / "run-1.log": b"timer",
            self.artifacts / "notes.txt": b"notes",
        }
        for path, data in preserved.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        scanner = stats.StatsScanner(self.artifacts)
        browser = ProfileBrowser(scanner)
        self.assertEqual(len(scanner.scan(now=NOW)), 2)
        self.assertEqual(scanner.get_stats(now=NOW)["totals"]["runs"], 2)
        self.assertEqual(browser.list_profiles(now=NOW)["total"], 2)

        scanner.delete_run(run_id, now=NOW)

        self.assertTrue(log_path.exists())
        self.assertIsNotNone(shot_path)
        self.assertFalse(shot_path.exists())
        self.assertIsNotNone(photo_dir)
        self.assertFalse(photo_dir.exists())
        self.assertTrue(other_log.exists())
        self.assertIsNotNone(other_shot)
        self.assertTrue(other_shot.exists())
        self.assertIsNotNone(other_photo)
        self.assertTrue((other_photo / "1.png").exists())
        for path, data in preserved.items():
            self.assertTrue(path.exists(), path)
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(
            [run["run_id"] for run in scanner.scan(now=NOW)],
            ["run-20261223-130000-000000"],
        )
        self.assertIsNone(scanner.get_run(run_id, now=NOW))
        self.assertEqual(scanner.get_stats(now=NOW)["totals"]["runs"], 1)
        self.assertEqual(
            browser.list_profiles(run_id=run_id, now=NOW)["total"], 0
        )
        self.assertEqual(browser.list_profiles(now=NOW)["total"], 1)

    def test_delete_run_succeeds_without_optional_artifacts(self):
        stamp = "20261223-120000-000000"
        log_path, _, _ = self._make_completed_run(
            stamp, screenshot=False, photos=False
        )
        scanner = stats.StatsScanner(self.artifacts)
        self.assertEqual(len(scanner.scan(now=NOW)), 1)

        scanner.delete_run(f"run-{stamp}", now=NOW)

        self.assertTrue(log_path.exists())
        self.assertEqual(scanner.scan(now=NOW), [])

    def test_delete_run_rejects_unknown_malformed_and_in_progress(self):
        stamp = "20261224-120000-000000"
        run_id = f"run-{stamp}"
        log_path = write_log(
            self.artifacts, stamp, [profile_record(1, "Live")]
        )
        photo_dir = self.artifacts / "profile-photos" / run_id
        photo_dir.mkdir(parents=True)
        (photo_dir / "1.png").write_bytes(b"profile-png")
        scanner = stats.StatsScanner(self.artifacts)

        for bad in (
            "run-20990101-000000-000000",
            "not-a-run",
            "../run-20261224-120000-000000",
            "run-20261224-120000-000000/../escape",
            "run-2026122-120000-000000",
        ):
            with self.subTest(run_id=bad):
                with self.assertRaises(stats.RunNotFoundError):
                    scanner.delete_run(bad, now=NOW)
        self.assertTrue(log_path.exists())
        self.assertTrue((photo_dir / "1.png").exists())

        with self.assertRaises(stats.RunInProgressError):
            scanner.delete_run(run_id, now=NOW)

        self.assertTrue(log_path.exists())
        self.assertTrue((photo_dir / "1.png").exists())
        self.assertEqual(len(scanner.scan(now=NOW)), 1)

    def test_delete_run_ignores_unsafe_or_non_regular_screenshot_paths(self):
        outside = self.root / "outside-stop.png"
        outside.write_bytes(b"secret")
        stamp = "20261223-120000-000000"
        for index, bad_path in enumerate(
            (
                "../outside-stop.png",
                str(outside),
                "artifacts/../outside-stop.png",
            )
        ):
            with self.subTest(screenshot_path=bad_path):
                case_stamp = f"20261223-12000{index}-000000"
                log_path, _, photo_dir = self._make_completed_run(
                    case_stamp,
                    screenshot=False,
                    screenshot_path=bad_path,
                )
                scanner = stats.StatsScanner(self.artifacts)
                scanner.delete_run(f"run-{case_stamp}", now=NOW)
                self.assertTrue(log_path.exists())
                self.assertIsNotNone(photo_dir)
                self.assertFalse(photo_dir.exists())
                self.assertTrue(outside.exists())
                self.assertEqual(outside.read_bytes(), b"secret")

        symlink_stamp = "20261223-120010-000000"
        log_path, _, _ = self._make_completed_run(
            symlink_stamp, screenshot=False
        )
        symlink = self.artifacts / f"stop-max_likes_reached-{symlink_stamp}.png"
        symlink.symlink_to(outside)
        scanner = stats.StatsScanner(self.artifacts)
        scanner.delete_run(f"run-{symlink_stamp}", now=NOW)
        self.assertTrue(log_path.exists())
        self.assertTrue(outside.exists())
        self.assertEqual(outside.read_bytes(), b"secret")

        directory_stamp = "20261223-120020-000000"
        log_path, _, _ = self._make_completed_run(
            directory_stamp, screenshot=False
        )
        directory_target = (
            self.artifacts / f"stop-max_likes_reached-{directory_stamp}.png"
        )
        directory_target.mkdir()
        scanner = stats.StatsScanner(self.artifacts)
        scanner.delete_run(f"run-{directory_stamp}", now=NOW)
        self.assertTrue(log_path.exists())
        self.assertTrue(directory_target.is_dir())

    def test_delete_run_keeps_run_when_auxiliary_deletion_fails(self):
        stamp = "20261223-120000-000000"
        run_id = f"run-{stamp}"
        log_path, _, photo_dir = self._make_completed_run(stamp)
        scanner = stats.StatsScanner(self.artifacts)
        self.assertEqual(len(scanner.scan(now=NOW)), 1)

        with mock.patch(
            "hinge_auto.stats.shutil.rmtree",
            side_effect=OSError("boom"),
        ):
            with self.assertRaises(stats.RunDeleteFailure):
                scanner.delete_run(run_id, now=NOW)

        self.assertTrue(log_path.exists())
        self.assertIsNotNone(photo_dir)
        self.assertTrue(photo_dir.exists())
        self.assertIsNotNone(scanner.get_run(run_id, now=NOW))
        self.assertEqual(scanner.get_stats(now=NOW)["totals"]["runs"], 1)


class RoseStatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()

    def test_sent_rose_run_exposes_summary_and_detail_without_profile_drift(self):
        stamp = "20261228-120000-000000"
        db_fixtures.seed_records(
            self.artifacts,
            stamp,
            [
                profile_record(1, "Sofia"),
                rose_record("Ilaria"),
                {
                    **run_record(
                        profiles_seen=1,
                        qualified=1,
                        skipped=0,
                        likes_sent=1,
                        stop_reason="max_likes_reached",
                        stop_ts="20261228-120100-000000",
                    ),
                    "roses_sent": 1,
                    "rose_status": "sent",
                    "rose_remaining": 1,
                    "rose_candidates_scanned": 4,
                    "rose_candidates_eligible": 2,
                },
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)
        run = scanner.get_run(f"run-{stamp}", now=NOW)
        self.assertIsNotNone(run)
        assert run is not None
        self.assertEqual(run["roses_sent"], 1)
        self.assertEqual(run["rose_status"], "sent")
        self.assertEqual(run["rose_remaining"], 1)
        self.assertEqual(run["rose_candidates_scanned"], 4)
        self.assertEqual(run["rose_candidates_eligible"], 2)
        self.assertEqual(run["rose"]["profile_name"], "Ilaria")
        self.assertEqual(run["rose"]["card_index"], 1)
        self.assertEqual(run["rose"]["selection"]["reason"], "Most compatible.")
        self.assertEqual(run["rose"]["opener"], "Ciao!")
        self.assertEqual(run["profile_counts"]["likes_sent"], 1)
        self.assertFalse(run["summary_mismatch"])
        summary = scanner.list_runs(now=NOW)[0]
        self.assertNotIn("rose", summary)
        self.assertNotIn("profiles", summary)

    def test_unavailable_failed_and_legacy_runs_defaults(self):
        unavailable_stamp = "20261228-120000-000001"
        db_fixtures.seed_records(
            self.artifacts,
            unavailable_stamp,
            [
                {
                    **run_record(
                        profiles_seen=0,
                        qualified=0,
                        skipped=0,
                        likes_sent=0,
                        stop_reason="limit_reached",
                        stop_ts="20261228-120100-000000",
                    ),
                    "roses_sent": 0,
                    "rose_status": "unavailable",
                    "rose_remaining": 0,
                    "rose_candidates_scanned": 0,
                    "rose_candidates_eligible": 0,
                }
            ],
        )
        failed_stamp = "20261228-120001-000000"
        db_fixtures.seed_records(
            self.artifacts,
            failed_stamp,
            [
                rose_record("Ilaria", status="ranking_failed", opener=None),
                {
                    **run_record(
                        profiles_seen=0,
                        qualified=0,
                        skipped=0,
                        likes_sent=0,
                        stop_reason="ranking_failed",
                        stop_ts="20261228-120200-000000",
                    ),
                    "roses_sent": 0,
                    "rose_status": "failed",
                    "rose_remaining": 1,
                    "rose_candidates_scanned": 2,
                    "rose_candidates_eligible": 2,
                },
            ],
        )
        legacy_stamp = "20261228-120002-000000"
        write_log(
            self.artifacts,
            legacy_stamp,
            [
                profile_record(1, "Legacy"),
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261228-120300-000000",
                ),
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)
        by_id = {run["run_id"]: run for run in scanner.scan(now=NOW)}
        unavailable = by_id[f"run-{unavailable_stamp}"]
        self.assertEqual(unavailable["rose_status"], "unavailable")
        self.assertEqual(unavailable["rose_remaining"], 0)
        self.assertIsNone(unavailable["rose"])
        failed = by_id[f"run-{failed_stamp}"]
        self.assertEqual(failed["rose_status"], "failed")
        self.assertEqual(failed["roses_sent"], 0)
        self.assertEqual(failed["rose"]["status"], "ranking_failed")
        legacy = by_id[f"run-{legacy_stamp}"]
        self.assertEqual(legacy["roses_sent"], 0)
        self.assertEqual(legacy["rose_status"], "not_attempted")
        self.assertIsNone(legacy["rose_remaining"])
        self.assertEqual(legacy["rose_candidates_scanned"], 0)
        self.assertEqual(legacy["rose_candidates_eligible"], 0)
        self.assertIsNone(legacy["rose"])

    def test_in_progress_rose_record_visible_before_final_run_record(self):
        stamp = "20261228-120000-000002"
        db_fixtures.seed_records(
            self.artifacts,
            stamp,
            [profile_record(1, "Live"), rose_record("Ilaria")],
        )
        scanner = stats.StatsScanner(self.artifacts)
        run = scanner.get_run(f"run-{stamp}", now=NOW)
        self.assertIsNotNone(run)
        assert run is not None
        self.assertEqual(run["state"], "in_progress")
        self.assertEqual(run["roses_sent"], 1)
        self.assertEqual(run["rose_status"], "sent")
        self.assertEqual(run["rose"]["profile_name"], "Ilaria")

    def test_stats_include_rose_totals_and_status_breakdown(self):
        sent_stamp = "20261228-120000-000010"
        db_fixtures.seed_records(
            self.artifacts,
            sent_stamp,
            [
                profile_record(1, "Sofia"),
                rose_record("Ilaria"),
                {
                    **run_record(
                        profiles_seen=1,
                        qualified=1,
                        skipped=0,
                        likes_sent=1,
                        stop_reason="max_likes_reached",
                        stop_ts="20261228-120100-000000",
                    ),
                    "roses_sent": 1,
                    "rose_status": "sent",
                    "rose_remaining": 1,
                    "rose_candidates_scanned": 2,
                    "rose_candidates_eligible": 2,
                },
            ],
        )
        unavailable_stamp = "20261228-120001-000010"
        db_fixtures.seed_records(
            self.artifacts,
            unavailable_stamp,
            [
                {
                    **run_record(
                        profiles_seen=0,
                        qualified=0,
                        skipped=0,
                        likes_sent=0,
                        stop_reason="limit_reached",
                        stop_ts="20261228-120200-000000",
                    ),
                    "roses_sent": 0,
                    "rose_status": "unavailable",
                    "rose_remaining": 0,
                    "rose_candidates_scanned": 0,
                    "rose_candidates_eligible": 0,
                }
            ],
        )
        legacy_stamp = "20261228-120002-000010"
        write_log(
            self.artifacts,
            legacy_stamp,
            [
                run_record(
                    profiles_seen=0,
                    qualified=0,
                    skipped=0,
                    likes_sent=0,
                    stop_reason="limit_reached",
                    stop_ts="20261228-120300-000000",
                )
            ],
        )
        result = stats.StatsScanner(self.artifacts).get_stats(now=NOW)
        self.assertEqual(result["totals"]["roses_sent"], 1)
        self.assertEqual(result["totals"]["summary_roses_sent"], 1)
        self.assertEqual(
            result["breakdowns"]["rose_statuses"],
            {"not_attempted": 1, "sent": 1, "unavailable": 1},
        )
        self.assertEqual(result["totals"]["likes_sent"], 1)
        self.assertEqual(result["totals"]["profiles_seen"], 1)

    def test_legacy_only_stats_report_rose_defaults(self):
        write_log(
            self.artifacts,
            "20261228-120000-000020",
            [
                profile_record(1, "Legacy"),
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts="20261228-120100-000000",
                ),
            ],
        )
        result = stats.StatsScanner(self.artifacts).get_stats(now=NOW)
        self.assertEqual(result["totals"]["roses_sent"], 0)
        self.assertEqual(result["totals"]["summary_roses_sent"], 0)
        self.assertEqual(
            result["breakdowns"]["rose_statuses"], {"not_attempted": 1}
        )

    def test_redact_run_masks_rose_name_opener_and_selection_prose(self):
        stamp = "20261228-120000-000030"
        db_fixtures.seed_records(
            self.artifacts,
            stamp,
            [
                rose_record("Ilaria"),
                {
                    **run_record(
                        profiles_seen=0,
                        qualified=0,
                        skipped=0,
                        likes_sent=0,
                        stop_reason="max_likes_reached",
                        stop_ts="20261228-120100-000000",
                    ),
                    "roses_sent": 1,
                    "rose_status": "sent",
                    "rose_remaining": 1,
                    "rose_candidates_scanned": 2,
                    "rose_candidates_eligible": 2,
                },
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)
        run = scanner.get_run(f"run-{stamp}", now=NOW)
        self.assertIsNotNone(run)
        assert run is not None
        redacted = stats.redact_run(run)
        rose = redacted["rose"]
        self.assertEqual(rose["profile_name"], "Rose profile")
        self.assertIsNone(rose["opener"])
        self.assertNotIn("evidence", rose["selection"])
        self.assertNotIn("reason", rose["selection"])
        self.assertEqual(rose["selection"]["selected_id"], "c2")
        self.assertEqual(rose["selection"]["candidate_count"], 2)
        self.assertEqual(rose["card_index"], 1)
        self.assertEqual(rose["status"], "sent")
        self.assertEqual(rose["vitals"], [{"label": "Lives in", "value": "Napoli"}])
        self.assertEqual(
            rose["prompts"][0]["topic"], "First round is on me if"
        )
        self.assertEqual(redacted["roses_sent"], 1)
        self.assertEqual(redacted["rose_status"], "sent")
        self.assertEqual(run["rose"]["profile_name"], "Ilaria")
        self.assertEqual(run["rose"]["selection"]["reason"], "Most compatible.")

    def test_delete_run_cascades_rose_detail_rows(self):
        stamp = "20261228-120000-000031"
        run_id = f"run-{stamp}"
        db_fixtures.seed_records(
            self.artifacts,
            stamp,
            [
                rose_record("Ilaria"),
                {
                    **run_record(
                        profiles_seen=0,
                        qualified=0,
                        skipped=0,
                        likes_sent=0,
                        stop_reason="max_likes_reached",
                        stop_ts="20261228-120100-000000",
                    ),
                    "roses_sent": 1,
                    "rose_status": "sent",
                    "rose_remaining": 1,
                    "rose_candidates_scanned": 2,
                    "rose_candidates_eligible": 2,
                },
            ],
        )
        scanner = stats.StatsScanner(self.artifacts)
        scanner.delete_run(run_id, now=NOW)
        self.assertIsNone(scanner.get_run(run_id, now=NOW))
        self.assertEqual(scanner.get_stats(now=NOW)["totals"]["roses_sent"], 0)
        conn = db_mod.open_database(
            db_fixtures.database_path(self.artifacts),
            create=False,
            readonly=True,
        )
        assert conn is not None
        self.assertEqual(
            conn.execute("SELECT COUNT(*) FROM roses").fetchone()[0], 0
        )
        conn.close()


if __name__ == "__main__":
    unittest.main()
