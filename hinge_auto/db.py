"""SQLite artifact database: schema, migrations, pragmas, and transactions."""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Mapping

DEFAULT_DB_FILENAME = "hinge.db"
SCHEMA_VERSION = 2
DB_PATH_ENV = "HINGE_DB_PATH"
_TIMESTAMP_FORMAT = "%Y%m%d-%H%M%S-%f"
_RUN_ID_RE = re.compile(r"^run-(?P<ts>\d{8}-\d{6}-\d{6})$")

_MIGRATION_V1 = """
CREATE TABLE IF NOT EXISTS artifact_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

INSERT OR IGNORE INTO artifact_meta(key, value) VALUES('revision', '0');

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  start_time TEXT,
  stop_time TEXT,
  state TEXT NOT NULL,
  stop_reason TEXT,
  profiles_seen INTEGER,
  qualified INTEGER,
  skipped INTEGER,
  likes_sent INTEGER,
  screenshot_path TEXT,
  log_path TEXT
);

CREATE TABLE IF NOT EXISTS profiles (
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL,
  profile_name TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'unknown',
  extraction_complete INTEGER NOT NULL DEFAULT 0,
  extraction_scrolls INTEGER NOT NULL DEFAULT 0,
  qualification_json TEXT,
  compatibility_json TEXT,
  ranking_json TEXT,
  selected_prompt_json TEXT,
  prompts_json TEXT NOT NULL DEFAULT '[]',
  vitals_json TEXT NOT NULL DEFAULT '[]',
  opener TEXT,
  photo TEXT,
  PRIMARY KEY (run_id, sequence)
);

CREATE TABLE IF NOT EXISTS model_cache (
  kind TEXT NOT NULL,
  key TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  last_used_at TEXT,
  PRIMARY KEY (kind, key)
);

CREATE INDEX IF NOT EXISTS profiles_status_idx ON profiles(status);
CREATE INDEX IF NOT EXISTS runs_start_time_idx ON runs(start_time);
"""

_MIGRATION_V2 = """
ALTER TABLE runs ADD COLUMN roses_sent INTEGER;
ALTER TABLE runs ADD COLUMN rose_status TEXT;
ALTER TABLE runs ADD COLUMN rose_remaining INTEGER;
ALTER TABLE runs ADD COLUMN rose_candidates_scanned INTEGER;
ALTER TABLE runs ADD COLUMN rose_candidates_eligible INTEGER;

CREATE TABLE IF NOT EXISTS roses (
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL DEFAULT 1,
  profile_name TEXT NOT NULL DEFAULT '',
  card_index INTEGER,
  status TEXT NOT NULL DEFAULT 'unknown',
  extraction_complete INTEGER NOT NULL DEFAULT 0,
  extraction_scrolls INTEGER NOT NULL DEFAULT 0,
  qualification_json TEXT,
  selection_json TEXT,
  ranking_json TEXT,
  selected_prompt_json TEXT,
  prompts_json TEXT NOT NULL DEFAULT '[]',
  vitals_json TEXT NOT NULL DEFAULT '[]',
  opener TEXT,
  PRIMARY KEY (run_id, sequence)
);
"""

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (1, _MIGRATION_V1),
    (2, _MIGRATION_V2),
)


class SchemaVersionError(RuntimeError):
    """The artifact database has a newer schema than this code supports."""


class DatabaseError(RuntimeError):
    """The artifact database could not be opened or initialized."""


def resolve_db_path(
    artifacts_dir: str | os.PathLike[str],
    db_path: str | os.PathLike[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Path:
    """Resolve the artifact database path with explicit arg > env > default."""
    if db_path is not None and str(db_path).strip():
        return Path(db_path).expanduser()
    env = os.environ if environ is None else environ
    env_value = env.get(DB_PATH_ENV)
    if isinstance(env_value, str) and env_value.strip():
        return Path(env_value.strip()).expanduser()
    return Path(artifacts_dir).expanduser() / DEFAULT_DB_FILENAME


def parse_run_id_start_time(run_id: str) -> datetime | None:
    if not isinstance(run_id, str):
        return None
    match = _RUN_ID_RE.match(run_id)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group("ts"), _TIMESTAMP_FORMAT)
    except ValueError:
        return None


def run_id_for_timestamp(timestamp: str) -> str:
    return f"run-{timestamp}"


def ensure_schema(conn: sqlite3.Connection) -> int:
    """Create or upgrade the schema; refuse newer unsupported versions."""
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version > SCHEMA_VERSION:
        raise SchemaVersionError(
            f"artifact database schema version {version} is newer than "
            f"supported version {SCHEMA_VERSION}"
        )
    if version < SCHEMA_VERSION:
        for target, sql in MIGRATIONS:
            if target <= version:
                continue
            try:
                conn.executescript(
                    "BEGIN IMMEDIATE;\n"
                    f"{sql}\n"
                    f"PRAGMA user_version = {target};\n"
                    "COMMIT;\n"
                )
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            version = target
    return version


def open_database(
    path: str | os.PathLike[str] | Path,
    *,
    create: bool = False,
    readonly: bool = False,
) -> sqlite3.Connection | None:
    """Open the artifact database, optionally creating/migrating it.

    Returns ``None`` when ``create`` is false and the file does not exist.
    Read connections are marked ``query_only`` after any supported schema
    upgrade so application reads cannot mutate stored records.
    """
    db_path = Path(path)
    if not create and not db_path.is_file():
        return None
    try:
        if create:
            db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(db_path),
            timeout=5.0,
            isolation_level=None,
        )
    except (sqlite3.Error, OSError) as exc:
        raise DatabaseError(
            f"could not open artifact database {db_path}: {exc}"
        ) from exc
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA foreign_keys = ON")
        ensure_schema(conn)
        if create:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
        if readonly:
            conn.execute("PRAGMA query_only = ON")
    except Exception:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Short write transaction serialized with other writers."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    else:
        conn.execute("COMMIT")


@contextmanager
def read_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Consistent deferred read snapshot."""
    conn.execute("BEGIN")
    try:
        yield conn
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    else:
        conn.execute("COMMIT")


def bump_revision(conn: sqlite3.Connection) -> str:
    """Increment the artifact revision within the caller's transaction."""
    conn.execute(
        "INSERT INTO artifact_meta(key, value) VALUES('revision', '1') "
        "ON CONFLICT(key) DO UPDATE SET "
        "value = CAST(CAST(artifact_meta.value AS INTEGER) + 1 AS TEXT)"
    )
    row = conn.execute(
        "SELECT value FROM artifact_meta WHERE key = 'revision'"
    ).fetchone()
    value = str(row[0]) if row is not None else "0"
    return f"rev-{value}"


def current_revision(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT value FROM artifact_meta WHERE key = 'revision'"
    ).fetchone()
    value = str(row[0]) if row is not None else "0"
    return f"rev-{value}"


def json_dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def json_loads(value: str | None, default: Any = None) -> Any:
    import json

    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default
