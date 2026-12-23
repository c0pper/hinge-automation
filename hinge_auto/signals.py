"""Text normalization and whole-word Italian-signal matching."""

from __future__ import annotations

import re
import unicodedata
from typing import Mapping, Sequence


def normalize(text: str) -> str:
    """Accent-insensitive, case-insensitive, whitespace-collapsed text."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped.casefold()).strip()


def _match_signal(normalized_text: str, normalized_signal: str) -> bool:
    if not normalized_signal:
        return False
    if re.search(r"\w", normalized_signal, flags=re.UNICODE):
        pattern = re.compile(
            r"(?<!\w)" + re.escape(normalized_signal) + r"(?!\w)", re.UNICODE
        )
        return pattern.search(normalized_text) is not None
    # Emoji/flags (and any other non-word signal) match as direct substrings.
    return normalized_signal in normalized_text


def match_signals(
    text: str, signal_groups: Mapping[str, Sequence[str]]
) -> list[str]:
    """Return configured signals found in `text` as whole words/phrases."""
    normalized_text = normalize(text)
    if not normalized_text:
        return []
    matches: list[str] = []
    for signals in signal_groups.values():
        for signal in signals:
            normalized_signal = normalize(signal)
            if signal in matches:
                continue
            if _match_signal(normalized_text, normalized_signal):
                matches.append(signal)
    return matches


def is_qualified(
    text: str, signal_groups: Mapping[str, Sequence[str]]
) -> bool:
    return bool(match_signals(text, signal_groups))
