from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from hinge_auto import db, storage


class DatabaseFoundationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.artifacts = Path(self.tmp.name) / "artifacts"

    def test_resolve_db_path_prefers_argument_then_env_then_default(self):
        self.assertEqual(
            db.resolve_db_path(self.artifacts),
            self.artifacts / "hinge.db",
        )
        self.assertEqual(
            db.resolve_db_path(
                self.artifacts, environ={"HINGE_DB_PATH": "/tmp/custom.db"}
            ),
            Path("/tmp/custom.db"),
        )
        self.assertEqual(
            db.resolve_db_path(
                self.artifacts,
                "/tmp/explicit.db",
                environ={"HINGE_DB_PATH": "/tmp/custom.db"},
            ),
            Path("/tmp/explicit.db"),
        )

    def test_fresh_database_creates_schema_and_metadata(self):
        path = self.artifacts / "hinge.db"
        conn = db.open_database(path, create=True)
        self.assertIsNotNone(conn)
        assert conn is not None
        self.assertEqual(
            conn.execute("PRAGMA user_version").fetchone()[0],
            db.SCHEMA_VERSION,
        )
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        self.assertTrue(
            {"artifact_meta", "runs", "profiles", "model_cache", "roses"}.issubset(
                tables
            )
        )
        run_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(runs)")
        }
        self.assertTrue(
            {
                "roses_sent",
                "rose_status",
                "rose_remaining",
                "rose_candidates_scanned",
                "rose_candidates_eligible",
            }.issubset(run_columns)
        )
        self.assertIsInstance(
            conn.execute("PRAGMA journal_mode").fetchone()[0], str
        )
        self.assertEqual(db.current_revision(conn), "rev-0")
        with db.transaction(conn):
            revision = db.bump_revision(conn)
        self.assertEqual(revision, "rev-1")
        self.assertEqual(db.current_revision(conn), "rev-1")
        conn.close()

    def test_missing_database_returns_none_without_creating_file(self):
        path = self.artifacts / "hinge.db"
        self.assertIsNone(db.open_database(path, create=False))
        self.assertFalse(self.artifacts.exists())

    def test_older_schema_is_upgraded_in_order(self):
        self.artifacts.mkdir()
        path = self.artifacts / "hinge.db"
        legacy = sqlite3.connect(str(path))
        legacy.execute("CREATE TABLE legacy_marker(value TEXT)")
        legacy.execute("INSERT INTO legacy_marker VALUES ('kept')")
        legacy.execute("PRAGMA user_version = 0")
        legacy.commit()
        legacy.close()

        conn = db.open_database(path, create=False)
        self.assertIsNotNone(conn)
        assert conn is not None
        self.assertEqual(
            conn.execute("PRAGMA user_version").fetchone()[0],
            db.SCHEMA_VERSION,
        )
        self.assertEqual(
            conn.execute("SELECT value FROM legacy_marker").fetchone()[0],
            "kept",
        )
        conn.close()

    def test_run_rose_summary_and_rose_record_round_trip_and_cascade(self):
        path = self.artifacts / "hinge.db"
        conn = db.open_database(path, create=True)
        assert conn is not None
        run_id = "run-20261228-120000-000000"
        with db.transaction(conn):
            storage.insert_run_record(
                conn,
                run_id,
                {
                    "profiles_seen": 1,
                    "qualified": 1,
                    "skipped": 0,
                    "likes_sent": 1,
                    "roses_sent": 1,
                    "rose_status": "sent",
                    "rose_remaining": 1,
                    "rose_candidates_scanned": 4,
                    "rose_candidates_eligible": 2,
                    "stop_reason": "max_likes_reached",
                    "screenshot_path": None,
                },
            )
            inserted = storage.insert_rose(
                conn,
                run_id,
                {
                    "sequence": 1,
                    "profile_name": "Ilaria",
                    "card_index": 2,
                    "status": "sent",
                    "extraction": {"complete": True, "scrolls": 3},
                    "vitals": [{"label": "Lives in", "value": "Napoli"}],
                    "prompts": [
                        {"kind": "text", "topic": "First round", "answer": "A"}
                    ],
                    "qualification": {
                        "source": "deterministic",
                        "verdict": "in_campania",
                    },
                    "selection": {
                        "selected_id": "c2",
                        "order": ["c2", "c1"],
                        "evidence": ["Shared humor"],
                        "reason": "Best fit.",
                        "candidate_count": 2,
                    },
                    "ranking": {
                        "order": [
                            {
                                "id": "p1",
                                "kind": "text",
                                "topic": "First round",
                            }
                        ],
                        "reason": "Ranked.",
                    },
                    "selected_prompt": {
                        "kind": "text",
                        "topic": "First round",
                        "answer": "A",
                        "options": [],
                    },
                    "opener": "Ciao!",
                },
            )
            db.bump_revision(conn)
        self.assertTrue(inserted)
        row = storage.fetch_run_rows(conn)[0]
        self.assertEqual(row["roses_sent"], 1)
        self.assertEqual(row["rose_status"], "sent")
        self.assertEqual(row["rose_remaining"], 1)
        self.assertEqual(row["rose_candidates_scanned"], 4)
        self.assertEqual(row["rose_candidates_eligible"], 2)
        roses = storage.fetch_roses_by_run(conn)[run_id]
        self.assertEqual(len(roses), 1)
        self.assertEqual(roses[0]["profile_name"], "Ilaria")
        self.assertEqual(roses[0]["card_index"], 2)
        self.assertEqual(roses[0]["status"], "sent")
        self.assertEqual(roses[0]["selection"]["evidence"], ["Shared humor"])
        self.assertEqual(roses[0]["ranking"]["reason"], "Ranked.")
        self.assertEqual(roses[0]["opener"], "Ciao!")
        with db.transaction(conn):
            storage.delete_run_rows(conn, run_id)
        self.assertEqual(storage.fetch_run_rows(conn), [])
        self.assertEqual(storage.fetch_roses_by_run(conn), {})
        conn.close()

    def test_legacy_run_import_defaults_rose_summary_to_nulls(self):
        path = self.artifacts / "hinge.db"
        conn = db.open_database(path, create=True)
        assert conn is not None
        run_id = "run-20261223-120000-000000"
        with db.transaction(conn):
            storage.insert_run_record(
                conn,
                run_id,
                {
                    "profiles_seen": 0,
                    "qualified": 0,
                    "skipped": 0,
                    "likes_sent": 0,
                    "stop_reason": "limit_reached",
                    "screenshot_path": None,
                },
            )
        row = storage.fetch_run_rows(conn)[0]
        self.assertIsNone(row["roses_sent"])
        self.assertIsNone(row["rose_status"])
        self.assertIsNone(row["rose_remaining"])
        self.assertIsNone(row["rose_candidates_scanned"])
        self.assertIsNone(row["rose_candidates_eligible"])
        self.assertEqual(storage.fetch_roses_by_run(conn), {})
        conn.close()

    def test_v1_database_upgrades_to_v2_preserving_rows(self):
        self.artifacts.mkdir()
        path = self.artifacts / "hinge.db"
        legacy = sqlite3.connect(str(path))
        legacy.executescript(db._MIGRATION_V1)
        legacy.execute("PRAGMA user_version = 1")
        legacy.execute(
            "INSERT INTO runs(run_id, start_time, state, stop_reason) "
            "VALUES ('run-20261223-120000-000000', "
            "'2026-12-23T12:00:00', 'completed', 'limit_reached')"
        )
        legacy.execute(
            "INSERT INTO profiles(run_id, sequence, profile_name, status) "
            "VALUES ('run-20261223-120000-000000', 1, 'Sofia', 'sent')"
        )
        legacy.commit()
        legacy.close()

        conn = db.open_database(path, create=False)
        self.assertIsNotNone(conn)
        assert conn is not None
        self.assertEqual(
            conn.execute("PRAGMA user_version").fetchone()[0], 2
        )
        run = conn.execute(
            "SELECT profile_name FROM profiles WHERE run_id = ?",
            ("run-20261223-120000-000000",),
        ).fetchone()
        self.assertEqual(run[0], "Sofia")
        row = conn.execute(
            "SELECT state, stop_reason, roses_sent, rose_status "
            "FROM runs WHERE run_id = ?",
            ("run-20261223-120000-000000",),
        ).fetchone()
        self.assertEqual((row[0], row[1], row[2], row[3]), (
            "completed", "limit_reached", None, None
        ))
        roses = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='roses'"
        ).fetchone()
        self.assertIsNotNone(roses)
        conn.close()

    def test_newer_schema_is_refused_without_modifying_file(self):
        self.artifacts.mkdir()
        path = self.artifacts / "hinge.db"
        newer = sqlite3.connect(str(path))
        newer.execute("CREATE TABLE sentinel(value TEXT)")
        newer.execute("PRAGMA user_version = 999")
        newer.commit()
        newer.close()
        before = path.read_bytes()
        before_mtime = path.stat().st_mtime_ns

        with self.assertRaises(db.SchemaVersionError):
            db.open_database(path, create=False)
        with self.assertRaises(db.SchemaVersionError):
            db.open_database(path, create=True)

        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(path.stat().st_mtime_ns, before_mtime)

    def test_unwritable_database_location_raises_database_error(self):
        blocked = Path(self.tmp.name) / "blocked"
        blocked.write_text("not a directory", encoding="utf-8")
        with self.assertRaises(db.DatabaseError):
            db.open_database(blocked / "hinge.db", create=True)

    def test_transaction_rollback_preserves_data_and_revision(self):
        path = self.artifacts / "hinge.db"
        conn = db.open_database(path, create=True)
        assert conn is not None
        with db.transaction(conn):
            conn.execute(
                "INSERT INTO runs(run_id, start_time, state) "
                "VALUES ('run-20261223-120000-000000', "
                "'2026-12-23T12:00:00', 'in_progress')"
            )
            db.bump_revision(conn)
        before_revision = db.current_revision(conn)

        with self.assertRaises(RuntimeError):
            with db.transaction(conn):
                conn.execute(
                    "INSERT INTO runs(run_id, start_time, state) "
                    "VALUES ('run-20261223-120000-000001', "
                    "'2026-12-23T12:00:00', 'in_progress')"
                )
                db.bump_revision(conn)
                raise RuntimeError("interrupted")

        self.assertEqual(db.current_revision(conn), before_revision)
        count = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        self.assertEqual(count, 1)
        conn.close()

    def test_committed_write_visible_to_second_connection_uncommitted_not(self):
        path = self.artifacts / "hinge.db"
        writer = db.open_database(path, create=True)
        reader = db.open_database(path, create=False, readonly=True)
        assert writer is not None and reader is not None

        with db.transaction(writer):
            writer.execute(
                "INSERT INTO runs(run_id, start_time, state) "
                "VALUES ('run-20261223-120000-000000', "
                "'2026-12-23T12:00:00', 'in_progress')"
            )
        with db.read_transaction(reader):
            self.assertEqual(
                reader.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1
            )

        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO runs(run_id, start_time, state) "
            "VALUES ('run-20261223-120000-000001', "
            "'2026-12-23T12:00:00', 'in_progress')"
        )
        with db.read_transaction(reader):
            self.assertEqual(
                reader.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1
            )
        writer.execute("COMMIT")
        with db.read_transaction(reader):
            self.assertEqual(
                reader.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 2
            )
        writer.close()
        reader.close()

    def test_threaded_writer_and_reader_see_committed_records(self):
        path = self.artifacts / "hinge.db"
        seed = db.open_database(path, create=True)
        assert seed is not None
        seed.close()
        errors: list[BaseException] = []

        def writer():
            try:
                conn = db.open_database(path, create=False)
                assert conn is not None
                for index in range(5):
                    with db.transaction(conn):
                        conn.execute(
                            "INSERT INTO runs(run_id, start_time, state) "
                            "VALUES (?, '2026-12-23T12:00:00', "
                            "'in_progress')",
                            (f"run-20261223-12000{index}-000000",),
                        )
                        db.bump_revision(conn)
                conn.close()
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        def reader():
            try:
                conn = db.open_database(path, create=False, readonly=True)
                assert conn is not None
                for _ in range(20):
                    with db.read_transaction(conn):
                        conn.execute("SELECT COUNT(*) FROM runs").fetchone()
                conn.close()
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        threads = [
            threading.Thread(target=writer),
            threading.Thread(target=reader),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        conn = db.open_database(path, create=False, readonly=True)
        assert conn is not None
        self.assertEqual(
            conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 5
        )
        conn.close()


if __name__ == "__main__":
    unittest.main()
