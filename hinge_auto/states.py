"""Screen-state classification from accessibility nodes.

All heuristics here are pure functions over node lists so they can be tested
offline. Like-flow selectors are finalized from real device dumps captured in
`finalize-hinge-discover-selectors`; states still fail closed when no pattern
matches. Pure profile extraction lives in `hinge_auto.profile` and is
re-exported here for compatibility.
"""

from __future__ import annotations

import re
from typing import Iterable, Sequence

from hinge_auto.profile import (
    LIKE_PATTERNS,
    SAVE_PATTERN,
    SKIP_PATTERN,
    Profile,
    Prompt,
    extract_profile,
    is_chrome_label,
    shorten_detail,
)
from hinge_auto.ui import Node

DISCOVER_PROFILE = "discover_profile"
LIMIT_PROMPT = "limit_prompt"
LIKE_COMPOSER = "like_composer"
SEND_CONFIRMATION = "send_confirmation"
UNKNOWN_SCREEN = "unknown_screen"

# --- Observed like-flow selectors ------------------------------------------
# Captured from the connected phone in a supervised session (2026-12-23):
# - composer: "Edit comment", "Send a Rose", "Send like"; after typing,
#   "Send a Rose with message" and "Send like with message".
# - send-confirmation upsell sheet: "Send a Rose instead?", "Send a Rose",
#   "Close sheet", "Send Like anyway". Only "Send Like anyway" commits the
#   like; "Send a Rose" is a paid action and is never tapped.
COMPOSER_INPUT_PATTERNS = (
    re.compile(r"^edit\s+comment$", re.I),
    # Alternate wording kept for other app versions.
    re.compile(r"^(?:add|write|leave)\s+a?\s*comment\b", re.I),
    re.compile(r"^say\s+something\b", re.I),
    re.compile(r"^comment(?:\s+here)?$", re.I),
)
SEND_PATTERNS = (
    re.compile(r"^send(?:\s+(?:like|comment))?(?:\s+with\s+message)?$", re.I),
)
SEND_CONFIRMATION_PATTERNS = (
    re.compile(r"^send\s+a\s+rose\s+instead\?$", re.I),
    re.compile(r"^send\s+like\s+anyway$", re.I),
)
CONFIRM_SEND_PATTERNS = (
    re.compile(r"^send\s+like\s+anyway$", re.I),
)


def iter_labels(nodes: Sequence[Node]) -> Iterable[str]:
    for node in nodes:
        for value in node.labels():
            yield value


def find_label(
    nodes: Sequence[Node],
    patterns: Sequence[re.Pattern[str]] | re.Pattern[str],
) -> Node | None:
    """Return the first node with text/content-desc matching any pattern."""
    if isinstance(patterns, re.Pattern):
        patterns = (patterns,)
    for node in nodes:
        for value in node.labels():
            for pattern in patterns:
                if pattern.search(value):
                    return node
    return None


def has_label(
    nodes: Sequence[Node],
    patterns: Sequence[re.Pattern[str]] | re.Pattern[str],
) -> bool:
    return find_label(nodes, patterns) is not None


def is_limit_screen(nodes: Sequence[Node], limit_markers: Sequence[str] = ()) -> bool:
    labels = [label.casefold() for label in iter_labels(nodes)]
    for marker in limit_markers:
        needle = marker.strip().casefold()
        if needle and any(needle in label for label in labels):
            return True
    return False


def _node_y(node: Node) -> int:
    x1, y1, x2, y2 = node.bounds
    if x2 > x1 or y2 > y1:
        return y1
    return node.center[1]


def find_card_anchor(
    nodes: Sequence[Node], prompt: Prompt
) -> Node | None:
    """Locate the node displaying a prompt card's anchor/topic."""
    anchor = prompt.anchor.strip()
    topic = prompt.topic.strip()
    if anchor:
        for node in nodes:
            for value in node.labels():
                if value.strip() == anchor:
                    return node
    if topic:
        for node in nodes:
            for value in node.labels():
                stripped = value.strip()
                if topic in stripped and stripped.casefold().startswith(
                    ("prompt", "photo prompt", "video prompt")
                ):
                    return node
    return None


def find_card_like_control(
    nodes: Sequence[Node], prompt: Prompt
) -> Node | None:
    """Find the Like control belonging to the prompt card nearest to its anchor."""
    anchor_node = find_card_anchor(nodes, prompt)
    if anchor_node is None:
        return None
    like_nodes: list[Node] = []
    for node in nodes:
        if any(
            pattern.search(value.strip())
            for value in node.labels()
            for pattern in LIKE_PATTERNS
        ):
            like_nodes.append(node)
    if not like_nodes:
        return None
    if prompt.kind == "photo":
        preferred = [
            node
            for node in like_nodes
            if any("photo" in value.casefold() for value in node.labels())
        ]
    else:
        preferred = [
            node
            for node in like_nodes
            if all(
                "photo" not in value.casefold()
                and "video" not in value.casefold()
                for value in node.labels()
            )
        ]
    candidates = preferred or like_nodes
    anchor_y = _node_y(anchor_node)
    return min(
        candidates,
        key=lambda node: (
            abs(_node_y(node) - anchor_y),
            _node_y(node),
            node.center[0],
        ),
    )


def classify_screen(
    nodes: Sequence[Node], limit_markers: Sequence[str] = ()
) -> str:
    """Classify the current screen from its accessibility nodes.

    More specific modal states (limit prompt, composer, send confirmation) are
    checked before Discover so overlays that still expose underlying Discover
    controls do not get mistaken for a fresh profile.
    """
    if is_limit_screen(nodes, limit_markers):
        return LIMIT_PROMPT
    if has_label(nodes, COMPOSER_INPUT_PATTERNS) and has_label(nodes, SEND_PATTERNS):
        return LIKE_COMPOSER
    if has_label(nodes, SEND_CONFIRMATION_PATTERNS):
        return SEND_CONFIRMATION
    has_skip = has_label(nodes, SKIP_PATTERN)
    has_like = has_label(nodes, LIKE_PATTERNS)
    has_save = has_label(nodes, SAVE_PATTERN)
    # Scroll-aware Discover: mid-scroll dumps (for example the vitals block)
    # may not expose a Like control, but persistent Skip/Save profile chrome
    # still identifies the profile page. Overlays above always win.
    if has_skip and (has_like or has_save):
        return DISCOVER_PROFILE
    return UNKNOWN_SCREEN
