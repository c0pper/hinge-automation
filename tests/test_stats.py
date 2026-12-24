from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from hinge_auto import stats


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
    return {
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


def write_log(directory: Path, stamp: str, records: list[dict | str]) -> Path:
    path = directory / f"run-{stamp}.jsonl"
    lines = [
        record if isinstance(record, str) else json.dumps(record, ensure_ascii=False)
        for record in records
    ]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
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
        write_log(self.artifacts, "20261223-120000-000001", [profile_record(1, "A")])
        with mock.patch("hinge_auto.stats._parse_file", return_value=None):
            self.assertEqual(stats.StatsScanner(self.artifacts).scan(now=NOW), [])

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

    def test_reuses_unchanged_files_and_invalidates_on_append_add_delete(self):
        first = write_log(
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

        with mock.patch(
            "hinge_auto.stats._parse_file", wraps=stats._parse_file
        ) as parse:
            self.assertEqual(len(scanner.scan(now=NOW)), 1)
            self.assertEqual(parse.call_count, 1)

            self.assertEqual(len(scanner.scan(now=NOW)), 1)
            self.assertEqual(parse.call_count, 1)

            with first.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(profile_record(2, "Appended")) + "\n")
            run = scanner.scan(now=NOW)[0]
            self.assertEqual(parse.call_count, 2)
            self.assertEqual(len(run["profiles"]), 2)

            write_log(
                self.artifacts,
                "20261224-120000-000000",
                [profile_record(1, "New")],
            )
            self.assertEqual(len(scanner.scan(now=NOW)), 2)
            self.assertEqual(parse.call_count, 3)

            first.unlink()
            runs = scanner.scan(now=NOW)
            self.assertEqual([r["run_id"] for r in runs], ["run-20261224-120000-000000"])
            self.assertEqual(parse.call_count, 3)
            self.assertEqual(list(scanner._cache), [str(self.artifacts / "run-20261224-120000-000000.jsonl")])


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


if __name__ == "__main__":
    unittest.main()
