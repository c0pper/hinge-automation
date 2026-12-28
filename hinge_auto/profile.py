"""Pure profile extraction: ordered snapshots, stitching, and card parsing."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Mapping, Sequence

from hinge_auto.ui import Node
from hinge_auto.vital_labels import VITAL_DISPLAY

# --- Shared selector patterns ---------------------------------------------
LIKE_PATTERNS = (
    re.compile(r"^like(?:\s+(?:photo|video))?(?:\s+prompt)?$", re.I),
)
SKIP_PATTERN = re.compile(r"^skip\s+(?P<name>.+)$", re.I)
SAVE_PATTERN = re.compile(r"^save\s+(?P<name>.+?)['’]s\s+profile", re.I)

# Persistent Discover chrome and action controls.
CHROME_PATTERNS = (
    re.compile(
        r"^(?:discover|standouts|likes|likes\s+you|matches|mutual|sparks|profile|"
        r"profile\s+hub|settings|preferences|dating\s+preferences|filters?|hinge|"
        r"hinge\+?|get\s+hinge\+?|upgrade(?:\s+now)?|home|chat|chats|menu|more|"
        r"close|back|next|previous|view\s+profile|report|block|share|notifications?|"
        r"edit\s+comment|send\s+a\s+rose|send\s+like|selfie\s+verified|"
        r"active\s+today|close\s+sheet|send\s+like\s+anyway)"
        r"(?:,\s*\d+\s+new\b.*)?$",
        re.I,
    ),
    re.compile(
        r"^(?:[a-z]+(?:\s+[a-z]+)*)\s+filter(?:\s+options)?(?:,\s*.+)?$", re.I
    ),
    re.compile(r"^like(?:\s+(?:photo|video))?(?:\s+prompt)?$", re.I),
    re.compile(r"^skip(?:\s+\S.*)?$", re.I),
    re.compile(r"^save\s+.+?['’]s\s+profile(?:\s+for\s+later)?$", re.I),
    re.compile(r"^undo\s+last\s+skip$", re.I),
    re.compile(r"^.+?['’]s\s+photo$", re.I),
    re.compile(r"^\d+\s*(?:of|/)\s*\d+$", re.I),
    re.compile(r"^send\s+a\s+rose(?:\s+instead\?)?(?:\s+with\s+message)?$", re.I),
)

# Volatile media labels such as elapsed time and mute controls.
VOLATILE_PATTERNS = (
    re.compile(r"^elapsed\s+time\b.*$", re.I),
    re.compile(r"^(?:un)?mute(?:\s+video)?$", re.I),
    re.compile(r"^(?:play|pause)(?:\s+video)?$", re.I),
    re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$", re.I),
    re.compile(r"^(?:video\s+)?(?:playing|paused)$", re.I),
    re.compile(
        r"^\d+\s*(?:seconds?|secs?|minutes?|mins?)(?:\s+(?:remaining|elapsed|left))?$",
        re.I,
    ),
    re.compile(r"^(?:video\s+)?(?:progress|seek|scrub).*$", re.I),
)

COMBINED_PROMPT_PATTERN = re.compile(
    r"^prompt\s*:\s*(?P<topic>.*?)\s+answer\s*:\s*(?P<answer>.+)$",
    re.I | re.S,
)
PROMPT_PATTERN = re.compile(r"^prompt\s*:\s*(?P<topic>.*)$", re.I | re.S)
ANSWER_PATTERN = re.compile(r"^answer\s*:\s*(?P<answer>.*)$", re.I | re.S)
OPTION_PATTERN = re.compile(r"^option\s*:\s*(?P<option>.*)$", re.I | re.S)
PHOTO_PROMPT_PATTERN = re.compile(
    r"^photo\s+prompt\s*:\s*(?P<topic>.*)$", re.I | re.S
)
VIDEO_PROMPT_PATTERN = re.compile(
    r"^video\s+prompt\s*:\s*(?P<topic>.*)$", re.I | re.S
)
PHOTO_CARD_PATTERN = re.compile(r"^(?P<name>.+?)['’]s\s+photo$", re.I)
VIDEO_CARD_PATTERN = re.compile(r"^(?P<name>.+?)['’]s\s+video$", re.I)
VIDEO_LABEL_PATTERN = re.compile(r"^(?:video|play\s+video|pause\s+video)$", re.I)

VITAL_COMBINED_PATTERN = re.compile(
    r"^(?P<label>[A-Za-z][A-Za-z /'\-]{0,30}?)\s*:\s*(?P<value>.+)$"
)

TOKEN_CONTENT = "content"
TOKEN_PHOTO_CARD = "photo_card"
TOKEN_VIDEO = "video"
TOKEN_CHROME = "chrome"
TOKEN_VOLATILE = "volatile"
TOKEN_ROW_TOLERANCE = 24


def is_volatile_label(label: str) -> bool:
    stripped = label.strip()
    return any(pattern.match(stripped) for pattern in VOLATILE_PATTERNS)


def is_chrome_label(label: str) -> bool:
    stripped = label.strip()
    return any(pattern.match(stripped) for pattern in CHROME_PATTERNS)


def classify_label(label: str) -> str:
    """Classify one accessibility label for extraction and stitching."""
    stripped = label.strip()
    if not stripped:
        return TOKEN_CHROME
    if is_volatile_label(stripped):
        return TOKEN_VOLATILE
    if PHOTO_CARD_PATTERN.match(stripped):
        return TOKEN_PHOTO_CARD
    if (
        VIDEO_PROMPT_PATTERN.match(stripped)
        or VIDEO_CARD_PATTERN.match(stripped)
        or VIDEO_LABEL_PATTERN.match(stripped)
    ):
        return TOKEN_VIDEO
    if is_chrome_label(stripped):
        return TOKEN_CHROME
    return TOKEN_CONTENT


@dataclass(frozen=True)
class Token:
    """One ordered accessibility label with its position and category."""

    label: str
    kind: str = TOKEN_CONTENT
    y: int = 0
    x: int = 0


@dataclass(frozen=True)
class StitchedToken:
    """One stitched stable label with its occurrence index for duplicates."""

    label: str
    kind: str
    occurrence: int = 0


def _node_xy(node: Node) -> tuple[int, int]:
    x1, y1, x2, y2 = node.bounds
    if x2 > x1 or y2 > y1:
        return x1, y1
    return node.center[0], node.center[1]


def ordered_tokens(nodes: Sequence[Node]) -> list[Token]:
    """Return node labels ordered top-to-bottom, left-to-right."""
    entries: list[tuple[int, int, int, int, Token]] = []
    seen: set[tuple[str, int, int]] = set()
    order = 0
    for node in nodes:
        x, y = _node_xy(node)
        for label in node.labels():
            stripped = label.strip()
            if not stripped:
                continue
            key = (stripped, x, y)
            if key in seen:
                continue
            seen.add(key)
            entries.append(
                (
                    y,
                    x,
                    order,
                    0,
                    Token(
                        label=stripped,
                        kind=classify_label(stripped),
                        y=y,
                        x=x,
                    ),
                )
            )
            order += 1
    entries.sort(key=lambda entry: (entry[0], entry[1], entry[2], entry[3]))
    ordered: list[Token] = []
    row: list[tuple[int, int, int, int, Token]] = []
    row_y = 0
    for entry in entries:
        if row and entry[0] - row_y > TOKEN_ROW_TOLERANCE:
            row.sort(key=lambda item: (item[1], item[0], item[2], item[3]))
            ordered.extend(item[4] for item in row)
            row = []
        if not row:
            row_y = entry[0]
        row.append(entry)
    if row:
        row.sort(key=lambda item: (item[1], item[0], item[2], item[3]))
        ordered.extend(item[4] for item in row)
    return ordered


def stable_content(tokens: Sequence[Token]) -> list[Token]:
    """Keep content and stable media anchors, dropping chrome and volatile labels."""
    return [
        token
        for token in tokens
        if token.kind not in (TOKEN_CHROME, TOKEN_VOLATILE)
    ]


def extract_stable_tokens(nodes: Sequence[Node]) -> list[Token]:
    """Convenience: ordered tokens for nodes with chrome/volatile labels removed."""
    return stable_content(ordered_tokens(nodes))


def tokens_from_labels(labels: Sequence[str]) -> list[Token]:
    """Build ordered tokens directly from labels (used by pure tests)."""
    return [
        Token(label=label, kind=classify_label(label), y=index)
        for index, label in enumerate(labels)
    ]


def stitch_snapshots(snapshots: Sequence[Sequence[Token]]) -> list[StitchedToken]:
    """Stitch ordered token snapshots by largest suffix/prefix label overlap.

    Repeated labels within one snapshot are preserved with distinct occurrence
    indexes in the stitched result.
    """
    stitched: list[StitchedToken] = []
    counts: Counter[str] = Counter()
    for raw_snapshot in snapshots:
        snapshot = stable_content(raw_snapshot)
        labels = [token.label for token in snapshot]
        if not labels:
            continue
        previous_labels = [token.label for token in stitched]
        max_overlap = min(len(previous_labels), len(labels))
        overlap = 0
        for size in range(max_overlap, 0, -1):
            if previous_labels[-size:] == labels[:size]:
                overlap = size
                break
        for token in snapshot[overlap:]:
            stitched.append(
                StitchedToken(
                    label=token.label,
                    kind=token.kind,
                    occurrence=counts[token.label],
                )
            )
            counts[token.label] += 1
    return stitched


def shorten_detail(answer: str, max_len: int = 80) -> str:
    """Trim a prompt answer to one short clause/sentence for {detail}."""
    text = " ".join(answer.split())
    if not text:
        return ""
    first = re.split(r"(?<=[.!?;])\s+|,\s+", text, maxsplit=1)[0].strip()
    first = first.rstrip(" .!?;:,")
    if len(first) > max_len:
        cut = first[:max_len]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        first = cut.rstrip(" ,;:-")
    return first


@dataclass(frozen=True)
class Prompt:
    """One eligible profile prompt card."""

    kind: str = "text"  # "text", "option", or "photo"
    topic: str = ""
    answer: str = ""
    options: tuple[str, ...] = ()
    anchor: str = ""
    photo_index: int | None = None
    screenshot_path: str = ""

    @property
    def like_label(self) -> str:
        if self.kind == "photo":
            return "Like photo prompt"
        return "Like prompt"

    def detail(self, photo_description: str = "") -> str:
        if self.kind == "photo":
            return shorten_detail(photo_description)
        if self.kind == "option" and self.options:
            return shorten_detail(self.options[0])
        if self.answer:
            return shorten_detail(self.answer)
        if self.options:
            return shorten_detail(self.options[0])
        return ""


@dataclass(frozen=True)
class Vital:
    """One structured profile vital field."""

    label: str
    value: str


@dataclass(frozen=True)
class Profile:
    """Extracted profile data with compatibility fields for opener rendering."""

    name: str = ""
    topic: str = ""
    detail: str = ""
    visible_text: str = ""
    prompts: tuple[Prompt, ...] = ()
    vitals: tuple[Vital, ...] = ()
    photo_card_count: int = 0
    incomplete: bool = False
    selected_prompt: Prompt | None = None
    video_cards_excluded: int = 0

    @property
    def cards(self) -> tuple[Prompt, ...]:
        return self.prompts

    def fields(self) -> dict[str, str]:
        return {"name": self.name, "detail": self.detail, "topic": self.topic}

    def identity(self) -> tuple[str, str]:
        return (
            " ".join(self.name.casefold().split()),
            " ".join(self.visible_text.casefold().split()),
        )

    def with_selected_prompt(
        self, prompt: Prompt, photo_description: str = ""
    ) -> Profile:
        """Return a view whose opener fields come from the selected prompt."""
        return replace(
            self,
            topic=prompt.topic,
            detail=prompt.detail(photo_description),
            selected_prompt=prompt,
        )


@dataclass
class _PromptBuilder:
    kind: str
    topic: str
    anchor: str
    answer: str = ""
    options: list[str] | None = None
    photo_index: int | None = None

    def build(self) -> Prompt:
        return Prompt(
            kind=self.kind,
            topic=self.topic,
            answer=self.answer,
            options=tuple(self.options or ()),
            anchor=self.anchor,
            photo_index=self.photo_index,
        )


def _extract_name(tokens: Sequence[Token]) -> str:
    skip_name = ""
    save_name = ""
    for token in tokens:
        match = SKIP_PATTERN.match(token.label)
        if match and not skip_name:
            skip_name = match.group("name").strip()
        match = SAVE_PATTERN.match(token.label)
        if match and not save_name:
            save_name = match.group("name").strip()
    return skip_name or save_name


def _fallback_header_name(tokens: Sequence[Token]) -> str:
    """Use the topmost plain content label as the name on chrome variants.

    Standouts profiles expose a plain ``Skip`` control without the profile
    name and have no Save button, while the profile title (for example
    ``Ros``) appears as the first content token below the top bar.
    """
    for token in tokens:
        if token.kind != TOKEN_CONTENT:
            continue
        label = token.label.strip()
        if not label or _is_structural_label(label) or is_vital_label(label):
            continue
        return label
    return ""


def _vital_display(label: str) -> str | None:
    return VITAL_DISPLAY.get(" ".join(label.casefold().split()))


def is_vital_label(label: str) -> bool:
    """Return True when a label names a recognised vital (including `Label: value`)."""
    stripped = label.strip()
    if not stripped:
        return False
    if _vital_display(stripped) is not None:
        return True
    combined = VITAL_COMBINED_PATTERN.match(stripped)
    return bool(
        combined and _vital_display(combined.group("label")) is not None
    )


def _point_in_bounds(point: tuple[int, int], bounds: tuple[int, int, int, int]) -> bool:
    x, y = point
    x1, y1, x2, y2 = bounds
    return x1 <= x <= x2 and y1 <= y <= y2


def _intersection_area(
    first: tuple[int, int, int, int], second: tuple[int, int, int, int]
) -> int:
    x1 = max(first[0], second[0])
    y1 = max(first[1], second[1])
    x2 = min(first[2], second[2])
    y2 = min(first[3], second[3])
    if x2 <= x1 or y2 <= y1:
        return 0
    return (x2 - x1) * (y2 - y1)


def find_horizontal_vitals_container(nodes: Sequence[Node]) -> Node | None:
    """Find a clear horizontally scrollable vital strip such as the Age row.

    A strip overlapped by a clickable floating action (for example Save/Skip,
    which can hide the Age label or intercept the reverse gesture) is skipped
    until a later vertical snapshot shows it unobstructed.
    """
    candidates: list[Node] = []
    for node in nodes:
        if not getattr(node, "scrollable", False):
            continue
        x1, y1, x2, y2 = node.bounds
        width = x2 - x1
        height = y2 - y1
        if width <= 0 or height <= 0 or width <= height * 1.5:
            continue
        container_area = width * height
        if any(
            other.clickable
            and other is not node
            and _intersection_area(other.bounds, node.bounds)
            > container_area * 0.01
            for other in nodes
        ):
            continue
        contains_vital = any(
            other is not node
            and _point_in_bounds(other.center, node.bounds)
            and any(is_vital_label(label) for label in other.labels())
            for other in nodes
        )
        if contains_vital:
            candidates.append(node)
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda node: (node.bounds[2] - node.bounds[0])
        * (node.bounds[3] - node.bounds[1]),
    )


def vitals_strip_signature(
    nodes: Sequence[Node], bounds: tuple[int, int, int, int]
) -> tuple[tuple[str, tuple[int, int, int, int]], ...]:
    """Return a stable ordered content signature for nodes inside one strip."""
    entries: list[tuple[str, tuple[int, int, int, int]]] = []
    for node in nodes:
        if not _point_in_bounds(node.center, bounds):
            continue
        for label in node.labels():
            stripped = label.strip()
            if stripped:
                entries.append((stripped, node.bounds))
    entries.sort(key=lambda item: (item[1][1], item[1][0], item[0], item[1]))
    return tuple(entries)


def _is_structural_label(label: str) -> bool:
    return bool(
        COMBINED_PROMPT_PATTERN.match(label)
        or PROMPT_PATTERN.match(label)
        or ANSWER_PATTERN.match(label)
        or OPTION_PATTERN.match(label)
        or PHOTO_PROMPT_PATTERN.match(label)
        or VIDEO_PROMPT_PATTERN.match(label)
        or PHOTO_CARD_PATTERN.match(label)
        or VIDEO_CARD_PATTERN.match(label)
        or _vital_display(label) is not None
        or is_volatile_label(label)
    )


def _extract_vitals_from_nodes(
    nodes: Sequence[Node], *, name: str = ""
) -> list[Vital]:
    """Extract structured vitals spatially, handling multi-column rows.

    Real Hinge dumps place vitals as a grid: labels can share one row while
    their value nodes sort at a slightly different vertical bound, or values
    can sit above their labels. Pair each label with the nearest eligible value
    to its right/same column instead of relying on global label order.
    """
    tokens = ordered_tokens(nodes)
    normalized_name = " ".join(name.casefold().split())
    vitals: list[Vital] = []
    used: set[int] = set()
    for index, token in enumerate(tokens):
        if token.kind != TOKEN_CONTENT or index in used:
            continue
        combined = VITAL_COMBINED_PATTERN.match(token.label)
        if combined:
            display = _vital_display(combined.group("label"))
            if display is not None:
                value = combined.group("value").strip()
                if value:
                    vitals.append(Vital(label=display, value=value))
                    used.add(index)
                continue
        display = _vital_display(token.label)
        if display is None:
            continue
        used.add(index)
        candidates: list[tuple[float, int, Token]] = []
        for candidate_index, candidate in enumerate(tokens):
            if (
                candidate_index == index
                or candidate_index in used
                or candidate.kind != TOKEN_CONTENT
                or _is_structural_label(candidate.label)
            ):
                continue
            if (
                normalized_name
                and " ".join(candidate.label.casefold().split()) == normalized_name
            ):
                continue
            dx = candidate.x - token.x
            dy = candidate.y - token.y
            cost: float | None = None
            if 0 < dx <= 950 and abs(dy) <= 60:
                cost = float(dx) + abs(dy) * 2
            elif abs(dx) <= 40 and 0 < abs(dy) <= 170:
                cost = abs(dy) * 2 + abs(dx)
            if cost is not None:
                candidates.append((cost, candidate_index, candidate))
        if not candidates:
            continue
        _, value_index, value_token = min(
            candidates, key=lambda entry: (entry[0], entry[1])
        )
        used.add(value_index)
        vitals.append(Vital(label=display, value=value_token.label.strip()))
    return vitals


def _combine_vitals(groups: Sequence[Sequence[Vital]]) -> tuple[Vital, ...]:
    combined: list[Vital] = []
    seen: set[tuple[str, str]] = set()
    for group in groups:
        for vital in group:
            key = (
                " ".join(vital.label.casefold().split()),
                " ".join(vital.value.casefold().split()),
            )
            if key in seen:
                continue
            seen.add(key)
            combined.append(vital)
    return tuple(combined)


def _parse_prompt_tokens(
    tokens: Sequence[StitchedToken],
    *,
    name: str,
    vitals_override: Sequence[Vital] | None = None,
) -> tuple[tuple[Prompt, ...], tuple[Vital, ...], int, int]:
    prompts: list[Prompt] = []
    vitals: list[Vital] = list(vitals_override) if vitals_override is not None else []
    current: _PromptBuilder | None = None
    in_video = False
    pending_photo_card: int | None = None
    photo_card_count = 0
    video_cards_excluded = 0

    def close_current() -> None:
        nonlocal current
        if current is not None:
            prompts.append(current.build())
            current = None

    def start_builder(kind: str, topic: str, anchor: str) -> _PromptBuilder:
        options: list[str] | None = [] if kind == "option" else None
        return _PromptBuilder(
            kind=kind, topic=topic, anchor=anchor, options=options
        )

    index = 0
    while index < len(tokens):
        token = tokens[index]
        label = token.label
        kind = token.kind
        index += 1

        if kind == TOKEN_CHROME or kind == TOKEN_VOLATILE:
            continue

        if kind == TOKEN_PHOTO_CARD:
            card_index = photo_card_count
            photo_card_count += 1
            if (
                current is not None
                and current.kind == "photo"
                and current.photo_index is None
            ):
                current.photo_index = card_index
                close_current()
            else:
                pending_photo_card = card_index
            in_video = False
            continue

        if kind == TOKEN_VIDEO:
            if VIDEO_PROMPT_PATTERN.match(label):
                close_current()
                video_cards_excluded += 1
            elif VIDEO_CARD_PATTERN.match(label):
                close_current()
                if video_cards_excluded == 0:
                    video_cards_excluded += 1
            in_video = True
            continue

        combined = COMBINED_PROMPT_PATTERN.match(label)
        if combined:
            close_current()
            topic = combined.group("topic").strip()
            answer = combined.group("answer").strip()
            prompts.append(
                Prompt(
                    kind="text",
                    topic=topic,
                    answer=answer,
                    anchor=label,
                )
            )
            in_video = False
            pending_photo_card = None
            continue

        photo_prompt = PHOTO_PROMPT_PATTERN.match(label)
        if photo_prompt:
            close_current()
            topic = photo_prompt.group("topic").strip()
            current = _PromptBuilder(
                kind="photo",
                topic=topic,
                anchor=label,
                photo_index=pending_photo_card,
            )
            pending_photo_card = None
            in_video = False
            continue

        video_prompt = VIDEO_PROMPT_PATTERN.match(label)
        if video_prompt:
            close_current()
            video_cards_excluded += 1
            in_video = True
            continue

        prompt = PROMPT_PATTERN.match(label)
        if prompt:
            close_current()
            topic = prompt.group("topic").strip()
            current = start_builder("text", topic, label)
            pending_photo_card = None
            in_video = False
            continue

        answer_match = ANSWER_PATTERN.match(label)
        if answer_match:
            if in_video or current is None or current.kind == "photo":
                continue
            answer = answer_match.group("answer").strip()
            if answer:
                if current.answer:
                    current.answer = f"{current.answer} {answer}".strip()
                else:
                    current.answer = answer
            continue

        option_match = OPTION_PATTERN.match(label)
        if option_match:
            if in_video or current is None or current.kind == "photo":
                continue
            option = option_match.group("option").strip()
            if current.options is None:
                current.options = []
            if option:
                current.options.append(option)
            if current.options and current.answer == "":
                current.kind = "option"
            continue

        if in_video:
            continue

        combined_vital = VITAL_COMBINED_PATTERN.match(label)
        if combined_vital:
            display = _vital_display(combined_vital.group("label"))
            if display is not None:
                close_current()
                if vitals_override is None:
                    vitals.append(
                        Vital(
                            label=display,
                            value=combined_vital.group("value").strip(),
                        )
                    )
                continue

        display = _vital_display(label)
        if display is not None:
            close_current()
            if vitals_override is None and index < len(tokens):
                next_token = tokens[index]
                if (
                    next_token.kind == TOKEN_CONTENT
                    and not _is_structural_label(next_token.label)
                ):
                    vitals.append(Vital(label=display, value=next_token.label.strip()))
                    index += 1
            continue

        # Plain content continuation for a text prompt without an Answer: marker.
        if (
            current is not None
            and current.kind == "text"
            and not current.answer
            and not _is_structural_label(label)
        ):
            current.answer = label
            continue

    close_current()
    return (
        tuple(prompts),
        tuple(vitals),
        photo_card_count,
        video_cards_excluded,
    )


def _build_profile(
    stitched: Sequence[StitchedToken],
    *,
    name: str,
    incomplete: bool = False,
    vitals_override: Sequence[Vital] | None = None,
) -> Profile:
    prompts, vitals, photo_card_count, video_cards_excluded = (
        _parse_prompt_tokens(
            stitched, name=name, vitals_override=vitals_override
        )
    )
    parts: list[str] = []
    if name:
        parts.append(name)
    for prompt in prompts:
        if prompt.topic:
            parts.append(prompt.topic)
        if prompt.answer:
            parts.append(prompt.answer)
        parts.extend(option for option in prompt.options if option)
    for vital in vitals:
        if vital.label:
            parts.append(vital.label)
        if vital.value:
            parts.append(vital.value)
    visible_text = "\n".join(parts)
    first = prompts[0] if prompts else None
    return Profile(
        name=name,
        topic=first.topic if first else "",
        detail=first.detail() if first else "",
        visible_text=visible_text,
        prompts=prompts,
        vitals=vitals,
        photo_card_count=photo_card_count,
        incomplete=incomplete,
        video_cards_excluded=video_cards_excluded,
    )


def extract_profile_from_snapshots(
    snapshots: Sequence[Sequence[Node]],
    *,
    incomplete: bool = False,
    vitals_snapshots: Sequence[Sequence[Node]] = (),
    name_hint: str = "",
) -> Profile:
    """Extract a stitched profile from one or more ordered node snapshots.

    ``vitals_snapshots`` supplies extra dumps (for example horizontally
    scrolled vitals-strip pages) that contribute only to vital extraction and
    do not participate in vertical prompt stitching.
    """
    ordered = [ordered_tokens(snapshot) for snapshot in snapshots]
    name = ""
    for tokens in ordered:
        name = name or _extract_name(tokens)
    if not name:
        name = name_hint.strip()
    if not name and ordered:
        name = _fallback_header_name(ordered[0])
    vitals = _combine_vitals(
        [
            _extract_vitals_from_nodes(snapshot, name=name)
            for snapshot in (*snapshots, *vitals_snapshots)
        ]
    )
    stitched = stitch_snapshots(ordered)
    return _build_profile(
        stitched, name=name, incomplete=incomplete, vitals_override=vitals
    )


def extract_profile(nodes: Sequence[Node]) -> Profile:
    """Extract profile text and fields from one snapshot, excluding chrome."""
    return extract_profile_from_snapshots([nodes])


def profile_from_tokens(
    tokens: Sequence[Token], *, name: str = "", incomplete: bool = False
) -> Profile:
    """Build a profile directly from tokens (single or pre-ordered)."""
    stitched = stitch_snapshots([tokens])
    return _build_profile(stitched, name=name, incomplete=incomplete)


def attach_photo_screenshots(
    profile: Profile, screenshots: Mapping[str, str]
) -> Profile:
    """Return a profile with screenshot paths attached to matching photo prompts."""
    if not screenshots:
        return profile
    normalized = {
        " ".join(key.casefold().split()): value
        for key, value in screenshots.items()
    }
    prompts = []
    for prompt in profile.prompts:
        if prompt.kind == "photo" and not prompt.screenshot_path:
            key = " ".join(prompt.topic.casefold().split())
            path = normalized.get(key)
            if path:
                prompt = replace(prompt, screenshot_path=path)
        prompts.append(prompt)
    return replace(profile, prompts=tuple(prompts))
