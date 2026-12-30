"""Cross-run profile browsing over cached audit-log scan results."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime
from functools import cmp_to_key
from typing import Any, Mapping
from urllib.parse import quote

from hinge_auto.stats import (
    StatsScanner,
    redact_profile,
    resolve_profile_photo,
    summarize_run,
)
from hinge_auto.vital_labels import canonical_vital_label
from hinge_auto.vitals import (
    CANONICAL_VITALS,
    MULTI_SELECT_VITALS,
    age_band,
    canonical_vital_value,
    canonicalize_vitals_record,
    height_band,
    parse_age,
    parse_height_cm,
    split_multi_values,
)

DEFAULT_LIMIT = 50
MAX_LIMIT = 100
PROFILE_SORTS = frozenset(
    {"recent", "run", "name", "status", "extraction", "vitals_count", "vital"}
)
NOT_REACHED_VERDICT = "not_reached"
EXTRACTION_FILTERS = frozenset({"complete", "incomplete"})

_APOSTROPHE_RE = re.compile(r"['\u2019]")
_NON_WORD_RE = re.compile(r"[^\w]+", re.UNICODE)


def _collapse(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _norm_text(value: Any) -> str:
    text = _APOSTROPHE_RE.sub("", _collapse(value).casefold())
    return " ".join(_NON_WORD_RE.sub(" ", text).split())


def parse_height_value(value: Any) -> int | None:
    """Parse a height value in centimeters, accepting common imperial forms."""
    return parse_height_cm(value)


_FREQUENCY_SCALE = {
    "no": 0,
    "never": 0,
    "rarely": 1,
    "sometimes": 2,
    "often": 3,
    "frequently": 3,
    "yes": 4,
    "regularly": 4,
}

_EDUCATION_SCALE = {
    "high school": 1,
    "in high school": 1,
    "college": 2,
    "in college": 2,
    "some college": 2,
    "trade school": 3,
    "trade": 3,
    "associate": 4,
    "associate degree": 4,
    "associates degree": 4,
    "bachelor": 5,
    "bachelors": 5,
    "bachelor degree": 5,
    "bachelors degree": 5,
    "master": 6,
    "masters": 6,
    "master degree": 6,
    "masters degree": 6,
    "doctorate": 7,
    "doctorate degree": 7,
    "doctoral degree": 7,
    "phd": 7,
}

_CHILDREN_SCALE = {
    "dont have children": 0,
    "do not have children": 0,
    "no children": 0,
    "have children": 1,
    "has children": 1,
}

_FAMILY_PLANS_SCALE = {
    "dont want children": 0,
    "do not want children": 0,
    "open to children": 1,
    "not sure": 2,
    "not sure yet": 2,
    "want children": 3,
}

_ZODIAC_SIGNS = (
    "aries",
    "taurus",
    "gemini",
    "cancer",
    "leo",
    "virgo",
    "libra",
    "scorpio",
    "sagittarius",
    "capricorn",
    "aquarius",
    "pisces",
)
_ZODIAC_SCALE = {sign: index for index, sign in enumerate(_ZODIAC_SIGNS)}

_ORDERED_VITAL_SCALES: dict[str, dict[str, int]] = {
    "Drinking": _FREQUENCY_SCALE,
    "Smoking": _FREQUENCY_SCALE,
    "Drugs": _FREQUENCY_SCALE,
    "Marijuana": _FREQUENCY_SCALE,
    "Education": _EDUCATION_SCALE,
    "Children": _CHILDREN_SCALE,
    "Family plans": _FAMILY_PLANS_SCALE,
    "Zodiac Sign": _ZODIAC_SCALE,
}


class ProfileQueryError(ValueError):
    """Raised for invalid profile browsing query parameters or cursors."""


@dataclass
class ProfileRow:
    run_id: str
    run_start_time: str | None
    run_state: str
    sequence: int
    profile: dict[str, Any]
    run: dict[str, Any]
    canonical_vitals: dict[str, str]

    @property
    def identity(self) -> tuple[str, int]:
        return (self.run_id, self.sequence)

    @property
    def verdict(self) -> str:
        qualification = self.profile.get("qualification")
        if isinstance(qualification, dict):
            verdict = qualification.get("verdict")
            if isinstance(verdict, str) and verdict:
                return verdict
        return NOT_REACHED_VERDICT

    def compatibility_value(self, key: str) -> str:
        value = compatibility_value_or_none(self.profile, key)
        return value if value is not None else NOT_REACHED_VERDICT


def compatibility_value_or_none(
    profile: Mapping[str, Any], key: str
) -> str | None:
    compatibility = profile.get("compatibility")
    if not isinstance(compatibility, dict):
        return None
    value = compatibility.get(key)
    if not isinstance(value, str) or not value.strip():
        return None
    return value


def _canonical_vitals(profile: Mapping[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    vitals = profile.get("vitals")
    if not isinstance(vitals, list):
        return result
    for vital in vitals:
        if not isinstance(vital, dict):
            continue
        label = vital.get("label")
        value = _collapse(vital.get("value"))
        if not isinstance(label, str) or not value:
            continue
        canonical = canonical_vital_label(label)
        if canonical and canonical not in result:
            result[canonical] = canonical_vital_value(canonical, value)
    return result


def _build_rows(
    runs: list[dict[str, Any]],
) -> tuple[list[ProfileRow], dict[str, Any]]:
    rows: list[ProfileRow] = []
    run_options: dict[str, str | None] = {}
    statuses: set[str] = set()
    verdicts: set[str] = set()
    genders: dict[str, str] = {}
    compatibility_verdicts: set[str] = {NOT_REACHED_VERDICT}
    compatibility_sources: set[str] = {NOT_REACHED_VERDICT}
    for run in runs:
        run_id = str(run.get("run_id") or "")
        start_time = run.get("start_time")
        state = str(run.get("state") or "in_progress")
        profiles = run.get("profiles") or []
        if profiles:
            run_options[run_id] = start_time if isinstance(start_time, str) else None
        for profile in profiles:
            directive = (
                canonicalize_vitals_record(profile)
                if isinstance(profile, dict)
                else {}
            )
            sequence = int(directive.get("sequence") or 0)
            row = ProfileRow(
                run_id=run_id,
                run_start_time=start_time if isinstance(start_time, str) else None,
                run_state=state,
                sequence=sequence,
                profile=directive,
                run=run,
                canonical_vitals=_canonical_vitals(directive),
            )
            rows.append(row)
            status = str(directive.get("status") or "unknown")
            statuses.add(status)
            verdicts.add(row.verdict)
            compatibility_verdicts.add(row.compatibility_value("verdict"))
            compatibility_sources.add(row.compatibility_value("source"))
            gender = row.canonical_vitals.get("Gender", "").strip()
            if gender:
                genders.setdefault(gender.casefold(), gender)
    run_list = [
        {"run_id": run_id, "start_time": start_time}
        for run_id, start_time in sorted(
            run_options.items(),
            key=lambda item: (item[1] or "", item[0]),
            reverse=True,
        )
    ]
    options = {
        "runs": run_list,
        "statuses": sorted(statuses, key=str.casefold),
        "verdicts": sorted(verdicts, key=str.casefold),
        "genders": sorted(genders.values(), key=str.casefold),
        "compatibility_verdicts": sorted(
            compatibility_verdicts, key=str.casefold
        ),
        "compatibility_sources": sorted(
            compatibility_sources, key=str.casefold
        ),
    }
    return rows, options


class ProfileBrowser:
    """Flat, revision-cached profile index and query engine."""

    def __init__(self, scanner: StatsScanner) -> None:
        self.scanner = scanner
        self._lock = threading.Lock()
        self._revision: str | None = None
        self._rows: list[ProfileRow] = []
        self._by_identity: dict[tuple[str, int], ProfileRow] = {}
        self._options: dict[str, Any] = {
            "runs": [],
            "statuses": [],
            "verdicts": [],
            "genders": [],
            "compatibility_verdicts": [],
            "compatibility_sources": [],
        }

    def _snapshot_rows(
        self, *, now: datetime | None = None
    ) -> tuple[list[ProfileRow], str, dict[str, Any]]:
        runs, revision = self.scanner.snapshot(now=now)
        with self._lock:
            if revision != self._revision:
                rows, options = _build_rows(runs)
                self._revision = revision
                self._rows = rows
                self._by_identity = {}
                for row in rows:
                    self._by_identity.setdefault(row.identity, row)
                self._options = options
            return self._rows, revision, self._options

    @staticmethod
    def _resolve_vital(vital: str | None) -> str:
        raw = _collapse(vital)
        if not raw:
            raise ProfileQueryError("vital is required when sort=vital")
        canonical = canonical_vital_label(raw)
        if canonical is None or canonical not in CANONICAL_VITALS:
            raise ProfileQueryError(f"Unsupported vital: {raw}")
        return canonical

    @staticmethod
    def _effective_name(row: ProfileRow, redact: bool) -> str:
        if redact:
            return f"Profile {row.sequence}" if row.sequence else "Profile"
        return str(row.profile.get("profile_name") or "")

    @staticmethod
    def _tie_key(row: ProfileRow) -> tuple[str, str, int]:
        return (row.run_start_time or "", row.run_id, row.sequence)

    def _photo_url(self, row: ProfileRow, redact: bool) -> str | None:
        if redact:
            return None
        if (
            resolve_profile_photo(
                self.scanner.artifacts_dir, row.profile.get("photo")
            )
            is None
        ):
            return None
        encoded_run_id = quote(str(row.run_id), safe="")
        return f"/api/runs/{encoded_run_id}/profiles/{row.sequence}/photo"

    def _position(
        self,
        row: ProfileRow,
        *,
        sort: str,
        vital: str | None,
        redact: bool,
    ) -> tuple[int, int, Any, tuple[str, str, int]]:
        tie = self._tie_key(row)
        if sort == "recent":
            start = row.run_start_time
            return (
                1 if not start else 0,
                0,
                (start or "", row.sequence, row.run_id),
                tie,
            )
        if sort == "run":
            start = row.run_start_time
            return (
                1 if not start else 0,
                0,
                (start or "", row.run_id, row.sequence),
                tie,
            )
        if sort == "name":
            name = _collapse(self._effective_name(row, redact))
            return (1 if not name else 0, 0, name.casefold(), tie)
        if sort == "status":
            status = _collapse(row.profile.get("status") or "unknown") or "unknown"
            return (0, 0, status.casefold(), tie)
        if sort == "extraction":
            extraction = row.profile.get("extraction")
            extraction = extraction if isinstance(extraction, dict) else {}
            complete = 1 if extraction.get("complete") else 0
            scrolls = extraction.get("scrolls")
            scrolls = scrolls if isinstance(scrolls, int) else 0
            return (0, 0, (complete, scrolls), tie)
        if sort == "vitals_count":
            vitals = row.profile.get("vitals")
            count = 0
            if isinstance(vitals, list):
                count = sum(
                    1
                    for vital in vitals
                    if isinstance(vital, dict) and _collapse(vital.get("value"))
                )
            return (0, 0, count, tie)

        assert vital is not None
        raw = _collapse(row.canonical_vitals.get(vital))
        if not raw:
            if vital in ("Age", "Height"):
                return (1, 0, 0, tie)
            if vital in ("Languages Spoken", "Extraction"):
                return (1, 0, (0, ""), tie)
            return (1, 0, "", tie)

        if vital == "Age":
            age = parse_age(raw)
            if age is None:
                return (0, 1, 0, tie)
            return (0, 0, age, tie)
        if vital == "Height":
            height = parse_height_value(raw)
            if height is None:
                return (0, 1, 0, tie)
            return (0, 0, height, tie)
        if vital == "Languages Spoken":
            languages = split_multi_values(raw)
            if not languages:
                return (1, 0, (0, ""), tie)
            return (
                0,
                0,
                (len(languages), _collapse(raw).casefold()),
                tie,
            )
        scale = _ORDERED_VITAL_SCALES.get(vital)
        if scale is not None:
            rank = scale.get(_norm_text(raw))
            if rank is None:
                return (0, 1, 0, tie)
            return (0, 0, rank, tie)
        return (0, 0, _collapse(raw).casefold(), tie)

    @staticmethod
    def _compare_values(first: Any, second: Any) -> int:
        if first == second:
            return 0
        return -1 if first < second else 1

    def _compare_positions(
        self,
        first: tuple[int, int, Any, tuple[str, str, int]],
        second: tuple[int, int, Any, tuple[str, str, int]],
        direction: str,
    ) -> int:
        for index in (0, 1):
            if first[index] != second[index]:
                return -1 if first[index] < second[index] else 1
        value_cmp = self._compare_values(first[2], second[2])
        if value_cmp:
            return -value_cmp if direction == "desc" else value_cmp
        tie_cmp = self._compare_values(first[3], second[3])
        if tie_cmp:
            return -tie_cmp if direction == "desc" else tie_cmp
        return 0

    @staticmethod
    def _fingerprint(
        *,
        sort: str,
        vital: str | None,
        direction: str,
        q: str,
        run_id: str | None,
        status: str | None,
        verdict: str | None,
        compatibility_verdict: str | None,
        compatibility_source: str | None,
        gender: str | None,
        min_age: int | None,
        max_age: int | None,
        extraction: str | None,
        vital_filter: str | None,
        vital_value: str | None,
        redact: bool,
    ) -> str:
        payload = {
            "sort": sort,
            "vital": vital if sort == "vital" else None,
            "dir": direction,
            "q": q,
            "run_id": run_id,
            "status": status,
            "verdict": verdict,
            "compatibility_verdict": compatibility_verdict,
            "compatibility_source": compatibility_source,
            "gender": gender,
            "min_age": min_age,
            "max_age": max_age,
            "extraction": extraction,
            "vital_filter": vital_filter,
            "vital_value": vital_value,
            "redact": redact,
        }
        encoded = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _position_to_json(
        position: tuple[int, int, Any, tuple[str, str, int]],
    ) -> list[Any]:
        missing, unknown, value, tie = position
        if isinstance(value, tuple):
            serialized_value: Any = list(value)
        else:
            serialized_value = value
        return [missing, unknown, serialized_value, list(tie)]

    @staticmethod
    def _tuplify(value: Any) -> Any:
        if isinstance(value, list):
            return tuple(ProfileBrowser._tuplify(item) for item in value)
        return value

    def _encode_cursor(self, fingerprint: str, position: Any) -> str:
        payload = {
            "v": 1,
            "fp": fingerprint,
            "p": self._position_to_json(position),
        }
        raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")

    def _decode_cursor(
        self, cursor: str, fingerprint: str
    ) -> tuple[int, int, Any, tuple[str, str, int]]:
        try:
            padding = "=" * (-len(cursor) % 4)
            decoded = base64.urlsafe_b64decode(
                (cursor + padding).encode("ascii")
            )
            payload = json.loads(decoded.decode("utf-8"))
            if not isinstance(payload, dict) or payload.get("v") != 1:
                raise ValueError
            if payload.get("fp") != fingerprint:
                raise ValueError
            position = payload.get("p")
            if not isinstance(position, list) or len(position) != 4:
                raise ValueError
            missing, unknown, value, tie = position
            if missing not in (0, 1) or unknown not in (0, 1):
                raise ValueError
            if not isinstance(tie, list) or len(tie) != 3:
                raise ValueError
            if not all(isinstance(item, str) for item in tie[:2]):
                raise ValueError
            if not isinstance(tie[2], int):
                raise ValueError
            if not isinstance(value, (int, str, list)):
                raise ValueError
            return (
                int(missing),
                int(unknown),
                self._tuplify(value),
                (tie[0], tie[1], tie[2]),
            )
        except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError, binascii.Error):
            raise ProfileQueryError("Invalid cursor") from None

    @staticmethod
    def _matches_vital_filter(
        row: ProfileRow, vital: str, value: str
    ) -> bool:
        raw = _collapse(row.canonical_vitals.get(vital))
        target = _collapse(value)
        if not raw or not target:
            return False
        if vital == "Age":
            age = parse_age(raw)
            if target.casefold() == "unknown":
                return age is None
            return age is not None and age_band(age) == target
        if vital == "Height":
            height = parse_height_value(raw)
            if target.casefold() == "unknown":
                return height is None
            return height is not None and height_band(height) == target
        if vital in MULTI_SELECT_VITALS:
            return any(
                option.casefold() == target.casefold()
                for option in split_multi_values(raw)
            )
        if vital in ("Location", "Hometown"):
            raw = canonical_vital_value(vital, raw)
            target = canonical_vital_value(vital, target)
        return raw.casefold() == target.casefold()

    @staticmethod
    def _filter_rows(
        rows: list[ProfileRow],
        *,
        q: str,
        run_id: str | None,
        status: str | None,
        verdict: str | None,
        compatibility_verdict: str | None,
        compatibility_source: str | None,
        gender: str | None,
        min_age: int | None,
        max_age: int | None,
        extraction: str | None,
        vital_filter: str | None = None,
        vital_value: str | None = None,
        redact: bool,
    ) -> list[ProfileRow]:
        q_key = _collapse(q).casefold()
        run_key = _collapse(run_id) or None
        status_key = _collapse(status).casefold() or None
        verdict_key = _collapse(verdict).casefold() or None
        compatibility_verdict_key = (
            _collapse(compatibility_verdict).casefold() or None
        )
        compatibility_source_key = (
            _collapse(compatibility_source).casefold() or None
        )
        gender_key = _collapse(gender).casefold() or None
        result: list[ProfileRow] = []
        for row in rows:
            if run_key is not None and row.run_id != run_key:
                continue
            if status_key is not None:
                row_status = _collapse(row.profile.get("status") or "unknown")
                if row_status.casefold() != status_key:
                    continue
            if verdict_key is not None and row.verdict.casefold() != verdict_key:
                continue
            if (
                compatibility_verdict_key is not None
                and row.compatibility_value("verdict").casefold()
                != compatibility_verdict_key
            ):
                continue
            if (
                compatibility_source_key is not None
                and row.compatibility_value("source").casefold()
                != compatibility_source_key
            ):
                continue
            if gender_key is not None:
                row_gender = _collapse(row.canonical_vitals.get("Gender", ""))
                if not row_gender or row_gender.casefold() != gender_key:
                    continue
            if min_age is not None or max_age is not None:
                age = parse_age(row.canonical_vitals.get("Age"))
                if age is None:
                    continue
                if min_age is not None and age < min_age:
                    continue
                if max_age is not None and age > max_age:
                    continue
            if extraction is not None:
                value = row.profile.get("extraction")
                value = value if isinstance(value, dict) else {}
                complete = bool(value.get("complete"))
                if extraction == "complete" and not complete:
                    continue
                if extraction == "incomplete" and complete:
                    continue
            if vital_filter is not None and vital_value is not None:
                if not ProfileBrowser._matches_vital_filter(
                    row, vital_filter, vital_value
                ):
                    continue
            if q_key:
                name = ProfileBrowser._effective_name(row, redact).casefold()
                if q_key not in name and q_key not in row.run_id.casefold():
                    continue
            result.append(row)
        return result

    def list_profiles(
        self,
        *,
        sort: str = "recent",
        vital: str | None = None,
        direction: str | None = None,
        q: str | None = None,
        run_id: str | None = None,
        status: str | None = None,
        verdict: str | None = None,
        compatibility_verdict: str | None = None,
        compatibility_source: str | None = None,
        gender: str | None = None,
        min_age: int | None = None,
        max_age: int | None = None,
        extraction: str | None = None,
        vital_filter: str | None = None,
        vital_value: str | None = None,
        limit: int = DEFAULT_LIMIT,
        cursor: str | None = None,
        redact: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if sort not in PROFILE_SORTS:
            raise ProfileQueryError(f"Unsupported sort: {sort}")
        resolved_vital = self._resolve_vital(vital) if sort == "vital" else None
        if direction is None:
            direction = (
                "desc" if sort in {"recent", "run", "vitals_count"} else "asc"
            )
        if direction not in {"asc", "desc"}:
            raise ProfileQueryError(f"Unsupported direction: {direction}")
        if extraction is not None:
            extraction = _collapse(extraction).casefold()
            if extraction not in EXTRACTION_FILTERS:
                raise ProfileQueryError(
                    "extraction must be 'complete' or 'incomplete'"
                )
        raw_vital_filter = _collapse(vital_filter)
        raw_vital_value = _collapse(vital_value)
        if bool(raw_vital_filter) != bool(raw_vital_value):
            raise ProfileQueryError(
                "vital_filter and vital_value must be provided together"
            )
        resolved_filter_vital: str | None = None
        resolved_filter_value: str | None = None
        if raw_vital_filter:
            resolved_filter_vital = canonical_vital_label(raw_vital_filter)
            if (
                resolved_filter_vital is None
                or resolved_filter_vital not in CANONICAL_VITALS
            ):
                raise ProfileQueryError(
                    f"Unsupported vital filter: {raw_vital_filter}"
                )
            resolved_filter_value = raw_vital_value
        if min_age is not None and min_age < 0:
            raise ProfileQueryError("min_age must be non-negative")
        if max_age is not None and max_age < 0:
            raise ProfileQueryError("max_age must be non-negative")
        if min_age is not None and max_age is not None and min_age > max_age:
            raise ProfileQueryError("min_age must not exceed max_age")
        limit = max(1, min(int(limit), MAX_LIMIT))
        query_text = _collapse(q)
        current_now = now if now is not None else datetime.now()
        rows, revision, options = self._snapshot_rows(now=current_now)
        fingerprint = self._fingerprint(
            sort=sort,
            vital=resolved_vital,
            direction=direction,
            q=query_text,
            run_id=_collapse(run_id) or None,
            status=_collapse(status) or None,
            verdict=_collapse(verdict) or None,
            compatibility_verdict=(
                _collapse(compatibility_verdict) or None
            ),
            compatibility_source=(
                _collapse(compatibility_source) or None
            ),
            gender=_collapse(gender) or None,
            min_age=min_age,
            max_age=max_age,
            extraction=extraction,
            vital_filter=resolved_filter_vital,
            vital_value=resolved_filter_value,
            redact=redact,
        )
        filtered = self._filter_rows(
            rows,
            q=query_text,
            run_id=run_id,
            status=status,
            verdict=verdict,
            compatibility_verdict=compatibility_verdict,
            compatibility_source=compatibility_source,
            gender=gender,
            min_age=min_age,
            max_age=max_age,
            extraction=extraction,
            vital_filter=resolved_filter_vital,
            vital_value=resolved_filter_value,
            redact=redact,
        )
        total = len(filtered)
        positions = [
            (row, self._position(row, sort=sort, vital=resolved_vital, redact=redact))
            for row in filtered
        ]
        cursor_position = None
        if cursor:
            cursor_position = self._decode_cursor(cursor, fingerprint)
        ordered = [item for item in positions]
        ordered.sort(
            key=cmp_to_key(
                lambda first, second: self._compare_positions(
                    first[1], second[1], direction
                )
            )
        )
        if cursor_position is not None:
            ordered = [
                item
                for item in ordered
                if self._compare_positions(
                    item[1], cursor_position, direction
                )
                > 0
            ]
        page = ordered[:limit]
        has_more = len(ordered) > limit
        next_cursor = None
        if has_more and page:
            next_cursor = self._encode_cursor(fingerprint, page[-1][1])

        profiles: list[dict[str, Any]] = []
        for row, _ in page:
            profile = row.profile
            qualification = profile.get("qualification")
            qualification = qualification if isinstance(qualification, dict) else {}
            extraction_data = profile.get("extraction")
            extraction_data = (
                extraction_data if isinstance(extraction_data, dict) else {}
            )
            profiles.append(
                {
                    "run_id": row.run_id,
                    "run_start_time": row.run_start_time,
                    "run_state": row.run_state,
                    "sequence": row.sequence,
                    "profile_name": self._effective_name(row, redact),
                    "status": str(profile.get("status") or "unknown"),
                    "qualification_verdict": qualification.get("verdict"),
                    "qualification_source": qualification.get("source"),
                    "compatibility_verdict": compatibility_value_or_none(
                        profile, "verdict"
                    ),
                    "compatibility_source": compatibility_value_or_none(
                        profile, "source"
                    ),
                    "extraction": {
                        "complete": bool(extraction_data.get("complete", False)),
                        "scrolls": int(extraction_data.get("scrolls", 0) or 0),
                    },
                    "vitals": profile.get("vitals") or [],
                    "photo_url": self._photo_url(row, redact),
                }
            )
        return {
            "generated_at": current_now.isoformat(timespec="seconds"),
            "revision": revision,
            "total": total,
            "limit": limit,
            "next_cursor": next_cursor,
            "options": options,
            "profiles": profiles,
        }

    def get_profile(
        self,
        run_id: str,
        sequence: int,
        *,
        redact: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        current_now = now if now is not None else datetime.now()
        rows, revision, _ = self._snapshot_rows(now=current_now)
        target_sequence = int(sequence)
        row = next(
            (
                candidate
                for candidate in rows
                if candidate.run_id == run_id
                and candidate.sequence == target_sequence
            ),
            None,
        )
        if row is None:
            return None
        profile = row.profile
        photo_url = self._photo_url(row, redact)
        if redact:
            profile = redact_profile(profile)
        else:
            profile = dict(profile)
            profile.pop("photo", None)
        profile["photo_url"] = photo_url
        return {
            "revision": revision,
            "run": summarize_run(row.run),
            "profile": profile,
        }
