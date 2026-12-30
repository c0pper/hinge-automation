"""Pure stdlib analytics over extracted profile vitals."""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from hinge_auto import openers as openers_mod
from hinge_auto.location import canonical_place_display
from hinge_auto.vital_labels import (
    VITAL_CANONICAL_ALIASES,
    VITAL_DISPLAY,
    canonical_vital_label,
)

CANONICAL_VITALS = tuple(
    sorted(
        {
            VITAL_CANONICAL_ALIASES.get(label, label)
            for label in VITAL_DISPLAY.values()
        }
    )
)

MULTI_SELECT_VITALS = frozenset(
    {
        "Dating intentions",
        "Languages Spoken",
        "Pets",
        "Vices",
    }
)

SENSITIVE_VITALS = frozenset(
    {
        "Sexuality",
        "Ethnicity",
        "Religion",
        "Politics",
    }
)

MIN_REDACTED_BUCKET = 3
LOW_SAMPLE_THRESHOLD = 10

AGE_BAND_ORDER = (
    "18-24",
    "25-29",
    "30-34",
    "35-39",
    "40-44",
    "45-49",
    "50+",
    "unknown",
)

HEIGHT_BAND_ORDER = (
    "<160 cm",
    "160-164 cm",
    "165-169 cm",
    "170-174 cm",
    "175-179 cm",
    "180+ cm",
    "unknown",
)

AGE_GAP_BAND_ORDER = (
    "3+ years younger",
    "1-2 years younger",
    "Same age",
    "1-2 years older",
    "3+ years older",
)

COOCCURRENCE_PAIRS = (
    ("Relationship type", "Dating intentions"),
    ("Children", "Family plans"),
)

_AGE_PATTERN = re.compile(r"^\s*(\d{1,3})(?:\s*(?:years?|yrs?))?\s*$", re.I)
_HEIGHT_CM_PATTERN = re.compile(r"^\s*(\d{2,3}(?:\.\d+)?)\s*(?:cm)?\s*$", re.I)
_HEIGHT_M_PATTERN = re.compile(r"^\s*(\d(?:\.\d+)?)\s*m\s*$", re.I)
_FEET_INCHES_PATTERN = re.compile(
    r"""^\s*(\d{1,2})\s*(?:'|’|′|ft\.?|feet|foot)\s*
    (?:(?:,?\s*(?:and\s+)?)?(\d{1,2}(?:\.\d+)?)\s*
    (?:"|”|″|''|in\.?|inch(?:es)?)?)?\s*$""",
    re.I | re.VERBOSE,
)
_INCHES_PATTERN = re.compile(
    r"""^\s*(\d{2,3}(?:\.\d+)?)\s*
    (?:"|”|″|''|in\.?|inch(?:es)?)\s*$""",
    re.I | re.VERBOSE,
)
_WORD_PATTERN = re.compile(r"[^\W\d_]{3,}", re.UNICODE)

_JOB_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "per",
        "che",
        "del",
        "della",
        "delle",
        "dei",
        "degli",
        "uno",
        "una",
        "gli",
        "con",
        "sono",
        "non",
        "mia",
        "mio",
        "mie",
        "suo",
        "sua",
        "at",
        "in",
        "di",
        "da",
        "su",
        "per",
        "tra",
        "fra",
        "ma",
        "e",
        "il",
        "lo",
        "la",
        "le",
        "un",
        "al",
        "alla",
        "alle",
        "agli",
        "come",
        "anche",
        "piu",
        "più",
        "very",
        "was",
        "are",
        "but",
        "not",
        "you",
        "our",
        "out",
        "all",
        "can",
        "has",
        "have",
        "had",
        "his",
        "her",
        "its",
        "their",
        "who",
        "job",
        "work",
        "working",
    }
)


@dataclass(frozen=True)
class SenderContext:
    """Minimal sender context needed for relative comparison cards."""

    age: int
    languages: tuple[str, ...] = ()
    looking_for: str = ""


def sender_context_from_config(config: Any) -> SenderContext | None:
    """Extract a valid minimal sender context from parsed config data."""
    if not isinstance(config, Mapping):
        return None
    sender = config.get("sender")
    if not isinstance(sender, Mapping):
        return None
    age = openers_mod.resolve_sender_age(sender)
    if age is None:
        return None
    raw_languages = sender.get("languages")
    if not isinstance(raw_languages, (list, tuple)):
        return None
    languages: list[str] = []
    for item in raw_languages:
        if not isinstance(item, str) or not item.strip():
            return None
        languages.append(" ".join(item.split()))
    looking_for = sender.get("looking_for")
    if not isinstance(looking_for, str) or not looking_for.strip():
        return None
    return SenderContext(
        age=age,
        languages=tuple(languages),
        looking_for=" ".join(looking_for.split()),
    )


def _collapse(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


_LOCATION_VITALS = frozenset({"Location", "Hometown"})


def canonical_vital_value(label: Any, value: Any) -> str:
    """Canonicalize display values for read-time analytics."""
    collapsed = _collapse(value)
    canonical = (
        canonical_vital_label(label) if isinstance(label, str) else None
    )
    if canonical in _LOCATION_VITALS:
        return canonical_place_display(collapsed)
    return collapsed


def canonicalize_vitals_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Return a shallow copy with read-time canonical Location/Hometown values."""
    result = dict(record)
    raw_vitals = record.get("vitals")
    if not isinstance(raw_vitals, list):
        return result
    vitals: list[Any] = []
    changed = False
    for raw in raw_vitals:
        if isinstance(raw, Mapping):
            label = raw.get("label")
            value = raw.get("value")
            if isinstance(label, str) and isinstance(value, str):
                canonical = canonical_vital_value(label, value)
                if canonical != value:
                    updated = dict(raw)
                    updated["value"] = canonical
                    vitals.append(updated)
                    changed = True
                    continue
            vitals.append(dict(raw))
        else:
            vitals.append(raw)
    if changed:
        result["vitals"] = vitals
    return result


def _value_key(value: str) -> str:
    return _collapse(value).casefold()


def parse_age(value: Any) -> int | None:
    """Parse an age vital value into an integer in the Hinge age range."""
    match = _AGE_PATTERN.match(_collapse(value))
    if match is None:
        return None
    age = int(match.group(1))
    if age < 18 or age > 120:
        return None
    return age


def age_band(age: int) -> str:
    if age <= 24:
        return "18-24"
    if age <= 29:
        return "25-29"
    if age <= 34:
        return "30-34"
    if age <= 39:
        return "35-39"
    if age <= 44:
        return "40-44"
    if age <= 49:
        return "45-49"
    return "50+"


def _valid_height_cm(height: float) -> int | None:
    centimeters = round(height)
    if 100 <= centimeters <= 250:
        return centimeters
    return None


def parse_height_cm(value: Any) -> int | None:
    """Parse a metric or imperial height vital value into centimeters."""
    text = _collapse(value)
    match = _HEIGHT_CM_PATTERN.match(text)
    if match is not None:
        return _valid_height_cm(float(match.group(1)))
    match = _HEIGHT_M_PATTERN.match(text)
    if match is not None:
        return _valid_height_cm(float(match.group(1)) * 100)
    match = _FEET_INCHES_PATTERN.match(text)
    if match is not None:
        feet = int(match.group(1))
        inches = float(match.group(2) or 0)
        if inches < 12:
            return _valid_height_cm((feet * 12 + inches) * 2.54)
        return None
    match = _INCHES_PATTERN.match(text)
    if match is not None:
        return _valid_height_cm(float(match.group(1)) * 2.54)
    return None


def height_band(height_cm: int) -> str:
    if height_cm < 160:
        return "<160 cm"
    if height_cm <= 164:
        return "160-164 cm"
    if height_cm <= 169:
        return "165-169 cm"
    if height_cm <= 174:
        return "170-174 cm"
    if height_cm <= 179:
        return "175-179 cm"
    return "180+ cm"


def split_multi_values(value: Any) -> list[str]:
    """Split a declared multi-select vital into trimmed non-empty options."""
    text = _collapse(value)
    if not text:
        return []
    options: list[str] = []
    seen: set[str] = set()
    for part in text.split(","):
        option = _collapse(part)
        key = option.casefold()
        if not option or key in seen:
            continue
        seen.add(key)
        options.append(option)
    return options


def job_keywords(value: Any) -> tuple[str, ...]:
    """Tokenize a free-text job value into unique meaningful keywords."""
    words = _WORD_PATTERN.findall(_collapse(value).casefold())
    result: list[str] = []
    seen: set[str] = set()
    for word in words:
        if word in _JOB_STOPWORDS or word in seen:
            continue
        seen.add(word)
        result.append(word)
    return tuple(result)


def _age_gap_band(gap: int) -> str:
    if gap <= -3:
        return "3+ years younger"
    if gap <= -1:
        return "1-2 years younger"
    if gap == 0:
        return "Same age"
    if gap <= 2:
        return "1-2 years older"
    return "3+ years older"


def _normalize_phrase(value: str) -> str:
    cleaned = re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE)
    return " ".join(cleaned.split())


def _intent_matches(option: str, sender_looking_for: str) -> bool:
    option_key = _normalize_phrase(option)
    sender_key = _normalize_phrase(sender_looking_for)
    if not option_key or not sender_key:
        return False
    return (
        option_key == sender_key
        or sender_key in option_key
        or option_key in sender_key
    )


def _numeric_summary(values: Sequence[int | float]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "median": None,
            "mean": None,
            "min": None,
            "max": None,
        }
    return {
        "count": len(values),
        "median": float(statistics.median(values)),
        "mean": sum(values) / len(values),
        "min": min(values),
        "max": max(values),
    }


class _BucketAcc:
    __slots__ = ("forms", "profiles", "qualified", "sent")

    def __init__(self) -> None:
        self.forms: Counter[str] = Counter()
        self.profiles: set[int] = set()
        self.qualified: set[int] = set()
        self.sent: set[int] = set()

    def add(
        self, display: str, idx: int, qualified: bool, sent: bool
    ) -> None:
        if display:
            self.forms[display] += 1
        self.profiles.add(idx)
        if qualified:
            self.qualified.add(idx)
        if sent:
            self.sent.add(idx)

    def display(self) -> str:
        if not self.forms:
            return ""
        return sorted(
            self.forms.items(), key=lambda item: (-item[1], item[0])
        )[0][0]

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.display(),
            "seen": len(self.profiles),
            "qualified": len(self.qualified),
            "sent": len(self.sent),
        }


@dataclass
class _RedactionTracker:
    active: bool
    hidden_buckets: int = 0
    hidden_profiles: set[int] = field(default_factory=set)
    omitted_dimensions: list[str] = field(default_factory=list)

    def hide(self, profile_ids: set[int]) -> bool:
        if not self.active or len(profile_ids) >= MIN_REDACTED_BUCKET:
            return False
        self.hidden_buckets += 1
        self.hidden_profiles.update(profile_ids)
        return True


class _DimAcc:
    def __init__(self, label: str, kind: str, order: Sequence[str] = ()) -> None:
        self.label = label
        self.kind = kind
        self.order = tuple(order)
        self.buckets: dict[str, _BucketAcc] = {}
        self.present: set[int] = set()

    def add(
        self,
        key: str,
        display: str,
        idx: int,
        qualified: bool,
        sent: bool,
    ) -> None:
        self.present.add(idx)
        bucket = self.buckets.setdefault(key, _BucketAcc())
        bucket.add(display, idx, qualified, sent)

    def _sorted_items(self) -> list[tuple[str, _BucketAcc]]:
        if self.order:
            order_index = {value: i for i, value in enumerate(self.order)}
            return sorted(
                self.buckets.items(),
                key=lambda item: (
                    order_index.get(item[0], len(self.order)),
                    item[0],
                ),
            )
        return sorted(
            self.buckets.items(),
            key=lambda item: (-len(item[1].profiles), item[0]),
        )

    def to_dict(
        self, tracker: _RedactionTracker
    ) -> dict[str, Any]:
        buckets: list[dict[str, Any]] = []
        for _, bucket in self._sorted_items():
            if tracker.hide(bucket.profiles):
                continue
            buckets.append(bucket.to_dict())
        return {
            "label": self.label,
            "kind": self.kind,
            "total": len(self.present),
            "buckets": buckets,
        }


class _CellAcc:
    __slots__ = ("first_forms", "second_forms", "profiles", "qualified", "sent")

    def __init__(self) -> None:
        self.first_forms: Counter[str] = Counter()
        self.second_forms: Counter[str] = Counter()
        self.profiles: set[int] = set()
        self.qualified: set[int] = set()
        self.sent: set[int] = set()

    def add(
        self,
        first: str,
        second: str,
        idx: int,
        qualified: bool,
        sent: bool,
    ) -> None:
        self.first_forms[first] += 1
        self.second_forms[second] += 1
        self.profiles.add(idx)
        if qualified:
            self.qualified.add(idx)
        if sent:
            self.sent.add(idx)

    def first_display(self) -> str:
        return sorted(
            self.first_forms.items(), key=lambda item: (-item[1], item[0])
        )[0][0]

    def second_display(self) -> str:
        return sorted(
            self.second_forms.items(), key=lambda item: (-item[1], item[0])
        )[0][0]


def _dim_kind(label: str) -> str:
    if label in ("Age", "Height"):
        return "numeric"
    if label in MULTI_SELECT_VITALS:
        return "multi"
    return "categorical"


def _dim_order(label: str) -> Sequence[str]:
    if label == "Age":
        return AGE_BAND_ORDER
    if label == "Height":
        return HEIGHT_BAND_ORDER
    return ()


@dataclass(frozen=True)
class _NormProfile:
    idx: int
    qualified: bool
    sent: bool
    age: int | None
    height_cm: int | None
    recognized: frozenset[str]
    values: dict[str, tuple[tuple[str, str], ...]]
    invalid: frozenset[str]
    raw_labels: tuple[str, ...]
    unmapped_labels: tuple[str, ...]


def _is_qualified(profile: Mapping[str, Any]) -> bool:
    qualification = profile.get("qualification")
    if not isinstance(qualification, Mapping):
        return False
    return qualification.get("verdict") == "in_campania"


def _norm_profile(idx: int, profile: Mapping[str, Any]) -> _NormProfile:
    qualified = _is_qualified(profile)
    sent = profile.get("status") == "sent"
    values_map: dict[str, dict[str, str]] = {}
    recognized: set[str] = set()
    invalid: set[str] = set()
    raw_labels: list[str] = []
    unmapped_labels: list[str] = []
    age: int | None = None
    height_cm: int | None = None
    numeric_seen: set[str] = set()

    raw_vitals = profile.get("vitals")
    if not isinstance(raw_vitals, list):
        raw_vitals = []
    for raw in raw_vitals:
        if not isinstance(raw, Mapping):
            continue
        raw_label = raw.get("label")
        if not isinstance(raw_label, str) or not raw_label.strip():
            continue
        raw_label = raw_label.strip()
        raw_labels.append(raw_label)
        canonical = canonical_vital_label(raw_label)
        if canonical is None:
            unmapped_labels.append(raw_label)
            continue
        value = _collapse(raw.get("value"))
        if not value:
            continue
        value = canonical_vital_value(canonical, value)
        if canonical in ("Age", "Height"):
            if canonical in numeric_seen:
                continue
            numeric_seen.add(canonical)
            if canonical == "Age":
                parsed = parse_age(value)
                if parsed is None:
                    invalid.add("Age")
                    recognized.add("Age")
                    values_map.setdefault("Age", {})["unknown"] = "unknown"
                else:
                    age = parsed
                    band = age_band(parsed)
                    recognized.add("Age")
                    values_map.setdefault("Age", {})[band] = band
            else:
                parsed_height = parse_height_cm(value)
                if parsed_height is None:
                    invalid.add("Height")
                    recognized.add("Height")
                    values_map.setdefault("Height", {})["unknown"] = "unknown"
                else:
                    height_cm = parsed_height
                    band = height_band(parsed_height)
                    recognized.add("Height")
                    values_map.setdefault("Height", {})[band] = band
            continue
        if canonical in MULTI_SELECT_VITALS:
            options = split_multi_values(value)
            if not options:
                continue
            recognized.add(canonical)
            bucket_map = values_map.setdefault(canonical, {})
            for option in options:
                bucket_map.setdefault(_value_key(option), option)
            continue
        recognized.add(canonical)
        values_map.setdefault(canonical, {}).setdefault(
            _value_key(value), value
        )

    values = {
        label: tuple(bucket_map.items())
        for label, bucket_map in values_map.items()
    }
    return _NormProfile(
        idx=idx,
        qualified=qualified,
        sent=sent,
        age=age,
        height_cm=height_cm,
        recognized=frozenset(recognized),
        values=values,
        invalid=frozenset(invalid),
        raw_labels=tuple(raw_labels),
        unmapped_labels=tuple(unmapped_labels),
    )


def _convert_bucket_map(
    buckets: Mapping[str, _BucketAcc],
    *,
    order: Sequence[str],
    tracker: _RedactionTracker,
) -> list[dict[str, Any]]:
    if order:
        order_index = {value: i for i, value in enumerate(order)}
        items = sorted(
            buckets.items(),
            key=lambda item: (
                order_index.get(item[0], len(order)),
                item[0],
            ),
        )
    else:
        items = sorted(
            buckets.items(),
            key=lambda item: (-len(item[1].profiles), item[0]),
        )
    result: list[dict[str, Any]] = []
    for _, bucket in items:
        if tracker.hide(bucket.profiles):
            continue
        result.append(bucket.to_dict())
    return result


def _build_cooccurrence(
    norms: Sequence[_NormProfile],
    tracker: _RedactionTracker,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for first_vital, second_vital in COOCCURRENCE_PAIRS:
        cells: dict[tuple[str, str], _CellAcc] = {}
        for norm in norms:
            first_values = norm.values.get(first_vital, ())
            second_values = norm.values.get(second_vital, ())
            if not first_values or not second_values:
                continue
            for first_key, first_display in first_values:
                for second_key, second_display in second_values:
                    cell = cells.setdefault(
                        (first_key, second_key), _CellAcc()
                    )
                    cell.add(
                        first_display,
                        second_display,
                        norm.idx,
                        norm.qualified,
                        norm.sent,
                    )
        ordered_cells = sorted(
            cells.values(),
            key=lambda cell: (
                -len(cell.profiles),
                cell.first_display().casefold(),
                cell.second_display().casefold(),
            ),
        )
        out_cells: list[dict[str, Any]] = []
        for cell in ordered_cells:
            if tracker.hide(cell.profiles):
                continue
            out_cells.append(
                {
                    "first": cell.first_display(),
                    "second": cell.second_display(),
                    "count": len(cell.profiles),
                    "qualified": len(cell.qualified),
                    "sent": len(cell.sent),
                }
            )
        results.append(
            {
                "first_vital": first_vital,
                "second_vital": second_vital,
                "cells": out_cells,
            }
        )
    return results


def _top_option(
    norms: Sequence[_NormProfile], label: str
) -> str | None:
    counts: Counter[str] = Counter()
    displays: dict[str, str] = {}
    for norm in norms:
        for key, display in norm.values.get(label, ()):
            counts[key] += 1
            displays.setdefault(key, display)
    if not counts:
        return None
    best_key = sorted(
        counts, key=lambda key: (-counts[key], displays[key].casefold())
    )[0]
    return displays[best_key]


def _run_summaries(
    runs: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    per_run: list[dict[str, Any]] = []
    drift: list[dict[str, Any]] = []
    for run in runs:
        if not isinstance(run, Mapping):
            continue
        raw_profiles = run.get("profiles")
        if not isinstance(raw_profiles, list):
            continue
        run_profiles = [
            profile for profile in raw_profiles if isinstance(profile, Mapping)
        ]
        if not run_profiles:
            continue
        run_norms = [
            _norm_profile(i, profile)
            for i, profile in enumerate(run_profiles)
        ]
        count = len(run_norms)
        ages = [norm.age for norm in run_norms if norm.age is not None]
        average_vitals = (
            sum(len(norm.recognized) for norm in run_norms) / count
            if count
            else 0.0
        )
        coverage_rate = (
            average_vitals / len(CANONICAL_VITALS)
            if CANONICAL_VITALS
            else 0.0
        )
        run_id = str(run.get("run_id") or "")
        per_run.append(
            {
                "run_id": run_id,
                "profiles": count,
                "average_vitals": average_vitals,
                "coverage_rate": coverage_rate,
            }
        )
        drift.append(
            {
                "run_id": run_id,
                "profiles": count,
                "median_age": (
                    float(statistics.median(ages)) if ages else None
                ),
                "top_dating_intention": _top_option(
                    run_norms, "Dating intentions"
                ),
                "top_relationship_type": _top_option(
                    run_norms, "Relationship type"
                ),
                "average_vitals": average_vitals,
                "coverage_rate": coverage_rate,
            }
        )
    return per_run, drift


def _coerce_sender(sender: Any) -> SenderContext | None:
    if isinstance(sender, SenderContext):
        return sender
    if isinstance(sender, Mapping):
        if "sender" in sender:
            return sender_context_from_config(sender)
        return sender_context_from_config({"sender": sender})
    return None


def _build_sender_stats(
    norms: Sequence[_NormProfile],
    sender: SenderContext | None,
    tracker: _RedactionTracker,
) -> dict[str, Any]:
    if sender is None:
        return {
            "available": False,
            "age_gap": None,
            "shared_languages": None,
            "intent_overlap": None,
        }

    gaps: list[int] = []
    gap_buckets: dict[str, _BucketAcc] = {}
    for norm in norms:
        if norm.age is None:
            continue
        gap = norm.age - sender.age
        gaps.append(gap)
        band = _age_gap_band(gap)
        bucket = gap_buckets.setdefault(band, _BucketAcc())
        bucket.add(band, norm.idx, norm.qualified, norm.sent)
    age_gap = {
        "sender_age": sender.age,
        "summary": _numeric_summary(gaps),
        "buckets": _convert_bucket_map(
            gap_buckets, order=AGE_GAP_BAND_ORDER, tracker=tracker
        ),
    }

    sender_languages: dict[str, str] = {}
    for language in sender.languages:
        sender_languages.setdefault(_value_key(language), language)
    language_buckets: dict[str, _BucketAcc] = {}
    language_displays: dict[str, str] = {}
    profiles_with_languages = 0
    matched_profiles: set[int] = set()
    for norm in norms:
        language_values = norm.values.get("Languages Spoken", ())
        if not language_values:
            continue
        profiles_with_languages += 1
        matched_keys: set[str] = set()
        for key, display in language_values:
            if key not in sender_languages or key in matched_keys:
                continue
            matched_keys.add(key)
            matched_display = sender_languages[key]
            language_displays.setdefault(key, matched_display)
            bucket = language_buckets.setdefault(key, _BucketAcc())
            bucket.add(matched_display, norm.idx, norm.qualified, norm.sent)
        if matched_keys:
            matched_profiles.add(norm.idx)
    shared_languages = {
        "sender_languages": list(sender.languages),
        "profiles_with_languages": profiles_with_languages,
        "matched_profiles": len(matched_profiles),
        "rate": (
            len(matched_profiles) / profiles_with_languages
            if profiles_with_languages
            else 0.0
        ),
        "matches": _convert_bucket_map(
            language_buckets, order=(), tracker=tracker
        ),
    }

    intent_buckets: dict[str, _BucketAcc] = {}
    profiles_with_intentions = 0
    intent_matched_profiles: set[int] = set()
    for norm in norms:
        intent_values = norm.values.get("Dating intentions", ())
        if not intent_values:
            continue
        profiles_with_intentions += 1
        matched_any = False
        for key, display in intent_values:
            if not _intent_matches(display, sender.looking_for):
                continue
            matched_any = True
            bucket = intent_buckets.setdefault(key, _BucketAcc())
            bucket.add(display, norm.idx, norm.qualified, norm.sent)
        if matched_any:
            intent_matched_profiles.add(norm.idx)
    intent_overlap = {
        "sender_looking_for": sender.looking_for,
        "profiles_with_intentions": profiles_with_intentions,
        "matched_profiles": len(intent_matched_profiles),
        "rate": (
            len(intent_matched_profiles) / profiles_with_intentions
            if profiles_with_intentions
            else 0.0
        ),
        "matched_options": _convert_bucket_map(
            intent_buckets, order=(), tracker=tracker
        ),
    }

    return {
        "available": True,
        "age_gap": age_gap,
        "shared_languages": shared_languages,
        "intent_overlap": intent_overlap,
    }


def build_vitals_stats(
    profiles: Sequence[Mapping[str, Any]],
    *,
    runs: Sequence[Mapping[str, Any]] | None = None,
    sender: Any = None,
    redact: bool = False,
) -> dict[str, Any]:
    """Aggregate profile vitals, outcomes, coverage, and optional comparisons."""
    profile_list = [
        profile for profile in (profiles or []) if isinstance(profile, Mapping)
    ]
    norms = [
        _norm_profile(idx, profile)
        for idx, profile in enumerate(profile_list)
    ]
    total = len(norms)
    tracker = _RedactionTracker(active=bool(redact))

    raw_labels: Counter[str] = Counter()
    unmapped_labels: Counter[str] = Counter()
    coverage_counts: Counter[str] = Counter()
    completeness: Counter[int] = Counter()
    invalid_age = 0
    invalid_height = 0

    dims: dict[str, _DimAcc] = {}
    for norm in norms:
        raw_labels.update(norm.raw_labels)
        unmapped_labels.update(norm.unmapped_labels)
        completeness[len(norm.recognized)] += 1
        coverage_counts.update(norm.recognized)
        if "Age" in norm.invalid:
            invalid_age += 1
        if "Height" in norm.invalid:
            invalid_height += 1
        for label, pairs in norm.values.items():
            dim = dims.setdefault(
                label, _DimAcc(label, _dim_kind(label), _dim_order(label))
            )
            for key, display in pairs:
                dim.add(
                    key,
                    display,
                    norm.idx,
                    norm.qualified,
                    norm.sent,
                )

    distributions: dict[str, Any] = {}
    for label in sorted(dims):
        if redact and label in SENSITIVE_VITALS:
            tracker.omitted_dimensions.append(label)
            continue
        distributions[label] = dims[label].to_dict(tracker)

    ages = [norm.age for norm in norms if norm.age is not None]
    heights = [
        norm.height_cm for norm in norms if norm.height_cm is not None
    ]
    age_summary = {**_numeric_summary(ages), "unknown": invalid_age}
    height_summary = {**_numeric_summary(heights), "unknown": invalid_height}

    keyword_buckets: dict[str, _BucketAcc] = {}
    for norm in norms:
        for _, display in norm.values.get("Job", ()):
            for keyword in job_keywords(display):
                bucket = keyword_buckets.setdefault(keyword, _BucketAcc())
                bucket.add(keyword, norm.idx, norm.qualified, norm.sent)
    job_values = (
        distributions.get("Job", {}).get("buckets", [])
        if "Job" in distributions
        else []
    )
    jobs = {
        "values": job_values,
        "keywords": _convert_bucket_map(
            keyword_buckets, order=(), tracker=tracker
        ),
    }

    coverage = {
        label: {
            "count": coverage_counts.get(label, 0),
            "total": total,
            "rate": (
                coverage_counts.get(label, 0) / total if total else 0.0
            ),
        }
        for label in CANONICAL_VITALS
    }

    per_run, drift = _run_summaries(runs or ())

    quality = {
        "raw_labels": [
            {"label": label, "count": count}
            for label, count in sorted(
                raw_labels.items(), key=lambda item: (-item[1], item[0])
            )
        ],
        "unmapped_labels": [
            {"label": label, "count": count}
            for label, count in sorted(
                unmapped_labels.items(),
                key=lambda item: (-item[1], item[0]),
            )
        ],
        "invalid_values": {
            "Age": invalid_age,
            "Height": invalid_height,
        },
        "completeness": [
            {"vitals_count": count, "profiles": profiles_count}
            for count, profiles_count in sorted(completeness.items())
        ],
        "per_run": per_run,
    }

    cooccurrence = _build_cooccurrence(norms, tracker)
    sender_stats = _build_sender_stats(
        norms, _coerce_sender(sender), tracker
    )

    qualified = sum(1 for norm in norms if norm.qualified)
    sent = sum(1 for norm in norms if norm.sent)
    return {
        "available": total > 0,
        "profile_count": total,
        "outcome_counts": {
            "seen": total,
            "qualified": qualified,
            "sent": sent,
        },
        "distributions": distributions,
        "age_summary": age_summary,
        "height_summary": height_summary,
        "jobs": jobs,
        "coverage": coverage,
        "quality": quality,
        "cooccurrence": cooccurrence,
        "drift": drift,
        "sender": sender_stats,
        "redaction": {
            "redacted": bool(redact),
            "omitted_dimensions": sorted(tracker.omitted_dimensions),
            "hidden_buckets": tracker.hidden_buckets,
            "hidden_profiles": len(tracker.hidden_profiles),
        },
    }
