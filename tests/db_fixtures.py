"""Shared database fixture helpers for tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Iterable, Mapping

from hinge_auto import db as db_mod
from hinge_auto import stats, storage


def database_path(artifacts_dir: str | Path) -> Path:
    return db_mod.resolve_db_path(artifacts_dir)


def connect(artifacts_dir: str | Path) -> sqlite3.Connection:
    conn = db_mod.open_database(database_path(artifacts_dir), create=True)
    assert conn is not None
    return conn


def seed_records(
    artifacts_dir: str | Path,
    stamp: str,
    records: Iterable[Mapping[str, Any]],
) -> list[bool]:
    """Insert normalized profile/run records into the artifact database."""
    directory = Path(artifacts_dir)
    directory.mkdir(parents=True, exist_ok=True)
    run_id = f"run-{stamp}"
    conn = connect(directory)
    results: list[bool] = []
    try:
        with db_mod.transaction(conn):
            changed = False
            for record in records:
                kind = record.get("record")
                if kind == "profile":
                    normalized = stats._normalize_profile(record)
                    inserted = storage.insert_profile(
                        conn, run_id, normalized, ignore=True
                    )
                    results.append(inserted)
                    changed = changed or inserted
                elif kind == "rose":
                    normalized = stats._normalize_rose_record(record)
                    inserted = storage.insert_rose(
                        conn, run_id, normalized, ignore=True
                    )
                    results.append(inserted)
                    changed = changed or inserted
                elif kind == "run":
                    normalized = stats._normalize_run_record(record)
                    inserted = storage.insert_run_record(
                        conn, run_id, normalized, ignore=False
                    )
                    results.append(inserted)
                    changed = changed or inserted
                else:
                    results.append(False)
            if changed:
                db_mod.bump_revision(conn)
    finally:
        conn.close()
    return results


def seed_cache(
    artifacts_dir: str | Path,
    kind: str,
    key: str,
    payload: Any,
) -> None:
    conn = connect(artifacts_dir)
    try:
        with db_mod.transaction(conn):
            storage.store_cache_entry(conn, kind, key, payload)
            db_mod.bump_revision(conn)
    finally:
        conn.close()
