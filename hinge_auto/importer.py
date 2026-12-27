"""Idempotent import of legacy JSONL logs and model-cache JSON files."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hinge_auto import compatibility as compatibility_mod
from hinge_auto import db as db_mod
from hinge_auto import openers as openers_mod
from hinge_auto import ranker as ranker_mod
from hinge_auto import stats, storage

_KEY_RE = re.compile(r"^[0-9a-f]{64}$")
_CACHE_KINDS = ("ranking", "opener", "compatibility")


@dataclass
class ImportReport:
    runs_imported: int = 0
    profiles_imported: int = 0
    cache_imported: int = 0
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)

    def format_summary(self) -> str:
        return (
            f"Imported runs: {self.runs_imported} | "
            f"profiles: {self.profiles_imported} | "
            f"cache entries: {self.cache_imported} | "
            f"skipped: {self.skipped}"
        )


def _parse_log_file(
    path: Path, report: ImportReport
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    profiles: list[dict[str, Any]] = []
    run_record: dict[str, Any] | None = None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        report.skipped += 1
        report.warnings.append(f"warning: could not read {path}: {exc}")
        return [], None
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            record = json.loads(stripped)
        except (json.JSONDecodeError, ValueError):
            report.skipped += 1
            report.warnings.append(
                f"warning: skipped malformed line {path}:{line_number}"
            )
            continue
        if not isinstance(record, dict):
            report.skipped += 1
            report.warnings.append(
                f"warning: skipped non-object record {path}:{line_number}"
            )
            continue
        kind = record.get("record")
        if kind == "profile":
            profiles.append(stats._normalize_profile(record))
        elif kind == "run":
            run_record = stats._normalize_run_record(record)
        else:
            report.skipped += 1
            report.warnings.append(
                f"warning: skipped unsupported record {path}:{line_number}"
            )
    return profiles, run_record


def _validate_cache_payload(kind: str, data: Any) -> bool:
    try:
        raw = json.dumps(data, ensure_ascii=False)
        if kind == "opener":
            openers_mod.parse_opener_response(raw)
        elif kind == "compatibility":
            compatibility_mod.parse_compatibility_response(raw)
        elif kind == "ranking":
            if not isinstance(data, dict):
                return False
            order = data.get("order")
            if not isinstance(order, list) or not all(
                isinstance(item, str) and item.strip() for item in order
            ):
                return False
            ranker_mod.parse_ranking_result(raw, order)
        else:
            return False
    except (
        TypeError,
        ValueError,
        ranker_mod.InvalidRankingResult,
        openers_mod.InvalidOpenerResponse,
        compatibility_mod.InvalidCompatibilityResult,
    ):
        return False
    return True


def _import_logs(
    conn: Any, artifacts_dir: Path, report: ImportReport
) -> None:
    paths = sorted(
        path
        for path in artifacts_dir.glob("run-*.jsonl")
        if path.is_file()
    )
    for path in paths:
        run_id = path.stem
        profiles, run_record = _parse_log_file(path, report)
        if run_record is None and not profiles:
            continue
        with db_mod.transaction(conn):
            run_existed = (
                conn.execute(
                    "SELECT 1 FROM runs WHERE run_id = ?", (run_id,)
                ).fetchone()
                is not None
            )
            start_time = storage.run_start_time(run_id)
            log_path = str(path)
            if run_record is not None:
                recorded_log_path = run_record.get("log_path")
                if isinstance(recorded_log_path, str) and recorded_log_path:
                    log_path = recorded_log_path
                storage.insert_run_record(
                    conn,
                    run_id,
                    run_record,
                    start_time=start_time,
                    log_path=log_path,
                    ignore=True,
                )
            else:
                storage.ensure_run_row(
                    conn,
                    run_id,
                    start_time=start_time,
                    log_path=log_path,
                )
            inserted_profiles = 0
            for profile in profiles:
                if storage.insert_profile(
                    conn, run_id, profile, ignore=True
                ):
                    inserted_profiles += 1
            if inserted_profiles or not run_existed:
                db_mod.bump_revision(conn)
        if not run_existed:
            report.runs_imported += 1
        report.profiles_imported += inserted_profiles


def _import_cache(conn: Any, artifacts_dir: Path, report: ImportReport) -> None:
    root = artifacts_dir / "model-cache" / "v1"
    for kind in _CACHE_KINDS:
        directory = root / kind
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            if not path.is_file():
                continue
            key = path.stem
            if not _KEY_RE.match(key):
                report.skipped += 1
                report.warnings.append(
                    f"warning: skipped cache file with invalid key {path}"
                )
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                report.skipped += 1
                report.warnings.append(
                    f"warning: skipped invalid cache file {path}: {exc}"
                )
                continue
            if not _validate_cache_payload(kind, data):
                report.skipped += 1
                report.warnings.append(
                    f"warning: skipped invalid cache payload {path}"
                )
                continue
            with db_mod.transaction(conn):
                existing = conn.execute(
                    "SELECT 1 FROM model_cache WHERE kind = ? AND key = ?",
                    (kind, key),
                ).fetchone()
                if existing is not None:
                    continue
                storage.store_cache_entry(conn, kind, key, data)
                db_mod.bump_revision(conn)
            report.cache_imported += 1


def import_artifacts(
    artifacts_dir: str | Path,
    *,
    db_path: str | Path | None = None,
) -> ImportReport:
    """Import legacy JSONL logs and model cache files idempotently."""
    root = Path(artifacts_dir)
    resolved_db = db_mod.resolve_db_path(root, db_path)
    conn = db_mod.open_database(resolved_db, create=True)
    assert conn is not None
    report = ImportReport()
    try:
        _import_logs(conn, root, report)
        _import_cache(conn, root, report)
    finally:
        conn.close()
    return report
