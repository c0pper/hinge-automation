"""Best-effort per-run JSONL audit logging for live runs."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

from hinge_auto import profile as profile_mod
from hinge_auto import ranker as ranker_mod


class AuditWriter(Protocol):
    """Interface used by the runner to write audit records."""

    @property
    def target_path(self) -> str:  # pragma: no cover - protocol declaration
        ...

    @property
    def path(self) -> str | None:  # pragma: no cover - protocol declaration
        ...

    def write(self, record: Mapping[str, Any]) -> bool:  # pragma: no cover
        ...

    def close(self) -> None:  # pragma: no cover - protocol declaration
        ...


class AuditLogWriter:
    """Append-only JSONL writer that disables itself on the first failure."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        *,
        timestamp: str | None = None,
        warn: Callable[[str], None] | None = None,
    ) -> None:
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self._target = Path(artifacts_dir) / f"run-{timestamp}.jsonl"
        self._handle: Any | None = None
        self._disabled = False
        self._written = False
        self._warn = warn

    @property
    def target_path(self) -> str:
        return str(self._target)

    @property
    def path(self) -> str | None:
        return str(self._target) if self._written else None

    def _warn_once(self, message: str) -> None:
        if self._warn is not None:
            self._warn(message)
        else:
            print(message, file=sys.stderr)

    def write(self, record: Mapping[str, Any]) -> bool:
        if self._disabled:
            return False
        try:
            line = json.dumps(dict(record), ensure_ascii=False) + "\n"
            self._target.parent.mkdir(parents=True, exist_ok=True)
            if self._handle is None:
                self._handle = open(self._target, "a", encoding="utf-8")
            self._handle.write(line)
            self._handle.flush()
        except Exception as exc:
            self._disabled = True
            self._close_handle()
            self._warn_once(
                f"warning: audit log disabled ({self._target}): {exc}"
            )
            return False
        self._written = True
        return True

    def _close_handle(self) -> None:
        handle = self._handle
        self._handle = None
        if handle is not None:
            try:
                handle.close()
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


def build_run_record(
    *,
    profiles_seen: int,
    qualified: int,
    skipped: int,
    likes_sent: int,
    stop_reason: str,
    screenshot_path: str | None,
    log_path: str | None,
) -> dict[str, Any]:
    """Create the final summary record for one live run."""
    return {
        "record": "run",
        "profiles_seen": profiles_seen,
        "qualified": qualified,
        "skipped": skipped,
        "likes_sent": likes_sent,
        "stop_reason": stop_reason,
        "screenshot_path": screenshot_path,
        "log_path": log_path,
    }
