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
    COMBINED_PROMPT_PATTERN,
    LIKE_PATTERNS,
    PHOTO_CARD_PATTERN,
    PHOTO_PROMPT_PATTERN,
    PROMPT_PATTERN,
    SAVE_PATTERN,
    SKIP_PATTERN,
    VIDEO_PROMPT_PATTERN,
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


def _bounds_valid(node: Node) -> bool:
    x1, y1, x2, y2 = node.bounds
    return x2 > x1 or y2 > y1


def _node_top(node: Node) -> int:
    if _bounds_valid(node):
        return node.bounds[1]
    return node.center[1]


def _node_contains(container: Node, candidate: Node) -> bool:
    if not _bounds_valid(container):
        return False
    x1, y1, x2, y2 = container.bounds
    cx, cy = candidate.center
    return x1 <= cx <= x2 and y1 <= cy <= y2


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


BOTTOM_NAV_LABELS = frozenset(
    {"discover", "standouts", "likes you", "matches", "profile hub"}
)
TOP_CHROME_MARKERS = ("dating preferences", "filter options")
SAFE_TAP_MARGIN = 20


def _bottom_nav_top(nodes: Sequence[Node]) -> int | None:
    tops = [
        node.bounds[1]
        for node in nodes
        if node.bounds[3] > node.bounds[1]
        and any(
            value.strip().casefold() in BOTTOM_NAV_LABELS
            for value in node.labels()
        )
    ]
    return min(tops) if tops else None


def is_safe_tap_target(node: Node, nodes: Sequence[Node]) -> bool:
    """Return False when persistent top chrome or bottom nav covers a control."""
    y = node.center[1]
    top_limit = 0
    for other in nodes:
        x1, y1, x2, y2 = other.bounds
        if x2 <= x1 or y2 <= y1:
            continue
        for value in other.labels():
            folded = value.strip().casefold()
            if folded in TOP_CHROME_MARKERS or folded.startswith(
                "signals filter"
            ):
                top_limit = max(top_limit, y2)
                break
    if y <= top_limit + SAFE_TAP_MARGIN:
        return False
    nav_top = _bottom_nav_top(nodes)
    if nav_top is not None and y >= nav_top - SAFE_TAP_MARGIN:
        return False
    return True


def _prompt_heading_label(label: str) -> bool:
    stripped = label.strip()
    return bool(
        COMBINED_PROMPT_PATTERN.match(stripped)
        or PROMPT_PATTERN.match(stripped)
        or PHOTO_PROMPT_PATTERN.match(stripped)
        or VIDEO_PROMPT_PATTERN.match(stripped)
    )


def _is_photo_card_node(node: Node) -> bool:
    return any(
        PHOTO_CARD_PATTERN.match(value.strip()) for value in node.labels()
    )


def _save_pick(candidates: Sequence[Node]) -> Node:
    return min(
        candidates,
        key=lambda node: (
            node.center[1],
            node.center[0],
        ),
    )


def find_card_like_control(
    nodes: Sequence[Node], prompt: Prompt
) -> Node | None:
    """Find the Like control belonging to the chosen prompt card.

    Card geometry matters: a prompt card's anchor text may span the whole card
    and enclose its own Like control, while the previous card's Like control
    sits above the anchor. Selecting the globally nearest Like control by
    top-edge distance therefore picked the card above when both were visible.
    Prefer controls contained by the anchor card (or its photo card), then
    only controls below the anchor and before any later card heading, and
    never fall back to a control for a different prompt kind (for example a
    text prompt must not tap `Like photo prompt`).
    """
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
        candidates = [
            node
            for node in like_nodes
            if any("photo" in value.casefold() for value in node.labels())
        ]
    else:
        candidates = [
            node
            for node in like_nodes
            if all(
                "photo" not in value.casefold()
                and "video" not in value.casefold()
                for value in node.labels()
            )
        ]
    if not candidates:
        return None

    selected: Node | None = None
    contained = [
        node for node in candidates if _node_contains(anchor_node, node)
    ]
    if contained:
        selected = _save_pick(contained)
    elif prompt.kind == "photo":
        anchor_top = _node_top(anchor_node)
        photo_cards = sorted(
            (
                node
                for node in nodes
                if _is_photo_card_node(node)
                and _node_top(node) >= anchor_top
                and node is not anchor_node
            ),
            key=lambda node: (_node_top(node), node.center[0]),
        )
        for card in photo_cards:
            inside = [
                node for node in candidates if _node_contains(card, node)
            ]
            if inside:
                selected = _save_pick(inside)
                break

    if selected is None:
        anchor_top = _node_top(anchor_node)
        anchor_label = anchor_node.label.strip()
        below: list[Node] = []
        for node in candidates:
            if node.center[1] < anchor_top:
                continue
            blocked = False
            for other in nodes:
                if other is anchor_node or other.center[1] >= node.center[1]:
                    continue
                if _node_top(other) <= anchor_top:
                    continue
                if any(
                    value.strip() == anchor_label
                    for value in other.labels()
                ):
                    continue
                if any(_prompt_heading_label(v) for v in other.labels()):
                    blocked = True
                    break
            if not blocked:
                below.append(node)
        if below:
            selected = min(
                below,
                key=lambda node: (
                    node.center[1] - anchor_top,
                    _node_top(node),
                    node.center[0],
                ),
            )

    if selected is None or not is_safe_tap_target(selected, nodes):
        return None
    return selected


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
    # `Send like`/`Send Like` is unique to the composer; recognize it even
    # when the comment field label is clipped or not exposed by the dump.
    if has_label(nodes, SEND_PATTERNS):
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
