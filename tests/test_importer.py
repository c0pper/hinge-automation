from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from hinge_auto import compatibility, db as db_mod, importer, ranker, result_cache, stats
from hinge_auto import storage
from tests.fixtures import (
    FakeRanker,
    opener_examples,
    sender_persona,
)
from tests.test_result_cache import sample_profile
from tests.test_stats import profile_record, run_record


def _write_raw_log(
    directory: Path, stamp: str, records: list[dict | str]
) -> Path:
    path = directory / f"run-{stamp}.jsonl"
    lines = [
        record if isinstance(record, str) else json.dumps(record, ensure_ascii=False)
        for record in records
    ]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return path


class LegacyImporterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()

    def test_imports_completed_and_in_progress_logs_and_reports_skips(self):
        completed_stamp = "20261223-120000-000000"
        completed = _write_raw_log(
            self.artifacts,
            completed_stamp,
            [
                profile_record(1, "Sofia"),
                "not json",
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
        in_progress_stamp = "20261224-120000-000000"
        in_progress = _write_raw_log(
            self.artifacts,
            in_progress_stamp,
            [profile_record(1, "Live"), profile_record(2, "Live Two")],
        )
        completed_before = completed.read_bytes()
        completed_mtime = completed.stat().st_mtime_ns
        in_progress_before = in_progress.read_bytes()
        in_progress_mtime = in_progress.stat().st_mtime_ns

        report = importer.import_artifacts(self.artifacts)

        self.assertEqual(report.runs_imported, 2)
        self.assertEqual(report.profiles_imported, 3)
        self.assertEqual(report.skipped, 2)
        self.assertEqual(len(report.warnings), 2)
        self.assertEqual(completed.read_bytes(), completed_before)
        self.assertEqual(completed.stat().st_mtime_ns, completed_mtime)
        self.assertEqual(in_progress.read_bytes(), in_progress_before)
        self.assertEqual(in_progress.stat().st_mtime_ns, in_progress_mtime)

        scanner = stats.StatsScanner(self.artifacts)
        runs = scanner.scan(now=datetime(2026, 12, 24, 12, 2, 0))
        by_id = {run["run_id"]: run for run in runs}
        done = by_id[f"run-{completed_stamp}"]
        self.assertEqual(done["state"], "completed")
        self.assertEqual(done["stop_reason"], "max_likes_reached")
        self.assertAlmostEqual(done["duration_seconds"], 60.0)
        self.assertEqual(done["profiles"][0]["profile_name"], "Sofia")
        live = by_id[f"run-{in_progress_stamp}"]
        self.assertEqual(live["state"], "in_progress")
        self.assertEqual(live["duration_seconds"], 120.0)
        self.assertEqual(
            [profile["profile_name"] for profile in live["profiles"]],
            ["Live", "Live Two"],
        )

    def test_repeated_import_is_idempotent(self):
        stamp = "20261223-120000-000000"
        _write_raw_log(
            self.artifacts,
            stamp,
            [
                profile_record(1, "Sofia"),
                run_record(
                    profiles_seen=1,
                    qualified=1,
                    skipped=0,
                    likes_sent=1,
                    stop_reason="max_likes_reached",
                    stop_ts=stamp,
                ),
            ],
        )
        first = importer.import_artifacts(self.artifacts)
        second = importer.import_artifacts(self.artifacts)

        self.assertEqual(first.runs_imported, 1)
        self.assertEqual(first.profiles_imported, 1)
        self.assertEqual(second.runs_imported, 0)
        self.assertEqual(second.profiles_imported, 0)
        self.assertEqual(second.skipped, 0)
        run = stats.StatsScanner(self.artifacts).get_run(
            f"run-{stamp}", now=datetime(2026, 12, 24, 12, 20)
        )
        self.assertIsNotNone(run)
        assert run is not None
        self.assertEqual(len(run["profiles"]), 1)

    def test_imports_valid_cached_model_results_and_skips_invalid_files(self):
        profile = sample_profile()
        sender = sender_persona()
        inspiration = opener_examples()
        ranking_key = result_cache.ranking_key(profile, "model-a")
        opener_key = result_cache.opener_key(
            profile,
            profile.prompts[0],
            model="model-a",
            sender=sender,
            inspiration=inspiration,
        )
        compatibility_key = result_cache.compatibility_key(
            profile, "model-a", sender=sender, soft=("genuine",)
        )
        root = self.artifacts / "model-cache" / "v1"
        payloads = {
            ("ranking", ranking_key): {
                "order": [
                    candidate.id
                    for candidate in ranker.build_candidates(profile)
                ],
                "selected": ranker.build_candidates(profile)[0].id,
                "reason": "Cached ranking.",
            },
            ("opener", opener_key): {"opener": "Cached opener"},
            ("compatibility", compatibility_key): {
                "verdict": "compatible",
                "evidence": ["Shared city"],
                "reason": "Aligned.",
            },
            ("opener", "a" * 64): {"opener": ""},
        }
        for (kind, key), payload in payloads.items():
            directory = root / kind
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"{key}.json").write_text(
                json.dumps(payload), encoding="utf-8"
            )
        (root / "opener" / "bad-key.json").write_text(
            "{not json", encoding="utf-8"
        )
        (root / "ranking" / ("b" * 64 + ".json")).write_text(
            "{not json", encoding="utf-8"
        )

        report = importer.import_artifacts(self.artifacts)

        self.assertEqual(report.cache_imported, 3)
        self.assertGreaterEqual(report.skipped, 3)
        again = importer.import_artifacts(self.artifacts)
        self.assertEqual(again.cache_imported, 0)
        self.assertEqual(again.runs_imported, 0)

        cache = result_cache.ModelResultCache(self.artifacts)
        inner = FakeRanker(selected_id="p2", opener="Fresh opener")
        wrapped = result_cache.CachedRanker(inner, cache, model="model-a")
        result = wrapped.rank(profile)
        self.assertEqual(inner.calls, [])
        self.assertEqual(result.reason, "Cached ranking.")
        opener = wrapped.write_opener(
            profile,
            profile.prompts[0],
            sender=sender,
            inspiration=inspiration,
        )
        self.assertEqual(opener, "Cached opener")
        self.assertEqual(inner.opener_calls, [])

        inner_compat = type(
            "InnerCompat",
            (),
            {
                "model": "model-a",
                "soft": ("genuine",),
                "evaluate": lambda self, profile, *, sender: (_ for _ in ()).throw(
                    AssertionError("model should not run")
                ),
            },
        )()
        wrapped_compat = result_cache.CachedCompatibilityEvaluator(
            inner_compat,
            cache,
            model="model-a",
            soft=("genuine",),
        )
        verdict = wrapped_compat.evaluate(profile, sender=sender)
        self.assertEqual(verdict.verdict, "compatible")

    def test_import_does_not_create_jsonl_or_per_key_cache_files(self):
        stamp = "20261223-120000-000000"
        _write_raw_log(
            self.artifacts,
            stamp,
            [profile_record(1, "Sofia")],
        )
        importer.import_artifacts(self.artifacts)
        self.assertEqual(
            [path.name for path in self.artifacts.glob("run-*.jsonl")],
            [f"run-{stamp}.jsonl"],
        )
        self.assertFalse((self.artifacts / "model-cache").exists())
        self.assertTrue((self.artifacts / "hinge.db").exists())

    def test_import_creates_database_even_with_empty_artifacts(self):
        report = importer.import_artifacts(self.artifacts)
        self.assertEqual(report.runs_imported, 0)
        self.assertEqual(report.profiles_imported, 0)
        self.assertEqual(report.cache_imported, 0)
        self.assertTrue((self.artifacts / "hinge.db").exists())


if __name__ == "__main__":
    unittest.main()
