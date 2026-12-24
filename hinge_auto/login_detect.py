"""Pure Hinge login/ANR screen classification over accessibility nodes.

The classifier never echoes raw node labels: callers receive a short,
machine-readable status (`discover`, `login_required:<stage>`, `anr:<x> <y>`,
or `other`) so phone numbers, email addresses, or profile text from a UI dump
cannot leak into logs or notifications.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Iterable, Sequence

from hinge_auto import states
from hinge_auto.ui import Node, parse_dump

DISCOVER = "discover"
LIMIT_PROMPT = "limit_prompt"
OTHER = "other"
LOGIN_REQUIRED_PREFIX = "login_required:"
ANR_PREFIX = "anr:"

STAGES = (
    "welcome",
    "sign_in_options",
    "phone_entry",
    "sms_code",
    "new_device_notice",
    "email_code",
    "privacy_consent",
)

# Exact normalized accessibility labels observed in the Hinge login flow.
STAGE_MARKERS: dict[str, frozenset[str]] = {
    "welcome": frozenset(
        {
            "sign in",
            "welcome to hinge",
            "welcome back",
        }
    ),
    "sign_in_options": frozenset(
        {
            "sign in with phone number",
            "sign in with phone",
        }
    ),
    "phone_entry": frozenset(
        {
            "what's your phone number?",
            "what's your phone number",
        }
    ),
    "sms_code": frozenset(
        {
            "enter your verification code",
            "enter your verification code.",
            "enter the verification code",
        }
    ),
    "new_device_notice": frozenset(
        {
            "you're on a new device, let's get you verified",
            "you're on a new device, let's get you verified.",
        }
    ),
    "email_code": frozenset(
        {
            "we emailed you a verification code",
            "we emailed you a verification code.",
        }
    ),
    "privacy_consent": frozenset(
        {
            "we value your privacy",
            "we value your privacy.",
        }
    ),
}

DISCOVER_RE = re.compile(
    r"(?:like\s+photo|like\s+prompt|like\s+video\s+prompt|^skip\s+\S)",
    re.IGNORECASE,
)
ANR_MARKERS = (
    "isn't responding",
    "is not responding",
    "keeps stopping",
)

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "´": "'"})
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_label(value: str) -> str:
    """Normalize whitespace, curly apostrophes, and case for exact matching."""
    return _WHITESPACE_RE.sub(" ", value.translate(_APOSTROPHES).strip()).casefold()


def iter_labels(nodes: Sequence[Node]) -> Iterable[str]:
    for node in nodes:
        for value in (node.text, node.desc):
            if value:
                yield value


def has_discover_controls(nodes: Sequence[Node]) -> bool:
    for node in nodes:
        for value in (node.text, node.desc):
            normalized = _WHITESPACE_RE.sub(" ", value.translate(_APOSTROPHES).strip())
            if DISCOVER_RE.search(normalized):
                return True
    return False


def has_anr_marker(nodes: Sequence[Node]) -> bool:
    for label in iter_labels(nodes):
        normalized = normalize_label(label)
        if any(marker in normalized for marker in ANR_MARKERS):
            return True
    return False


def find_anr_wait(nodes: Sequence[Node]) -> tuple[int, int] | None:
    """Return the centre of an Android ANR dialog's `Wait` button, if present."""
    if not has_anr_marker(nodes):
        return None
    for node in nodes:
        if normalize_label(node.text) != "wait":
            continue
        x1, y1, x2, y2 = node.bounds
        if x2 > x1 or y2 > y1:
            return ((x1 + x2) // 2, (y1 + y2) // 2)
        return (int(node.center[0]), int(node.center[1]))
    return None


def detect_login_stage(nodes: Sequence[Node]) -> str | None:
    """Return the most specific recognized login stage, or None."""
    labels = {normalize_label(label) for label in iter_labels(nodes)}
    # Check specific markers before the broad welcome `Sign in` button.
    for stage in (
        "privacy_consent",
        "email_code",
        "sms_code",
        "new_device_notice",
        "phone_entry",
        "sign_in_options",
        "welcome",
    ):
        if labels & STAGE_MARKERS[stage]:
            return stage
    return None


def has_italy_country_code(nodes: Sequence[Node]) -> bool:
    """Whether the visible country selector shows Italy +39."""
    labels = [normalize_label(label) for label in iter_labels(nodes)]
    if any("italy" in label and "+39" in label for label in labels):
        return True
    return any(label == "italy" for label in labels) and any(
        "+39" in label for label in labels
    )


def find_label_node(
    nodes: Sequence[Node], label: str, *, exact: bool = True
) -> Node | None:
    """Locate a node by normalized label (case-insensitive)."""
    wanted = normalize_label(label)
    for node in nodes:
        for value in (node.text, node.desc):
            if not value:
                continue
            normalized = normalize_label(value)
            if (normalized == wanted) if exact else (wanted in normalized):
                return node
    return None


def classify_nodes(
    nodes: Sequence[Node], limit_markers: Sequence[str] = ()
) -> str:
    """Classify one UI dump into a PII-free machine-readable status line."""
    # Match states.classify_screen: limit/subscription overlays take precedence
    # even when underlying Discover or login controls are still exposed.
    if limit_markers and states.is_limit_screen(nodes, limit_markers):
        return LIMIT_PROMPT
    if has_discover_controls(nodes):
        return DISCOVER
    wait_xy = find_anr_wait(nodes)
    if wait_xy is not None:
        return f"{ANR_PREFIX}{wait_xy[0]} {wait_xy[1]}"
    # An Android ANR/stop dialog must never fall through as login expiry.
    if has_anr_marker(nodes):
        return OTHER
    stage = detect_login_stage(nodes)
    if stage is not None:
        return f"{LOGIN_REQUIRED_PREFIX}{stage}"
    return OTHER


def classify_dump(xml: str, limit_markers: Sequence[str] = ()) -> str:
    """Parse a `uiautomator dump` XML document and classify it."""
    return classify_nodes(parse_dump(xml), limit_markers=limit_markers)


def load_limit_markers(path: str | os.PathLike[str]) -> tuple[str, ...]:
    """Read and validate `limit_markers` from a config.json file."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read config {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("config must be a JSON object")
    markers = data.get("limit_markers", [])
    if not isinstance(markers, list) or not all(
        isinstance(marker, str) for marker in markers
    ):
        raise ValueError("config.limit_markers must be a list of strings")
    return tuple(markers)


def _parse_cli(argv: Sequence[str]) -> str | None:
    config_path: str | None = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--config":
            if index + 1 >= len(argv):
                raise ValueError("--config requires a path")
            config_path = argv[index + 1]
            index += 2
        elif arg.startswith("--config="):
            config_path = arg.split("=", 1)[1]
            if not config_path:
                raise ValueError("--config requires a path")
            index += 1
        else:
            raise ValueError(f"unexpected argument: {arg}")
    return config_path


def main(argv: list[str] | None = None) -> int:
    """Classify UI XML from stdin: `python3 -m hinge_auto.login_detect`."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        config_path = _parse_cli(args)
    except ValueError as exc:
        print(
            "usage: python3 -m hinge_auto.login_detect "
            f"[--config PATH] < dump.xml ({exc})",
            file=sys.stderr,
        )
        return 2
    markers: tuple[str, ...] = ()
    if config_path is not None:
        try:
            markers = load_limit_markers(config_path)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    xml = sys.stdin.read()
    print(classify_dump(xml, limit_markers=markers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
