"""Persistence helpers for run/profile audit records and model cache rows."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Any, Mapping

from hinge_auto import db as db_mod

_STOP_NAME_RE = re.compile(
    r"^stop-(?P<reason>.+)-(?P<ts>\d{8}-\d{6}-\d{6})\.png$"
)
_TIMESTAMP_FORMAT = "%Y%m%d-%H%M%S-%f"


def parse_timestamp(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.strptime(text, _TIMESTAMP_FORMAT)
    except ValueError:
        return None


def run_start_time(run_id: str) -> str | None:
    parsed = db_mod.parse_run_id_start_time(run_id)
    return parsed.isoformat() if parsed is not None else None


def stop_info(screenshot_path: Any) -> tuple[datetime | None, str | None]:
    if not isinstance(screenshot_path, str) or not screenshot_path:
        return None, None
    from pathlib import Path

    match = _STOP_NAME_RE.match(Path(screenshot_path).name)
    if match is None:
        return None, None
    return parse_timestamp(match.group("ts")), match.group("reason")


def _as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_str(value: Any, default: str = "") -> str:
    return value if isinstance(value, str) else default


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _profile_columns(
    run_id: str, profile: Mapping[str, Any]
) -> tuple[Any, ...]:
    extraction = profile.get("extraction")
    extraction = extraction if isinstance(extraction, dict) else {}
    return (
        run_id,
        _as_int(profile.get("sequence")),
        _as_str(profile.get("profile_name")),
        _as_str(profile.get("status")) or "unknown",
        1 if extraction.get("complete") else 0,
        _as_int(extraction.get("scrolls")),
        db_mod.json_dumps(profile.get("qualification"))
        if profile.get("qualification") is not None
        else None,
        db_mod.json_dumps(profile.get("compatibility"))
        if profile.get("compatibility") is not None
        else None,
        db_mod.json_dumps(profile.get("ranking"))
        if profile.get("ranking") is not None
        else None,
        db_mod.json_dumps(profile.get("selected_prompt"))
        if profile.get("selected_prompt") is not None
        else None,
        db_mod.json_dumps(profile.get("prompts") or []),
        db_mod.json_dumps(profile.get("vitals") or []),
        profile.get("opener")
        if isinstance(profile.get("opener"), str)
        else None,
        profile.get("photo")
        if isinstance(profile.get("photo"), str) and profile.get("photo")
        else None,
    )


def _rose_columns(
    run_id: str, rose: Mapping[str, Any]
) -> tuple[Any, ...]:
    extraction = rose.get("extraction")
    extraction = extraction if isinstance(extraction, dict) else {}
    return (
        run_id,
        _as_int(rose.get("sequence"), 1) or 1,
        _as_str(rose.get("profile_name")),
        _optional_int(rose.get("card_index")),
        _as_str(rose.get("status")) or "unknown",
        1 if extraction.get("complete") else 0,
        _as_int(extraction.get("scrolls")),
        db_mod.json_dumps(rose.get("qualification"))
        if rose.get("qualification") is not None
        else None,
        db_mod.json_dumps(rose.get("selection"))
        if rose.get("selection") is not None
        else None,
        db_mod.json_dumps(rose.get("ranking"))
        if rose.get("ranking") is not None
        else None,
        db_mod.json_dumps(rose.get("selected_prompt"))
        if rose.get("selected_prompt") is not None
        else None,
        db_mod.json_dumps(rose.get("prompts") or []),
        db_mod.json_dumps(rose.get("vitals") or []),
        rose.get("opener")
        if isinstance(rose.get("opener"), str)
        else None,
    )


def insert_rose(
    conn: sqlite3.Connection,
    run_id: str,
    rose: Mapping[str, Any],
    *,
    ignore: bool = True,
) -> bool:
    """Insert one normalized Standout rose audit record; caller owns transaction."""
    before = conn.total_changes
    ensure_run_row(conn, run_id)
    verb = "INSERT OR IGNORE" if ignore else "INSERT"
    conn.execute(
        f"""
        {verb} INTO roses(
          run_id, sequence, profile_name, card_index, status,
          extraction_complete, extraction_scrolls, qualification_json,
          selection_json, ranking_json, selected_prompt_json, prompts_json,
          vitals_json, opener
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        _rose_columns(run_id, rose),
    )
    return conn.total_changes > before


def rose_from_row(row: sqlite3.Row) -> dict[str, Any]:
    rose: dict[str, Any] = {
        "sequence": _as_int(row["sequence"], 1),
        "profile_name": _as_str(row["profile_name"]),
        "card_index": _optional_int(row["card_index"]),
        "status": _as_str(row["status"]) or "unknown",
        "extraction": {
            "complete": bool(row["extraction_complete"]),
            "scrolls": _as_int(row["extraction_scrolls"]),
        },
        "vitals": db_mod.json_loads(row["vitals_json"], []) or [],
        "prompts": db_mod.json_loads(row["prompts_json"], []) or [],
        "qualification": db_mod.json_loads(row["qualification_json"]),
        "selection": db_mod.json_loads(row["selection_json"]),
        "ranking": db_mod.json_loads(row["ranking_json"]),
        "selected_prompt": db_mod.json_loads(row["selected_prompt_json"]),
        "opener": row["opener"] if isinstance(row["opener"], str) else None,
    }
    return rose


def ensure_run_row(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    start_time: str | None = None,
    log_path: str | None = None,
) -> bool:
    """Ensure an in-progress run row exists; caller owns transaction."""
    before = conn.total_changes
    conn.execute(
        "INSERT OR IGNORE INTO runs(run_id, start_time, state, log_path) "
        "VALUES (?, ?, 'in_progress', ?)",
        (run_id, run_start_time(run_id) or start_time, log_path),
    )
    return conn.total_changes > before


def insert_profile(
    conn: sqlite3.Connection,
    run_id: str,
    profile: Mapping[str, Any],
    *,
    ignore: bool = True,
) -> bool:
    """Insert one normalized profile audit record; caller owns transaction."""
    before = conn.total_changes
    ensure_run_row(conn, run_id)
    verb = "INSERT OR IGNORE" if ignore else "INSERT"
    conn.execute(
        f"""
        {verb} INTO profiles(
          run_id, sequence, profile_name, status,
          extraction_complete, extraction_scrolls,
          qualification_json, compatibility_json, ranking_json,
          selected_prompt_json, prompts_json, vitals_json, opener, photo
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        _profile_columns(run_id, profile),
    )
    changed = conn.total_changes > before
    return changed


def insert_run_record(
    conn: sqlite3.Connection,
    run_id: str,
    run_record: Mapping[str, Any],
    *,
    start_time: str | None = None,
    log_path: str | None = None,
    ignore: bool = False,
) -> bool:
    """Insert/update one final run audit record; caller owns transaction."""
    start = run_start_time(run_id) or start_time
    screenshot_path = run_record.get("screenshot_path")
    if not isinstance(screenshot_path, str):
        screenshot_path = None
    stop, fallback_reason = stop_info(screenshot_path)
    stop_time = stop.isoformat() if stop is not None else None
    stop_reason = run_record.get("stop_reason")
    if not isinstance(stop_reason, str) or not stop_reason:
        stop_reason = fallback_reason
    if log_path is None:
        raw_log_path = run_record.get("log_path")
        log_path = raw_log_path if isinstance(raw_log_path, str) else None
    values = (
        run_id,
        start,
        stop_time,
        stop_reason,
        _as_int(run_record.get("profiles_seen")),
        _as_int(run_record.get("qualified")),
        _as_int(run_record.get("skipped")),
        _as_int(run_record.get("likes_sent")),
        _optional_int(run_record.get("roses_sent")),
        _optional_str(run_record.get("rose_status")),
        _optional_int(run_record.get("rose_remaining")),
        _optional_int(run_record.get("rose_candidates_scanned")),
        _optional_int(run_record.get("rose_candidates_eligible")),
        screenshot_path,
        log_path,
    )
    before = conn.total_changes
    if ignore:
        conn.execute(
            """
            INSERT OR IGNORE INTO runs(
              run_id, start_time, stop_time, state, stop_reason,
              profiles_seen, qualified, skipped, likes_sent,
              roses_sent, rose_status, rose_remaining,
              rose_candidates_scanned, rose_candidates_eligible,
              screenshot_path, log_path
            ) VALUES (
              ?, ?, ?, 'completed', ?, ?, ?, ?, ?,
              ?, ?, ?, ?, ?, ?, ?
            )
            """,
            values,
        )
    else:
        conn.execute(
            """
            INSERT INTO runs(
              run_id, start_time, stop_time, state, stop_reason,
              profiles_seen, qualified, skipped, likes_sent,
              roses_sent, rose_status, rose_remaining,
              rose_candidates_scanned, rose_candidates_eligible,
              screenshot_path, log_path
            ) VALUES (
              ?, ?, ?, 'completed', ?, ?, ?, ?, ?,
              ?, ?, ?, ?, ?, ?, ?
            )
            ON CONFLICT(run_id) DO UPDATE SET
              start_time = COALESCE(runs.start_time, excluded.start_time),
              stop_time = excluded.stop_time,
              state = 'completed',
              stop_reason = excluded.stop_reason,
              profiles_seen = excluded.profiles_seen,
              qualified = excluded.qualified,
              skipped = excluded.skipped,
              likes_sent = excluded.likes_sent,
              roses_sent = COALESCE(excluded.roses_sent, runs.roses_sent),
              rose_status = COALESCE(excluded.rose_status, runs.rose_status),
              rose_remaining = COALESCE(
                excluded.rose_remaining, runs.rose_remaining
              ),
              rose_candidates_scanned = COALESCE(
                excluded.rose_candidates_scanned,
                runs.rose_candidates_scanned
              ),
              rose_candidates_eligible = COALESCE(
                excluded.rose_candidates_eligible,
                runs.rose_candidates_eligible
              ),
              screenshot_path = excluded.screenshot_path,
              log_path = COALESCE(excluded.log_path, runs.log_path)
            """,
            values,
        )
    return conn.total_changes > before


def profile_from_row(row: sqlite3.Row) -> dict[str, Any]:
    profile: dict[str, Any] = {
        "sequence": _as_int(row["sequence"]),
        "profile_name": _as_str(row["profile_name"]),
        "vitals": db_mod.json_loads(row["vitals_json"], []) or [],
        "prompts": db_mod.json_loads(row["prompts_json"], []) or [],
        "extraction": {
            "complete": bool(row["extraction_complete"]),
            "scrolls": _as_int(row["extraction_scrolls"]),
        },
        "qualification": db_mod.json_loads(row["qualification_json"]),
        "compatibility": db_mod.json_loads(row["compatibility_json"]),
        "ranking": db_mod.json_loads(row["ranking_json"]),
        "selected_prompt": db_mod.json_loads(row["selected_prompt_json"]),
        "opener": row["opener"] if isinstance(row["opener"], str) else None,
        "status": _as_str(row["status"]) or "unknown",
    }
    photo = row["photo"]
    if isinstance(photo, str) and photo.strip():
        profile["photo"] = photo.strip()
    return profile


def fetch_run_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT run_id, start_time, stop_time, state, stop_reason, "
            "profiles_seen, qualified, skipped, likes_sent, "
            "roses_sent, rose_status, rose_remaining, "
            "rose_candidates_scanned, rose_candidates_eligible, "
            "screenshot_path, log_path FROM runs"
        ).fetchall()
    )


def fetch_profiles_by_run(
    conn: sqlite3.Connection,
) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    rows = conn.execute(
        "SELECT run_id, sequence, profile_name, status, "
        "extraction_complete, extraction_scrolls, qualification_json, "
        "compatibility_json, ranking_json, selected_prompt_json, "
        "prompts_json, vitals_json, opener, photo "
        "FROM profiles ORDER BY run_id, sequence"
    ).fetchall()
    for row in rows:
        grouped.setdefault(row["run_id"], []).append(profile_from_row(row))
    return grouped


def fetch_roses_by_run(
    conn: sqlite3.Connection,
) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    rows = conn.execute(
        "SELECT run_id, sequence, profile_name, card_index, status, "
        "extraction_complete, extraction_scrolls, qualification_json, "
        "selection_json, ranking_json, selected_prompt_json, prompts_json, "
        "vitals_json, opener FROM roses ORDER BY run_id, sequence"
    ).fetchall()
    for row in rows:
        grouped.setdefault(row["run_id"], []).append(rose_from_row(row))
    return grouped


def delete_run_rows(conn: sqlite3.Connection, run_id: str) -> int:
    before = conn.total_changes
    conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
    return conn.total_changes - before


def cache_payload(
    conn: sqlite3.Connection, kind: str, key: str
) -> Any | None:
    row = conn.execute(
        "SELECT payload_json FROM model_cache WHERE kind = ? AND key = ?",
        (kind, key),
    ).fetchone()
    if row is None:
        return None
    return db_mod.json_loads(row["payload_json"])


def touch_cache_entry(conn: sqlite3.Connection, kind: str, key: str) -> None:
    conn.execute(
        "UPDATE model_cache SET last_used_at = ? "
        "WHERE kind = ? AND key = ?",
        (datetime.now().isoformat(timespec="seconds"), kind, key),
    )


def store_cache_entry(
    conn: sqlite3.Connection, kind: str, key: str, payload: Any
) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO model_cache(kind, key, payload_json, created_at, last_used_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(kind, key) DO UPDATE SET
          payload_json = excluded.payload_json,
          last_used_at = excluded.last_used_at
        """,
        (kind, key, db_mod.json_dumps(payload), now, now),
    )


def delete_cache_entry(conn: sqlite3.Connection, kind: str, key: str) -> bool:
    before = conn.total_changes
    conn.execute(
        "DELETE FROM model_cache WHERE kind = ? AND key = ?", (kind, key)
    )
    return conn.total_changes > before
