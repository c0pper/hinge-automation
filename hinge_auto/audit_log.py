"""Best-effort SQLite audit logging for live runs."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

from hinge_auto import db as db_mod
from hinge_auto import profile as profile_mod
from hinge_auto import ranker as ranker_mod
from hinge_auto import storage


class AuditWriter(Protocol):
    """Interface used by the runner to write audit records."""

    @property
    def run_id(self) -> str:  # pragma: no cover - protocol declaration
        ...

    @property
    def database_path(self) -> str:  # pragma: no cover - protocol declaration
        ...

    @property
    def written(self) -> bool:  # pragma: no cover - protocol declaration
        ...

    def write(self, record: Mapping[str, Any]) -> bool:  # pragma: no cover
        ...

    def close(self) -> None:  # pragma: no cover - protocol declaration
        ...


class AuditLogWriter:
    """Best-effort transactional SQLite audit writer that disables on failure."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        *,
        timestamp: str | None = None,
        warn: Callable[[str], None] | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self._run_id = db_mod.run_id_for_timestamp(timestamp)
        self._database_path = db_mod.resolve_db_path(artifacts_dir, db_path)
        self._conn: Any | None = None
        self._disabled = False
        self._written = False
        self._warn = warn

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def database_path(self) -> str:
        return str(self._database_path)

    @property
    def written(self) -> bool:
        return self._written

    def _warn_once(self, message: str) -> None:
        if self._warn is not None:
            self._warn(message)
        else:
            print(message, file=sys.stderr)

    def _ensure_connection(self) -> Any:
        if self._conn is None:
            self._conn = db_mod.open_database(self._database_path, create=True)
        return self._conn

    def write(self, record: Mapping[str, Any]) -> bool:
        if self._disabled:
            return False
        try:
            from hinge_auto import stats

            payload = dict(record)
            kind = payload.get("record")
            if kind == "profile":
                normalized = stats._normalize_profile(payload)
            elif kind == "rose":
                normalized = stats._normalize_rose_record(payload)
            elif kind == "run":
                normalized = stats._normalize_run_record(payload)
            else:
                raise ValueError(f"unsupported audit record kind: {kind!r}")
            conn = self._ensure_connection()
            with db_mod.transaction(conn):
                if kind == "profile":
                    changed = storage.insert_profile(
                        conn, self._run_id, normalized, ignore=True
                    )
                elif kind == "rose":
                    changed = storage.insert_rose(
                        conn, self._run_id, normalized, ignore=True
                    )
                else:
                    changed = storage.insert_run_record(
                        conn, self._run_id, normalized, ignore=False
                    )
                if changed:
                    db_mod.bump_revision(conn)
        except Exception as exc:
            self._disabled = True
            self._close_handle()
            self._warn_once(
                f"warning: audit log disabled ({self._database_path}): {exc}"
            )
            return False
        self._written = True
        return True

    def _close_handle(self) -> None:
        conn = self._conn
        self._conn = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def close(self) -> None:
        self._close_handle()


@dataclass
class ProfileAuditRecord:
    """Mutable per-profile audit state populated as stages complete."""

    sequence: int
    profile_name: str
    vitals: list[dict[str, str]]
    extraction_complete: bool
    extraction_scrolls: int
    prompts: list[dict[str, Any]] = field(default_factory=list)
    qualification: dict[str, Any] | None = None
    compatibility: dict[str, Any] | None = None
    ranking: dict[str, Any] | None = None
    selected_prompt: dict[str, Any] | None = None
    opener: str | None = None
    photo: str | None = None

    def set_qualification(self, qualification: Any) -> None:
        self.qualification = {
            "source": qualification.source,
            "verdict": qualification.verdict,
            "cues": list(qualification.cue_texts),
            "evidence": list(qualification.evidence),
            "reason": qualification.reason,
        }

    def set_compatibility(self, compatibility: Any) -> None:
        self.compatibility = {
            "source": compatibility.source,
            "verdict": compatibility.verdict,
            "evidence": list(compatibility.evidence),
            "reason": compatibility.reason,
        }

    def set_ranking(
        self,
        result: ranker_mod.RankingResult,
        candidates: Sequence[ranker_mod.Candidate],
    ) -> None:
        by_id = {candidate.id: candidate for candidate in candidates}
        order = []
        for candidate_id in result.order:
            candidate = by_id.get(candidate_id)
            if candidate is None:
                order.append({"id": candidate_id, "kind": "", "topic": ""})
                continue
            entry: dict[str, Any] = {
                "id": candidate.id,
                "kind": candidate.kind,
                "topic": candidate.topic,
            }
            if candidate.answer:
                entry["answer"] = candidate.answer
            if candidate.options:
                entry["options"] = list(candidate.options)
            if (
                candidate.id == result.selected_id
                and candidate.kind == "photo"
                and result.photo_description
            ):
                entry["photo_description"] = result.photo_description
            order.append(entry)
        self.ranking = {"order": order, "reason": result.reason}

    def set_selected_prompt(
        self, prompt: profile_mod.Prompt, photo_description: str = ""
    ) -> None:
        if prompt.kind == "photo":
            self.selected_prompt = {
                "kind": "photo",
                "topic": prompt.topic,
                "photo_description": photo_description,
            }
            return
        self.selected_prompt = {
            "kind": prompt.kind,
            "topic": prompt.topic,
            "answer": prompt.answer,
            "options": list(prompt.options),
        }

    def to_dict(self, status: str) -> dict[str, Any]:
        data: dict[str, Any] = {
            "record": "profile",
            "sequence": self.sequence,
            "profile_name": self.profile_name,
            "vitals": [dict(vital) for vital in self.vitals],
            "prompts": [
                {
                    **prompt,
                    "options": list(prompt.get("options", [])),
                }
                if "options" in prompt
                else dict(prompt)
                for prompt in self.prompts
            ],
            "extraction": {
                "complete": self.extraction_complete,
                "scrolls": self.extraction_scrolls,
            },
            "qualification": self.qualification,
            "compatibility": self.compatibility,
            "ranking": self.ranking,
            "selected_prompt": self.selected_prompt,
            "opener": self.opener,
            "status": status,
        }
        if self.photo:
            data["photo"] = self.photo
        return data


@dataclass
class RoseAuditRecord:
    """Mutable Standout rose audit state populated as stages complete."""

    profile_name: str
    card_index: int | None
    vitals: list[dict[str, str]]
    extraction_complete: bool
    extraction_scrolls: int
    sequence: int = 1
    prompts: list[dict[str, Any]] = field(default_factory=list)
    qualification: dict[str, Any] | None = None
    selection: dict[str, Any] | None = None
    ranking: dict[str, Any] | None = None
    selected_prompt: dict[str, Any] | None = None
    opener: str | None = None

    def set_qualification(self, qualification: Any) -> None:
        self.qualification = {
            "source": qualification.source,
            "verdict": qualification.verdict,
            "cues": list(qualification.cue_texts),
            "evidence": list(qualification.evidence),
            "reason": qualification.reason,
        }

    def set_selection(self, selection: Any, candidate_count: int) -> None:
        self.selection = {
            "selected_id": selection.selected_id,
            "order": list(selection.order),
            "evidence": list(selection.evidence),
            "reason": selection.reason,
            "candidate_count": int(candidate_count),
        }

    def set_ranking(
        self,
        result: ranker_mod.RankingResult,
        candidates: Sequence[ranker_mod.Candidate],
    ) -> None:
        by_id = {candidate.id: candidate for candidate in candidates}
        order = []
        for candidate_id in result.order:
            candidate = by_id.get(candidate_id)
            if candidate is None:
                order.append({"id": candidate_id, "kind": "", "topic": ""})
                continue
            entry: dict[str, Any] = {
                "id": candidate.id,
                "kind": candidate.kind,
                "topic": candidate.topic,
            }
            if candidate.answer:
                entry["answer"] = candidate.answer
            if candidate.options:
                entry["options"] = list(candidate.options)
            if (
                candidate.id == result.selected_id
                and candidate.kind == "photo"
                and result.photo_description
            ):
                entry["photo_description"] = result.photo_description
            order.append(entry)
        self.ranking = {"order": order, "reason": result.reason}

    def set_selected_prompt(
        self, prompt: profile_mod.Prompt, photo_description: str = ""
    ) -> None:
        if prompt.kind == "photo":
            self.selected_prompt = {
                "kind": "photo",
                "topic": prompt.topic,
                "photo_description": photo_description,
            }
            return
        self.selected_prompt = {
            "kind": prompt.kind,
            "topic": prompt.topic,
            "answer": prompt.answer,
            "options": list(prompt.options),
        }

    def to_dict(self, status: str) -> dict[str, Any]:
        return {
            "record": "rose",
            "sequence": self.sequence,
            "profile_name": self.profile_name,
            "card_index": self.card_index,
            "status": status,
            "extraction": {
                "complete": self.extraction_complete,
                "scrolls": self.extraction_scrolls,
            },
            "vitals": [dict(vital) for vital in self.vitals],
            "prompts": [
                {
                    **prompt,
                    "options": list(prompt.get("options", [])),
                }
                if "options" in prompt
                else dict(prompt)
                for prompt in self.prompts
            ],
            "qualification": self.qualification,
            "selection": self.selection,
            "ranking": self.ranking,
            "selected_prompt": self.selected_prompt,
            "opener": self.opener,
        }


def _profile_prompt_payload(prompt: profile_mod.Prompt) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "kind": prompt.kind,
        "topic": prompt.topic,
    }
    if prompt.answer:
        payload["answer"] = prompt.answer
    if prompt.options:
        payload["options"] = list(prompt.options)
    return payload


def build_profile_record(
    *,
    sequence: int,
    profile: profile_mod.Profile,
    complete: bool,
    scrolls: int,
    photo: str | None = None,
) -> ProfileAuditRecord:
    """Create the base record with always-known extraction/profile fields."""
    return ProfileAuditRecord(
        sequence=sequence,
        profile_name=profile.name,
        vitals=[
            {"label": vital.label, "value": vital.value}
            for vital in profile.vitals
        ],
        prompts=[
            _profile_prompt_payload(prompt) for prompt in profile.prompts
        ],
        extraction_complete=complete,
        extraction_scrolls=scrolls,
        photo=photo,
    )


def build_rose_record(
    *,
    sequence: int = 1,
    profile: profile_mod.Profile,
    card_index: int | None,
    complete: bool,
    scrolls: int,
) -> RoseAuditRecord:
    """Create the base rose record with standalone profile fields."""
    return RoseAuditRecord(
        sequence=sequence,
        profile_name=profile.name,
        card_index=card_index,
        vitals=[
            {"label": vital.label, "value": vital.value}
            for vital in profile.vitals
        ],
        prompts=[
            _profile_prompt_payload(prompt) for prompt in profile.prompts
        ],
        extraction_complete=complete,
        extraction_scrolls=scrolls,
    )


def build_run_record(
    *,
    profiles_seen: int,
    qualified: int,
    skipped: int,
    likes_sent: int,
    stop_reason: str,
    screenshot_path: str | None,
    log_path: str | None = None,
    roses_sent: int = 0,
    rose_status: str = "not_attempted",
    rose_remaining: int | None = None,
    rose_candidates_scanned: int = 0,
    rose_candidates_eligible: int = 0,
) -> dict[str, Any]:
    """Create the final summary record for one live run."""
    record: dict[str, Any] = {
        "record": "run",
        "profiles_seen": profiles_seen,
        "qualified": qualified,
        "skipped": skipped,
        "likes_sent": likes_sent,
        "roses_sent": roses_sent,
        "rose_status": rose_status,
        "rose_remaining": rose_remaining,
        "rose_candidates_scanned": rose_candidates_scanned,
        "rose_candidates_eligible": rose_candidates_eligible,
        "stop_reason": stop_reason,
        "screenshot_path": screenshot_path,
    }
    if log_path is not None:
        record["log_path"] = log_path
    return record
