"""Read-only stats aggregation over SQLite live-run audit artifacts."""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from hinge_auto import db as db_mod
from hinge_auto import storage
from hinge_auto.vital_labels import canonical_vital_label
from hinge_auto.vitals import (
    build_vitals_stats,
    canonicalize_vitals_record,
    parse_height_cm,
)

_RUN_STEM_RE = re.compile(r"^run-(?P<ts>\d{8}-\d{6}-\d{6})$")
_STOP_NAME_RE = re.compile(
    r"^stop-(?P<reason>.+)-(?P<ts>\d{8}-\d{6}-\d{6})\.png$"
)
_TIMESTAMP_FORMAT = "%Y%m%d-%H%M%S-%f"


def _parse_timestamp(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.strptime(text, _TIMESTAMP_FORMAT)
    except ValueError:
        return None


def _parse_iso_timestamp(text: Any) -> datetime | None:
    if not isinstance(text, str) or not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _run_start_time(path: Path) -> datetime | None:
    match = _RUN_STEM_RE.match(path.stem)
    if match is None:
        return None
    return _parse_timestamp(match.group("ts"))


def _stop_info(screenshot_path: Any) -> tuple[datetime | None, str | None]:
    if not isinstance(screenshot_path, str) or not screenshot_path:
        return None, None
    match = _STOP_NAME_RE.match(Path(screenshot_path).name)
    if match is None:
        return None, None
    return _parse_timestamp(match.group("ts")), match.group("reason")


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


def _as_str_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, str)]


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


def _normalize_qualification(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    return {
        "source": _as_str(raw.get("source")),
        "verdict": _as_str(raw.get("verdict")),
        "cues": _as_str_list(raw.get("cues")),
        "evidence": _as_str_list(raw.get("evidence")),
        "reason": _as_str(raw.get("reason")),
    }


def _normalize_compatibility(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    return {
        "source": _as_str(raw.get("source")),
        "verdict": _as_str(raw.get("verdict")),
        "evidence": _as_str_list(raw.get("evidence")),
        "reason": _as_str(raw.get("reason")),
    }


def _unique_prompt_entries(
    entries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for entry in entries:
        key = (
            entry.get("kind", ""),
            entry.get("topic", ""),
            entry.get("answer", ""),
            tuple(entry.get("options") or ()),
            entry.get("photo_description", ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(entry)
    return unique


def _normalize_ranking(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    order: list[dict[str, Any]] = []
    raw_order = raw.get("order")
    if isinstance(raw_order, list):
        for item in raw_order:
            if not isinstance(item, dict):
                continue
            entry: dict[str, Any] = {
                "id": _as_str(item.get("id")),
                "kind": _as_str(item.get("kind")),
                "topic": _as_str(item.get("topic")),
            }
            answer = item.get("answer")
            if isinstance(answer, str):
                entry["answer"] = answer
            options = _as_str_list(item.get("options"))
            if options:
                entry["options"] = options
            photo_description = item.get("photo_description")
            if isinstance(photo_description, str):
                entry["photo_description"] = photo_description
            order.append(entry)
    return {
        "order": _unique_prompt_entries(order),
        "reason": _as_str(raw.get("reason")),
    }


def _normalize_prompts(raw: Any) -> list[dict[str, Any]]:
    prompts: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return prompts
    for item in raw:
        if not isinstance(item, dict):
            continue
        entry: dict[str, Any] = {
            "kind": _as_str(item.get("kind")),
            "topic": _as_str(item.get("topic")),
        }
        answer = item.get("answer")
        if isinstance(answer, str) and answer:
            entry["answer"] = answer
        options = _as_str_list(item.get("options"))
        if options:
            entry["options"] = options
        prompts.append(entry)
    return _unique_prompt_entries(prompts)


def _normalize_selected_prompt(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    answer = raw.get("answer")
    photo_description = raw.get("photo_description")
    return {
        "kind": _as_str(raw.get("kind")),
        "topic": _as_str(raw.get("topic")),
        "answer": answer if isinstance(answer, str) else None,
        "options": _as_str_list(raw.get("options")),
        "photo_description": (
            photo_description if isinstance(photo_description, str) else None
        ),
    }


def _normalize_profile(record: Mapping[str, Any]) -> dict[str, Any]:
    raw_vitals = record.get("vitals")
    vitals: list[dict[str, str]] = []
    if isinstance(raw_vitals, list):
        for vital in raw_vitals:
            if not isinstance(vital, dict):
                continue
            label = _as_str(vital.get("label"))
            value = _as_str(vital.get("value"))
            if canonical_vital_label(label) == "Height":
                height_cm = parse_height_cm(value)
                if height_cm is not None:
                    value = f"{height_cm} cm"
            vitals.append({"label": label, "value": value})
    raw_extraction = record.get("extraction")
    extraction = raw_extraction if isinstance(raw_extraction, dict) else {}
    opener = record.get("opener")
    qualification = _normalize_qualification(record.get("qualification"))
    compatibility = _normalize_compatibility(record.get("compatibility"))
    ranking = _normalize_ranking(record.get("ranking"))
    selected_prompt = _normalize_selected_prompt(record.get("selected_prompt"))
    if ranking is not None and selected_prompt is not None:
        for entry in ranking["order"]:
            if (
                entry.get("kind") != selected_prompt.get("kind")
                or entry.get("topic") != selected_prompt.get("topic")
            ):
                continue
            if (
                "answer" not in entry
                and selected_prompt.get("answer") is not None
            ):
                entry["answer"] = selected_prompt["answer"]
            if not entry.get("options") and selected_prompt.get("options"):
                entry["options"] = list(selected_prompt["options"])
            if (
                "photo_description" not in entry
                and selected_prompt.get("photo_description") is not None
            ):
                entry["photo_description"] = selected_prompt[
                    "photo_description"
                ]
    raw_photo = record.get("photo")
    photo = (
        raw_photo.strip()
        if isinstance(raw_photo, str) and raw_photo.strip()
        else None
    )
    profile = {
        "sequence": _as_int(record.get("sequence")),
        "profile_name": _as_str(record.get("profile_name")),
        "vitals": vitals,
        "prompts": _normalize_prompts(record.get("prompts")),
        "extraction": {
            "complete": bool(extraction.get("complete", False)),
            "scrolls": _as_int(extraction.get("scrolls")),
        },
        "qualification": qualification,
        "compatibility": compatibility,
        "ranking": ranking,
        "selected_prompt": selected_prompt,
        "opener": opener if isinstance(opener, str) else None,
        "status": _as_str(record.get("status")) or "unknown",
    }
    if photo is not None:
        profile["photo"] = photo
    return profile


def _normalize_selection(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    raw_count = raw.get("candidate_count")
    candidate_count = (
        _as_int(raw_count)
        if isinstance(raw_count, (int, str)) and not isinstance(raw_count, bool)
        else 0
    )
    return {
        "selected_id": _as_str(raw.get("selected_id")),
        "order": _as_str_list(raw.get("order")),
        "evidence": _as_str_list(raw.get("evidence")),
        "reason": _as_str(raw.get("reason")),
        "candidate_count": candidate_count,
    }


def _normalize_rose_record(record: Mapping[str, Any]) -> dict[str, Any]:
    base = _normalize_profile(
        {**record, "sequence": record.get("sequence", 1)}
    )
    raw_card_index = record.get("card_index")
    card_index = (
        _as_int(raw_card_index)
        if isinstance(raw_card_index, int) and not isinstance(raw_card_index, bool)
        else None
    )
    return {
        "sequence": base["sequence"] or 1,
        "profile_name": base["profile_name"],
        "card_index": card_index,
        "status": base["status"] or "unknown",
        "extraction": base["extraction"],
        "vitals": base["vitals"],
        "prompts": base["prompts"],
        "qualification": base["qualification"],
        "selection": _normalize_selection(record.get("selection")),
        "ranking": base["ranking"],
        "selected_prompt": base["selected_prompt"],
        "opener": base["opener"],
    }


def resolve_profile_photo(
    artifacts_dir: str | Path, photo: Any
) -> Path | None:
    """Resolve a recorded thumbnail path safely inside artifacts_dir."""
    if not isinstance(photo, str) or not photo.strip():
        return None
    raw = photo.strip()
    if "\x00" in raw:
        return None
    candidate = Path(raw)
    if candidate.is_absolute():
        return None
    if any(part == ".." for part in candidate.parts):
        return None
    try:
        root = Path(artifacts_dir).resolve(strict=False)
        resolved = (root / candidate).resolve(strict=False)
        resolved.relative_to(root)
        if not resolved.is_file() or not os.access(resolved, os.R_OK):
            return None
        return resolved
    except (OSError, RuntimeError, ValueError):
        return None


class RunDeleteError(Exception):
    """Base error for a run deletion request."""


class RunNotFoundError(RunDeleteError):
    """The requested run does not exist or its identifier is invalid."""


class RunInProgressError(RunDeleteError):
    """The run has no final run record and cannot be deleted."""


class RunDeleteFailure(RunDeleteError):
    """Deleting a run's artifacts failed."""


def _resolve_run_log(artifacts_dir: str | Path, run_id: str) -> Path | None:
    if not isinstance(run_id, str) or not _RUN_STEM_RE.match(run_id):
        return None
    root = Path(artifacts_dir).resolve(strict=False)
    candidate = root / f"{run_id}.jsonl"
    try:
        if candidate.is_symlink() or candidate.parent.resolve(strict=False) != root:
            return None
        resolved = candidate.resolve(strict=False)
        if resolved.parent != root or resolved.name != f"{run_id}.jsonl":
            return None
        if not resolved.is_file():
            return None
        return resolved
    except (OSError, RuntimeError):
        return None


def _resolve_stop_screenshot(
    artifacts_dir: str | Path, screenshot_path: Any
) -> Path | None:
    if not isinstance(screenshot_path, str) or not screenshot_path.strip():
        return None
    if "\x00" in screenshot_path:
        return None
    raw_path = Path(screenshot_path)
    if any(part == ".." for part in raw_path.parts):
        return None
    if not _STOP_NAME_RE.match(raw_path.name):
        return None
    root = Path(artifacts_dir).resolve(strict=False)
    candidates: list[Path] = []
    if raw_path.is_absolute():
        candidates.append(raw_path)
    else:
        candidates.extend(
            [
                root / raw_path,
                root.parent / raw_path,
                Path.cwd() / raw_path,
            ]
        )
    for candidate in candidates:
        try:
            if candidate.is_symlink():
                continue
            if candidate.parent.resolve(strict=False) != root:
                continue
            if not candidate.is_file():
                continue
            resolved = candidate.resolve(strict=False)
            if resolved.parent != root or not resolved.is_file():
                continue
            return resolved
        except (OSError, RuntimeError):
            continue
    return None


def _resolve_profile_photo_dir(
    artifacts_dir: str | Path, run_id: str
) -> Path | None:
    if not isinstance(run_id, str) or not _RUN_STEM_RE.match(run_id):
        return None
    root = Path(artifacts_dir).resolve(strict=False)
    photos_root = root / "profile-photos"
    candidate = photos_root / run_id
    try:
        if photos_root.is_symlink() or not photos_root.is_dir():
            return None
        resolved_photos_root = photos_root.resolve(strict=False)
        if resolved_photos_root != photos_root or resolved_photos_root.parent != root:
            return None
        if candidate.is_symlink():
            return None
        if candidate.parent.resolve(strict=False) != resolved_photos_root:
            return None
        resolved = candidate.resolve(strict=False)
        if resolved.parent != resolved_photos_root:
            return None
        if not resolved.is_relative_to(root) or not resolved.is_dir():
            return None
        return resolved
    except (OSError, RuntimeError, ValueError):
        return None


def _normalize_run_record(record: Mapping[str, Any]) -> dict[str, Any]:
    rose_status = record.get("rose_status")
    return {
        "profiles_seen": _as_int(record.get("profiles_seen")),
        "qualified": _as_int(record.get("qualified")),
        "skipped": _as_int(record.get("skipped")),
        "likes_sent": _as_int(record.get("likes_sent")),
        "roses_sent": _optional_int(record.get("roses_sent")),
        "rose_status": rose_status if isinstance(rose_status, str) else None,
        "rose_remaining": _optional_int(record.get("rose_remaining")),
        "rose_candidates_scanned": _optional_int(
            record.get("rose_candidates_scanned")
        ),
        "rose_candidates_eligible": _optional_int(
            record.get("rose_candidates_eligible")
        ),
        "stop_reason": (
            record.get("stop_reason")
            if isinstance(record.get("stop_reason"), str)
            else None
        ),
        "screenshot_path": (
            record.get("screenshot_path")
            if isinstance(record.get("screenshot_path"), str)
            else None
        ),
        "log_path": (
            record.get("log_path")
            if isinstance(record.get("log_path"), str)
            else None
        ),
    }


def _parse_file(path: Path) -> dict[str, Any] | None:
    profiles: list[dict[str, Any]] = []
    run_record: dict[str, Any] | None = None
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if not isinstance(record, dict):
                    continue
                kind = record.get("record")
                if kind == "profile":
                    profiles.append(_normalize_profile(record))
                elif kind == "run":
                    run_record = _normalize_run_record(record)
    except OSError:
        return None
    return {"profiles": profiles, "run_record": run_record}


def _profile_counts(profiles: list[dict[str, Any]]) -> dict[str, int]:
    qualified = sum(
        1
        for profile in profiles
        if (profile.get("qualification") or {}).get("verdict") == "in_campania"
    )
    skipped = sum(1 for profile in profiles if profile.get("status") == "skipped")
    likes_sent = sum(1 for profile in profiles if profile.get("status") == "sent")
    return {
        "profiles_seen": len(profiles),
        "qualified": qualified,
        "skipped": skipped,
        "likes_sent": likes_sent,
    }


def _build_run(
    path: Path,
    parsed: Mapping[str, Any],
    *,
    now: datetime,
) -> dict[str, Any]:
    profiles = sorted(
        (dict(profile) for profile in parsed.get("profiles", [])),
        key=lambda profile: profile.get("sequence", 0),
    )
    run_record = parsed.get("run_record")
    start = _run_start_time(path)
    screenshot_path = run_record.get("screenshot_path") if run_record else None
    stop, fallback_reason = _stop_info(screenshot_path)

    if run_record is not None:
        state = "completed"
        stop_reason = run_record.get("stop_reason") or fallback_reason
        summary = {
            "profiles_seen": run_record.get("profiles_seen", 0),
            "qualified": run_record.get("qualified", 0),
            "skipped": run_record.get("skipped", 0),
            "likes_sent": run_record.get("likes_sent", 0),
        }
        if start is not None and stop is not None:
            duration = max(0.0, (stop - start).total_seconds())
        else:
            duration = None
    else:
        state = "in_progress"
        stop_reason = None
        summary = None
        duration = (
            max(0.0, (now - start).total_seconds()) if start is not None else None
        )

    counts = _profile_counts(profiles)
    summary_mismatch = summary is not None and summary != counts
    return {
        "run_id": path.stem,
        "log_file": path.name,
        "start_time": start.isoformat() if start is not None else None,
        "stop_time": stop.isoformat() if stop is not None else None,
        "duration_seconds": duration,
        "state": state,
        "stop_reason": stop_reason,
        "summary": summary,
        "roses_sent": 0,
        "rose_status": "not_attempted",
        "rose_remaining": None,
        "rose_candidates_scanned": 0,
        "rose_candidates_eligible": 0,
        "rose": None,
        "screenshot_path": screenshot_path,
        "log_path": run_record.get("log_path") if run_record else None,
        "profile_counts": counts,
        "summary_mismatch": summary_mismatch,
        "profiles": profiles,
    }


def summarize_run(run: Mapping[str, Any]) -> dict[str, Any]:
    """Return run metadata without per-profile or rose detail records."""
    return {
        key: value
        for key, value in run.items()
        if key not in ("profiles", "rose", "_summary_roses_sent")
    }


def redact_profile(profile: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of a profile with its name masked and opener removed."""
    cleaned = dict(profile)
    sequence = cleaned.get("sequence")
    cleaned["profile_name"] = f"Profile {sequence}" if sequence else "Profile"
    cleaned["opener"] = None
    cleaned.pop("photo", None)
    cleaned.pop("photo_url", None)
    compatibility = cleaned.get("compatibility")
    if isinstance(compatibility, dict):
        redacted_compatibility = dict(compatibility)
        redacted_compatibility.pop("evidence", None)
        redacted_compatibility.pop("reason", None)
        cleaned["compatibility"] = redacted_compatibility
    return cleaned


def redact_rose(rose: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of a rose record with identifying prose removed."""
    cleaned = dict(rose)
    cleaned["profile_name"] = "Rose profile"
    cleaned["opener"] = None
    selection = cleaned.get("selection")
    if isinstance(selection, dict):
        redacted_selection = dict(selection)
        redacted_selection.pop("evidence", None)
        redacted_selection.pop("reason", None)
        cleaned["selection"] = redacted_selection
    return cleaned


def redact_run(run: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of a run with profile names masked and openers removed."""
    redacted = dict(run)
    redacted["profiles"] = [
        redact_profile(profile) for profile in run.get("profiles", [])
    ]
    rose = run.get("rose")
    if isinstance(rose, dict):
        redacted["rose"] = redact_rose(rose)
    return redacted


class StatsScanner:
    """DATABASE-backed scanner preserving the live-run stats API."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        *,
        db_path: str | Path | None = None,
    ) -> None:
        self.artifacts_dir = Path(artifacts_dir)
        self.db_path = db_mod.resolve_db_path(self.artifacts_dir, db_path)
        self._cache: dict[str, tuple[tuple[int, int], dict[str, Any]]] = {}
        self._revision = ""
        self._lock = threading.Lock()

    def _load_database(
        self, current_now: datetime
    ) -> tuple[list[dict[str, Any]], str]:
        conn = db_mod.open_database(
            self.db_path, create=False, readonly=True
        )
        if conn is None:
            return [], "rev-missing"
        try:
            with db_mod.read_transaction(conn):
                revision = db_mod.current_revision(conn)
                run_rows = storage.fetch_run_rows(conn)
                profiles_by_run = storage.fetch_profiles_by_run(conn)
                roses_by_run = storage.fetch_roses_by_run(conn)
        finally:
            conn.close()
        runs: list[dict[str, Any]] = []
        for row in run_rows:
            run_id = row["run_id"]
            profiles = sorted(
                (
                    canonicalize_vitals_record(profile)
                    for profile in profiles_by_run.get(run_id, [])
                ),
                key=lambda profile: profile.get("sequence", 0),
            )
            start_time = row["start_time"]
            stop_time = row["stop_time"]
            state = row["state"]
            stop_reason = row["stop_reason"]
            screenshot_path = row["screenshot_path"]
            log_path = row["log_path"]
            start = _parse_iso_timestamp(start_time)
            stop = _parse_iso_timestamp(stop_time)
            if state == "completed":
                summary = {
                    "profiles_seen": _as_int(row["profiles_seen"]),
                    "qualified": _as_int(row["qualified"]),
                    "skipped": _as_int(row["skipped"]),
                    "likes_sent": _as_int(row["likes_sent"]),
                }
                if start is not None and stop is not None:
                    duration = max(0.0, (stop - start).total_seconds())
                else:
                    duration = None
            else:
                state = "in_progress"
                summary = None
                stop_time = None
                stop_reason = None
                duration = (
                    max(0.0, (current_now - start).total_seconds())
                    if start is not None
                    else None
                )
            counts = _profile_counts(profiles)
            summary_mismatch = summary is not None and summary != counts
            log_file = (
                Path(log_path).name
                if isinstance(log_path, str) and log_path
                else None
            )
            rose_records = roses_by_run.get(run_id, [])
            rose = (
                canonicalize_vitals_record(
                    _normalize_rose_record(rose_records[0])
                )
                if rose_records
                else None
            )
            stored_roses_sent = _optional_int(row["roses_sent"])
            stored_rose_status = row["rose_status"]
            if stored_roses_sent is not None:
                roses_sent = stored_roses_sent
            else:
                roses_sent = sum(
                    1
                    for record in rose_records
                    if record.get("status") == "sent"
                )
            if isinstance(stored_rose_status, str) and stored_rose_status:
                rose_status = stored_rose_status
            elif rose is not None:
                rose_status = (
                    "sent" if rose.get("status") == "sent" else "failed"
                )
            else:
                rose_status = "not_attempted"
            runs.append(
                {
                    "run_id": run_id,
                    "log_file": log_file,
                    "start_time": start_time,
                    "stop_time": stop_time,
                    "duration_seconds": duration,
                    "state": state,
                    "stop_reason": stop_reason,
                    "summary": summary,
                    "_summary_roses_sent": stored_roses_sent or 0,
                    "roses_sent": roses_sent,
                    "rose_status": rose_status,
                    "rose_remaining": _optional_int(row["rose_remaining"]),
                    "rose_candidates_scanned": _optional_int(
                        row["rose_candidates_scanned"]
                    )
                    or 0,
                    "rose_candidates_eligible": _optional_int(
                        row["rose_candidates_eligible"]
                    )
                    or 0,
                    "rose": rose,
                    "screenshot_path": screenshot_path,
                    "log_path": log_path,
                    "profile_counts": counts,
                    "summary_mismatch": summary_mismatch,
                    "profiles": profiles,
                }
            )
        runs.sort(
            key=lambda run: (run.get("start_time") or "", run.get("run_id") or ""),
            reverse=True,
        )
        return runs, revision

    def _scan_locked(
        self, current_now: datetime
    ) -> tuple[list[dict[str, Any]], str]:
        runs, revision = self._load_database(current_now)
        self._revision = revision
        return runs, revision

    def scan(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        current_now = now if now is not None else datetime.now()
        with self._lock:
            runs, _ = self._scan_locked(current_now)
        return runs

    def snapshot(
        self, *, now: datetime | None = None
    ) -> tuple[list[dict[str, Any]], str]:
        current_now = now if now is not None else datetime.now()
        with self._lock:
            return self._scan_locked(current_now)

    def list_runs(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        return [summarize_run(run) for run in self.scan(now=now)]

    def get_run(
        self, run_id: str, *, now: datetime | None = None
    ) -> dict[str, Any] | None:
        for run in self.scan(now=now):
            if run["run_id"] == run_id:
                return run
        return None

    def delete_run(
        self, run_id: str, *, now: datetime | None = None
    ) -> None:
        del now
        if not isinstance(run_id, str) or not _RUN_STEM_RE.match(run_id):
            raise RunNotFoundError(run_id)
        conn = db_mod.open_database(self.db_path, create=False, readonly=False)
        if conn is None:
            raise RunNotFoundError(run_id)
        try:
            with db_mod.read_transaction(conn):
                row = conn.execute(
                    "SELECT state, screenshot_path FROM runs WHERE run_id = ?",
                    (run_id,),
                ).fetchone()
            if row is None:
                raise RunNotFoundError(run_id)
            if row["state"] != "completed":
                raise RunInProgressError(run_id)
            screenshot = _resolve_stop_screenshot(
                self.artifacts_dir, row["screenshot_path"]
            )
            photo_dir = _resolve_profile_photo_dir(self.artifacts_dir, run_id)
            try:
                if screenshot is not None:
                    screenshot.unlink()
                if photo_dir is not None:
                    shutil.rmtree(photo_dir)
            except OSError as exc:
                raise RunDeleteFailure(str(exc)) from exc
            try:
                with db_mod.transaction(conn):
                    storage.delete_run_rows(conn, run_id)
                    db_mod.bump_revision(conn)
            except Exception as exc:
                raise RunDeleteFailure(str(exc)) from exc
        finally:
            conn.close()

    def get_stats(
        self,
        *,
        now: datetime | None = None,
        sender: Any = None,
        redact: bool = False,
    ) -> dict[str, Any]:
        current_now = now if now is not None else datetime.now()
        runs = self.scan(now=current_now)

        completed = sum(1 for run in runs if run["state"] == "completed")
        in_progress = sum(1 for run in runs if run["state"] == "in_progress")
        all_profiles = [
            profile for run in runs for profile in run.get("profiles", [])
        ]
        counts = _profile_counts(all_profiles)

        summary_totals = {
            "profiles_seen": sum(
                (run.get("summary") or {}).get("profiles_seen", 0) for run in runs
            ),
            "qualified": sum(
                (run.get("summary") or {}).get("qualified", 0) for run in runs
            ),
            "skipped": sum(
                (run.get("summary") or {}).get("skipped", 0) for run in runs
            ),
            "likes_sent": sum(
                (run.get("summary") or {}).get("likes_sent", 0) for run in runs
            ),
        }

        statuses: Counter[str] = Counter()
        verdicts: Counter[str] = Counter()
        prompt_kinds: Counter[str] = Counter()
        stop_reasons: Counter[str] = Counter()
        compatibility_verdicts: Counter[str] = Counter()
        compatibility_sources: Counter[str] = Counter()
        rose_statuses: Counter[str] = Counter()
        roses_sent_total = 0
        summary_roses_sent = 0
        for run in runs:
            if run.get("stop_reason"):
                stop_reasons[run["stop_reason"]] += 1
            rose_statuses[run.get("rose_status") or "not_attempted"] += 1
            rose = run.get("rose")
            if isinstance(rose, dict) and rose.get("status") == "sent":
                roses_sent_total += 1
            summary_roses_sent += _as_int(
                run.get("_summary_roses_sent", 0)
            )
        for profile in all_profiles:
            statuses[profile.get("status") or "unknown"] += 1
            qualification = profile.get("qualification")
            verdict = (
                qualification.get("verdict")
                if isinstance(qualification, dict)
                else None
            )
            verdicts[verdict or "not_reached"] += 1
            compatibility = profile.get("compatibility")
            compatibility_verdict = (
                compatibility.get("verdict")
                if isinstance(compatibility, dict)
                else None
            )
            compatibility_source = (
                compatibility.get("source")
                if isinstance(compatibility, dict)
                else None
            )
            compatibility_verdicts[
                compatibility_verdict or "not_reached"
            ] += 1
            compatibility_sources[
                compatibility_source or "not_reached"
            ] += 1
            selected = profile.get("selected_prompt")
            kind = selected.get("kind") if isinstance(selected, dict) else None
            prompt_kinds[kind or "none"] += 1

        scrolls = [
            profile.get("extraction", {}).get("scrolls", 0)
            for profile in all_profiles
        ]
        complete = sum(
            1
            for profile in all_profiles
            if profile.get("extraction", {}).get("complete")
        )
        total_profiles = len(all_profiles)

        extraction = {
            "complete": complete,
            "incomplete": total_profiles - complete,
            "complete_rate": complete / total_profiles if total_profiles else None,
            "average_scrolls": sum(scrolls) / len(scrolls) if scrolls else None,
        }
        vitals = build_vitals_stats(
            all_profiles,
            runs=runs,
            sender=sender,
            redact=redact,
        )

        return {
            "generated_at": current_now.isoformat(timespec="seconds"),
            "totals": {
                "runs": len(runs),
                "completed_runs": completed,
                "in_progress_runs": in_progress,
                **counts,
                "summary_profiles_seen": summary_totals["profiles_seen"],
                "summary_qualified": summary_totals["qualified"],
                "summary_skipped": summary_totals["skipped"],
                "summary_likes_sent": summary_totals["likes_sent"],
                "roses_sent": roses_sent_total,
                "summary_roses_sent": summary_roses_sent,
            },
            "extraction": extraction,
            "vitals": vitals,
            "breakdowns": {
                "run_states": {"completed": completed, "in_progress": in_progress},
                "stop_reasons": dict(sorted(stop_reasons.items())),
                "profile_statuses": dict(sorted(statuses.items())),
                "qualification_verdicts": dict(sorted(verdicts.items())),
                "compatibility_verdicts": dict(
                    sorted(compatibility_verdicts.items())
                ),
                "compatibility_sources": dict(
                    sorted(compatibility_sources.items())
                ),
                "rose_statuses": dict(sorted(rose_statuses.items())),
                "prompt_kinds": dict(sorted(prompt_kinds.items())),
            },
            "runs": [summarize_run(run) for run in runs],
        }
