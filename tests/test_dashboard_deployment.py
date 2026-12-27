from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from hinge_auto import db as db_mod, stats
from hinge_auto import storage
from tests import db_fixtures
from tests.test_stats import NOW, profile_record, run_record

REPO_ROOT = Path(__file__).resolve().parents[1]


class DashboardDeploymentTests(unittest.TestCase):
    def test_compose_mounts_artifacts_writable_with_uid_mapping(self):
        compose = (
            REPO_ROOT / "docker" / "dashboard" / "compose.yaml"
        ).read_text(encoding="utf-8")
        self.assertIn("../../artifacts:/artifacts:rw", compose)
        self.assertIn("HINGE_DASHBOARD_UID:-1000", compose)
        self.assertIn("HINGE_DASHBOARD_GID:-1000", compose)
        self.assertNotIn("HINGE_ALLOW_RUN_DELETE", compose)
        self.assertNotIn(":ro", compose)

    def test_writable_artifacts_support_sqlite_wal_and_read_only_scanner(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = Path(tmp) / "artifacts"
            db_fixtures.seed_records(
                artifacts,
                "20261223-120000-000000",
                [
                    profile_record(1, "Sofia"),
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
            db_path = db_mod.resolve_db_path(artifacts)
            self.assertTrue(db_path.is_file())

            writer = db_mod.open_database(db_path, create=False)
            assert writer is not None
            try:
                with db_mod.transaction(writer):
                    storage.store_cache_entry(
                        writer, "opener", "a" * 64, {"opener": "Ciao"}
                    )
                    db_mod.bump_revision(writer)
                companion_files = {
                    path.name for path in artifacts.iterdir()
                }
            finally:
                writer.close()
            self.assertTrue(
                {"hinge.db", "hinge.db-wal", "hinge.db-shm"}.issubset(
                    companion_files
                )
            )

            before = db_path.read_bytes()
            scanner = stats.StatsScanner(artifacts)
            self.assertEqual(
                scanner.get_stats(now=NOW)["totals"]["likes_sent"], 1
            )
            run = scanner.get_run("run-20261223-120000-000000", now=NOW)
            self.assertIsNotNone(run)
            self.assertEqual(db_path.read_bytes(), before)

    def test_invalid_schema_versions_are_reported_by_scanner(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = Path(tmp) / "artifacts"
            artifacts.mkdir()
            db_path = artifacts / "hinge.db"
            conn = sqlite3.connect(str(db_path))
            conn.execute("PRAGMA user_version = 999")
            conn.commit()
            conn.close()
            with self.assertRaises(db_mod.SchemaVersionError):
                stats.StatsScanner(artifacts).scan(now=NOW)


if __name__ == "__main__":
    unittest.main()
