"""Shared helpers for synthetic accessibility node fixtures.

Tests never touch a real phone: every node list is built from these helpers
with deterministic text, content-desc and bounds centres.
"""

from __future__ import annotations

import copy
import struct
import zlib
from pathlib import Path
from typing import Iterable

from hinge_auto import compatibility as compatibility_mod
from hinge_auto import location, openers, ranker as ranker_mod
from hinge_auto.ui import Node


def sample_screenshot_png(
    width: int = 16,
    height: int = 16,
    *,
    color: tuple[int, int, int, int] = (180, 120, 90, 255),
) -> bytes:
    """Build a small valid RGBA PNG screenshot for thumbnail tests."""
    row = bytes(color) * width
    raw = b"".join(b"\x00" + row for _ in range(height))

    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + chunk_type
            + data
            + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def sender_persona_payload(**overrides) -> dict:
    """Build a valid sender persona config object for tests."""
    data = {
        "gender": "male",
        "age": 33,
        "city_or_neighbourhood": "Quartieri spagnoli",
        "languages": ["Italiano", "English"],
        "job_or_study": "Software engineer",
        "looking_for": "conoscere nuove persone",
        "interests": ["Cooking", "Linux"],
        "bio": "Curious and direct.",
        "hooks": [
            "Ho quasi perso la coincidenza tra due voli per il poco tempo tra l'arrivo e la partenza.",
            "Ho il mio servizio di streaming tipo Netflix che gira a casa.",
        ],
        "tone": ["Casual", "Dry humor"],
        "emoji": "never",
        "use_my_details": (
            "Only when genuinely connected to the selected prompt; "
            "usually none or at most one detail."
        ),
        "never_mention": ["politics"],
    }
    data.update(overrides)
    return data


def sender_persona(**overrides) -> openers.SenderPersona:
    return openers.parse_sender_persona(sender_persona_payload(**overrides))


def opener_examples_payload() -> list[dict]:
    """Build valid structured opener examples for tests."""
    return [
        {
            "kind": "text",
            "prompt": "Il mio posto preferito",
            "answer": "Napoli",
            "opener": "Ma sei mio padre",
        },
        {"kind": "photo", "opener": "Bel maglione bro"},
    ]


def opener_examples() -> tuple[openers.OpenerExample, ...]:
    return openers.parse_opener_examples(opener_examples_payload())


def opener_example(
    opener: str, *, kind: str = "text", prompt: str = "Prompt", answer: str = ""
) -> openers.OpenerExample:
    if kind == "photo":
        return openers.OpenerExample(kind="photo", opener=opener)
    return openers.OpenerExample(
        kind="text", opener=opener, prompt=prompt, answer=answer
    )


def node(text: str = "", desc: str = "", center: tuple[int, int] = (540, 1200)) -> Node:
    """Build one synthetic accessibility node."""
    return Node(text=text, desc=desc, center=center)


def pos_node(
    text: str = "", desc: str = "", *, y: int, x: int = 540, height: int = 40
) -> Node:
    """Build a synthetic node with explicit vertical bounds for scrolling."""
    top = y - height // 2
    bottom = y + height // 2
    return Node(
        text=text,
        desc=desc,
        center=(x, y),
        bounds=(x - 100, top, x + 100, bottom),
    )


def scroll_snapshot(
    content: Iterable[Node] = (),
    *,
    name: str = "Sofia",
    like_labels: Iterable[str | tuple[str, int]] = ("Like prompt",),
    include_skip: bool = True,
    include_save: bool = True,
    include_chrome: bool = True,
    include_name: bool = True,
    like_y: int = 2100,
    skip_y: int = 2050,
    save_y: int = 1900,
) -> list[Node]:
    """Build one scroll viewport with positioned profile content and chrome."""
    nodes: list[Node] = []
    if include_chrome:
        nodes.extend(
            [
                pos_node(desc="Dating Preferences", y=120, x=100),
                pos_node(desc="Signals filter, Off", y=170, x=280),
                pos_node(desc="Gender filter options", y=170, x=560),
                pos_node(desc="Discover", y=2200, x=100),
                pos_node(desc="Standouts", y=2200, x=320),
                pos_node(desc="Likes You", y=2200, x=540),
                pos_node(desc="Matches", y=2200, x=760),
                pos_node(desc="Profile Hub", y=2200, x=980),
                pos_node(desc="More", y=130, x=990),
                pos_node(desc="Undo last skip", y=130, x=850),
            ]
        )
    if include_name:
        nodes.append(pos_node(text=name, y=450))
    if include_save:
        nodes.append(
            pos_node(desc=f"Save {name}'s profile for later", y=save_y, x=130)
        )
    if include_skip:
        nodes.append(pos_node(desc=f"Skip {name}", y=skip_y))
    for entry in like_labels:
        if isinstance(entry, tuple):
            label, y = entry
        else:
            label, y = entry, like_y
        nodes.append(pos_node(desc=label, y=y, x=900))
    nodes.extend(content)
    return nodes


def text_prompt_nodes(
    topic: str,
    answer: str,
    *,
    y: int = 800,
    combined: bool = False,
) -> list[Node]:
    """Build a text prompt card, either combined or split across nodes."""
    if combined:
        return [pos_node(desc=f"Prompt: {topic} Answer: {answer}", y=y)]
    return [
        pos_node(desc=f"Prompt: {topic}", y=y),
        pos_node(desc=f"Answer: {answer}", y=y + 60),
    ]


def option_prompt_nodes(
    topic: str,
    options: Iterable[str],
    *,
    y: int = 800,
) -> list[Node]:
    """Build an option prompt card with ordered Option lines."""
    nodes = [pos_node(desc=f"Prompt: {topic}", y=y)]
    for offset, option in enumerate(options, start=1):
        nodes.append(pos_node(desc=f"Option: {option}", y=y + offset * 60))
    return nodes


def photo_prompt_nodes(
    title: str,
    *,
    name: str = "Sofia",
    y: int = 800,
    include_photo: bool = True,
) -> list[Node]:
    """Build a photo prompt heading and its attached photo card marker."""
    nodes = [pos_node(desc=f"Photo prompt: {title}", y=y)]
    if include_photo:
        nodes.append(pos_node(desc=f"{name}'s photo", y=y + 80))
    return nodes


def vitals_nodes(
    pairs: Iterable[tuple[str, str]],
    *,
    y: int = 800,
    combined: bool = True,
) -> list[Node]:
    """Build vital fields either as `Label: Value` or separate label/value."""
    nodes: list[Node] = []
    current_y = y
    for label, value in pairs:
        if combined:
            nodes.append(pos_node(desc=f"{label}: {value}", y=current_y))
            current_y += 50
        else:
            nodes.append(pos_node(desc=label, y=current_y))
            nodes.append(pos_node(text=value, y=current_y + 25))
            current_y += 70
    return nodes


def video_card_nodes(
    title: str,
    *,
    name: str = "Sofia",
    y: int = 800,
    elapsed: str = "2 seconds",
    include_prompt: bool = True,
    include_controls: bool = True,
) -> list[Node]:
    """Build an excluded video card with volatile playback labels."""
    nodes: list[Node] = []
    if include_prompt:
        nodes.append(pos_node(desc=f"Video prompt: {title}", y=y))
    nodes.append(pos_node(desc=f"{name}'s video", y=y + 80))
    if include_controls:
        nodes.append(pos_node(desc=f"Elapsed time: {elapsed}", y=y + 120))
        nodes.append(pos_node(desc="Unmute video", y=y + 150))
    return nodes


def trailing_video_snapshots(
    *,
    name: str = "Sofia",
    elapsed_values: Iterable[str] = ("1 second", "2 seconds", "3 seconds"),
    base_content: Iterable[Node] = (),
) -> list[list[Node]]:
    """Snapshots of the same profile where only trailing video time changes."""
    base = list(base_content)
    snapshots: list[list[Node]] = []
    for elapsed in elapsed_values:
        content = base + video_card_nodes(
            "Watch this", name=name, y=1200, elapsed=elapsed
        )
        snapshots.append(scroll_snapshot(content, name=name))
    return snapshots


def nodes_from(entries: Iterable[tuple[str, str]]) -> list[Node]:
    """Build nodes from (text, desc) pairs with incrementing centres."""
    result = []
    for index, (text, desc) in enumerate(entries):
        result.append(Node(text=text, desc=desc, center=(100, 100 + index * 50)))
    return result


def discover_nodes(
    name: str = "Sofia",
    topic: str = "Il mio posto preferito",
    answer: str = "Sono una persona curiosa e amo cucinare la domenica sera.",
    *,
    like_label: str = "Like prompt",
    combined_prompt: bool = False,
    extra: Iterable[Node] = (),
) -> list[Node]:
    """Build a synthetic Discover profile node list shaped like real dumps."""
    nodes = [
        Node(text="Discover", center=(100, 2200)),
        Node(text="Standouts", center=(200, 2200)),
        Node(text="Likes", center=(300, 2200)),
        Node(text="Matches", center=(400, 2200)),
        Node(text=name, center=(540, 500)),
        Node(desc=f"Save {name}'s profile for later", center=(980, 180)),
        Node(desc="Undo last skip", center=(200, 1900)),
        Node(desc="More", center=(1000, 100)),
        Node(desc="Skip " + name, center=(540, 2100)),
        Node(desc=like_label, center=(800, 2100)),
    ]
    if combined_prompt:
        nodes.append(
            Node(text=f"Prompt: {topic} Answer: {answer}", center=(540, 800))
        )
    else:
        nodes.append(Node(text=f"Prompt: {topic}", center=(540, 800)))
        nodes.append(Node(text=f"Answer: {answer}", center=(540, 900)))
    nodes.extend(extra)
    return nodes


def composer_nodes(
    input_label: str = "Edit comment",
    send_label: str = "Send like",
    *,
    with_message: bool = False,
    extra: Iterable[Node] = (),
) -> list[Node]:
    """Sanitized fixture shaped like the captured like/comment composer."""
    if with_message and send_label == "Send like":
        send_label = "Send like with message"
    rose_label = "Send a Rose with message" if with_message else "Send a Rose"
    nodes = [
        Node(desc=input_label, center=(540, 1167)),
        Node(desc=rose_label, center=(258, 1366)),
        Node(desc=send_label, center=(708, 1366)),
    ]
    nodes.extend(extra)
    return nodes


def send_confirmation_nodes(
    *,
    include_confirm: bool = True,
    extra: Iterable[Node] = (),
) -> list[Node]:
    """Sanitized fixture shaped like the captured Rose upsell send sheet."""
    nodes = [
        Node(desc="Close sheet", center=(540, 592)),
        Node(text="Send a Rose instead?", center=(540, 1548)),
        Node(
            text=(
                "Upgrade your Like to a Rose to be seen first and increase "
                "your chance of a match."
            ),
            center=(540, 1753),
        ),
        Node(text="Send a Rose", center=(539, 2029)),
    ]
    if include_confirm:
        nodes.append(Node(text="Send Like anyway", center=(539, 2208)))
    nodes.extend(extra)
    return nodes


def rose_sent_confirmation_nodes(
    *,
    extra: Iterable[Node] = (),
) -> list[Node]:
    """Fixture for Hinge's post-rose-send confirmation modal."""
    nodes = [
        Node(
            text=(
                "Sent! Your next free rose arrives Sunday or you can buy "
                "more at any time."
            ),
            center=(540, 1240),
            bounds=(108, 980, 972, 1400),
        ),
        Node(
            text="Buy more roses",
            center=(540, 1580),
            bounds=(320, 1520, 760, 1640),
            clickable=True,
        ),
        Node(
            text="Not now",
            center=(540, 1730),
            bounds=(400, 1690, 680, 1770),
            clickable=True,
        ),
    ]
    nodes.extend(extra)
    return nodes


def limit_nodes(
    message: str = "You're out of likes for today",
    extra: Iterable[Node] = (),
) -> list[Node]:
    """Fixture for the out-of-likes / subscription prompt."""
    nodes = [
        Node(text=message, center=(540, 1000)),
        Node(text="Get Hinge+", center=(540, 1500)),
        Node(text="Upgrade", center=(540, 1600)),
    ]
    nodes.extend(extra)
    return nodes


def unknown_nodes(label: str = "Unexpected dialog") -> list[Node]:
    return [Node(text=label, center=(540, 1200)), Node(text="OK", center=(540, 1500))]


class FakeRanker:
    """In-memory ranker returning a deterministic candidate order."""

    def __init__(
        self,
        selected_id: str | None = None,
        *,
        error: Exception | None = None,
        photo_description: str = "",
        opener: str | None = None,
        opener_error: Exception | None = None,
    ) -> None:
        self.selected_id = selected_id
        self.error = error
        self.photo_description = photo_description
        self.opener = opener
        self.opener_error = opener_error
        self.calls: list[dict] = []
        self.opener_calls: list[dict] = []

    def rank(self, profile, *, screenshots=None):
        self.calls.append(
            {"profile": profile, "screenshots": dict(screenshots or {})}
        )
        if self.error is not None:
            raise self.error
        candidates = ranker_mod.build_candidates(profile, screenshots)
        if not candidates:
            raise ranker_mod.InvalidRankingResult("no candidates")
        ids = [candidate.id for candidate in candidates]
        selected = self.selected_id or ids[0]
        if selected not in ids:
            raise ranker_mod.InvalidRankingResult(
                f"test ranker selected unknown id {selected}"
            )
        order = [selected] + [candidate_id for candidate_id in ids if candidate_id != selected]
        description = self.photo_description
        if not description and selected:
            chosen = next(c for c in candidates if c.id == selected)
            if chosen.kind == "photo":
                description = "Una foto bellissima"
        return ranker_mod.RankingResult(
            selected_id=selected,
            order=tuple(order),
            reason="Test ranker selection.",
            photo_description=description,
        )

    def write_opener(
        self,
        profile,
        prompt=None,
        photo_description: str = "",
        inspiration=(),
        *,
        sender=None,
        ranking_reason: str = "",
        photo_path: str = "",
    ) -> str:
        selected_prompt = prompt if prompt is not None else profile.selected_prompt
        self.opener_calls.append(
            {
                "profile": profile,
                "prompt": selected_prompt,
                "photo_description": photo_description,
                "inspiration": list(inspiration),
                "sender": sender,
                "ranking_reason": ranking_reason,
                "photo_path": photo_path,
                "photo_exists": bool(photo_path) and Path(photo_path).exists(),
            }
        )
        if self.opener_error is not None:
            raise self.opener_error
        if self.opener is not None:
            return self.opener
        topic = selected_prompt.topic if selected_prompt is not None else profile.topic
        return f"Opener generato per {profile.name}: {topic}"


class FakeAuditWriter:
    """In-memory audit writer implementing the live-run writer interface."""

    def __init__(
        self,
        run_id: str = "run-fake",
        database_path: str = "artifacts/hinge.db",
    ) -> None:
        self._run_id = run_id
        self._database_path = database_path
        self.records: list[dict] = []
        self.write_calls = 0
        self.closed = False

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def database_path(self) -> str:
        return self._database_path

    @property
    def written(self) -> bool:
        return bool(self.records)

    def write(self, record) -> bool:
        self.write_calls += 1
        self.records.append(copy.deepcopy(dict(record)))
        return True

    def close(self) -> None:
        self.closed = True


class FakeQualifier:
    """In-memory qualifier returning a fixed location verdict unless overridden."""

    def __init__(
        self,
        result: location.QualificationResult | None = None,
        *,
        qualified: bool = True,
        error: Exception | None = None,
        results: Iterable[location.QualificationResult] = (),
    ) -> None:
        self.result = result
        self.qualified = qualified
        self.error = error
        self.results = list(results)
        self.calls: list = []

    def qualify(self, profile):
        self.calls.append(profile)
        if self.error is not None:
            raise self.error
        if self.results:
            return self.results.pop(0)
        if self.result is not None:
            return self.result
        if self.qualified:
            return location.QualificationResult(
                qualified=True,
                source="deterministic",
                verdict="in_campania",
                cues=(
                    location.Cue(
                        "strong_positive",
                        "lives_in",
                        "Lives in: Napoli",
                    ),
                ),
                evidence=("Lives in: Napoli",),
                reason="Test qualifier confirmed Campania residence.",
            )
        return location.QualificationResult(
            qualified=False,
            source="deterministic",
            verdict="not_campania",
            evidence=(),
            reason="No Campania residence cues found.",
        )


class FakeCompatibilityEvaluator:
    """In-memory compatibility evaluator returning configurable verdicts."""

    def __init__(
        self,
        verdict: str = "compatible",
        *,
        source: str = "model",
        evidence: tuple[str, ...] = ("Test compatibility evidence",),
        reason: str = "Test compatibility reason.",
        error: Exception | None = None,
        results=(),
    ) -> None:
        self.verdict = verdict
        self.source = source
        self.evidence = evidence
        self.reason = reason
        self.error = error
        self.results = list(results)
        self.calls: list[dict] = []
        self.forget_calls: list[dict] = []

    def evaluate(self, profile, *, sender):
        self.calls.append({"profile": profile, "sender": sender})
        if self.error is not None:
            raise self.error
        if self.results:
            return self.results.pop(0)
        return compatibility_mod.CompatibilityResult(
            source=self.source,
            verdict=self.verdict,
            evidence=tuple(self.evidence),
            reason=self.reason,
        )

    def forget(self, profile, *, sender):
        self.forget_calls.append({"profile": profile, "sender": sender})
        return True


class FakeQualificationClient:
    """Fake text-only qualification completion client."""

    def __init__(self, response=None, *, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict] = []

    def complete(
        self,
        prompt,
        *,
        images=(),
        model=location.DEFAULT_MODEL,
        timeout_sec=location.DEFAULT_TIMEOUT_SEC,
    ):
        self.calls.append(
            {
                "prompt": prompt,
                "images": list(images),
                "model": model,
                "timeout_sec": timeout_sec,
            }
        )
        if self.error is not None:
            raise self.error
        return self.response

    @staticmethod
    def verdict(
        verdict: str = "in_campania",
        *,
        evidence=("Naples cue",),
        reason: str = "Model reason.",
    ) -> str:
        import json

        return json.dumps(
            {
                "verdict": verdict,
                "evidence": list(evidence),
                "reason": reason,
            }
        )


class FakeDriver:
    """In-memory driver that records every side effect for offline tests."""

    def __init__(
        self,
        nodes: Iterable[Node] = (),
        *,
        foreground: str = "co.hinge.app",
        on_tap=None,
        on_swipe=None,
        zen_mode: int = 0,
        screen_size: tuple[int, int] = (1080, 2400),
    ) -> None:
        self.nodes = list(nodes)
        self.foreground = foreground
        self._screen_size = screen_size
        self.on_tap = on_tap
        self.on_swipe = on_swipe
        self.taps: list[Node] = []
        self.swipes: list[tuple[tuple[int, int], tuple[int, int], int]] = []
        self.typed: list[str] = []
        self.keys: list[str] = []
        self.ime_restored = 0
        self._ime_pending = False
        self.screenshots: list[str] = []
        self.dump_calls = 0
        self.zen_mode = zen_mode
        self.zen_mode_history: list[int] = [zen_mode]
        self.zen_mode_reads = 0
        self.fail_get_zen_mode: Exception | None = None
        self.fail_set_zen_mode: Exception | None = None

    def dump(self) -> list[Node]:
        self.dump_calls += 1
        return list(self.nodes)

    def foreground_package(self) -> str:
        return self.foreground

    def screen_size(self) -> tuple[int, int]:
        return self._screen_size

    def tap(self, node: Node) -> None:
        self.taps.append(node)
        if self.on_tap is not None:
            self.on_tap(self, node)

    def swipe(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        duration_ms: int = 300,
    ) -> None:
        self.swipes.append((tuple(start), tuple(end), duration_ms))
        if self.on_swipe is not None:
            self.on_swipe(self, start, end, duration_ms)

    def type_text(self, text: str) -> None:
        self.typed.append(text)
        self._ime_pending = True

    def keyevent(self, code: str | int) -> None:
        self.keys.append(str(code))

    def restore_ime(self) -> bool:
        if not self._ime_pending:
            return False
        self._ime_pending = False
        self.ime_restored += 1
        return True

    def screenshot(self, path) -> str:
        self.screenshots.append(str(path))
        return str(path)

    def get_zen_mode(self) -> int:
        self.zen_mode_reads += 1
        if self.fail_get_zen_mode is not None:
            raise self.fail_get_zen_mode
        return self.zen_mode

    def set_zen_mode(self, mode: int) -> None:
        if self.fail_set_zen_mode is not None:
            raise self.fail_set_zen_mode
        self.zen_mode = mode
        self.zen_mode_history.append(mode)

    @property
    def input_calls(self) -> int:
        """Action inputs (taps, typed text, key events); excludes scrolls."""
        return len(self.taps) + len(self.typed) + len(self.keys)

    @property
    def scroll_calls(self) -> int:
        return len(self.swipes)


def vitals_strip_page(
    pairs: Iterable[tuple[str, str]],
    *,
    y: int = 1578,
    scrollable: bool = True,
) -> list[Node]:
    """Build one synthetic page of the horizontally scrollable vitals strip."""
    nodes: list[Node] = []
    if scrollable:
        nodes.append(
            Node(
                center=(540, y),
                bounds=(60, y - 114, 1020, y + 114),
                scrollable=True,
            )
        )
    x = 110
    for label, value in pairs:
        nodes.append(
            Node(
                desc=label,
                center=(x, y),
                bounds=(x - 36, y - 36, x + 36, y + 36),
            )
        )
        value_x = x + 100
        nodes.append(
            Node(
                text=value,
                center=(value_x, y),
                bounds=(value_x - 70, y - 30, value_x + 70, y + 30),
            )
        )
        x += 340
    return nodes


def _standout_bottom_nav():
    return [
        Node(desc="Discover", center=(54, 1160), bounds=(0, 1121, 108, 1200)),
        Node(desc="Standouts", center=(162, 1160), bounds=(108, 1121, 216, 1200)),
        Node(desc="Likes You", center=(270, 1160), bounds=(216, 1121, 324, 1200)),
        Node(desc="Matches", center=(378, 1160), bounds=(324, 1121, 432, 1200)),
        Node(desc="Profile Hub", center=(486, 1160), bounds=(432, 1121, 540, 1200)),
    ]


def _standout_header(roses: int = 1):
    count = f"{roses} rose{'s' if roses != 1 else ''} remaining"
    return [
        Node(text="Standouts", center=(102, 181), bounds=(26, 159, 179, 204)),
        Node(desc="Learn more", center=(210, 181), bounds=(179, 150, 242, 213), clickable=True),
        Node(desc="Send a Rose", center=(437, 181), bounds=(360, 154, 514, 209)),
        Node(desc=count, center=(453, 181), bounds=(418, 170, 488, 193)),
    ]


def standouts_carousel_nodes(
    cards,
    index: int = 0,
    *,
    roses: int = 1,
) -> list[Node]:
    """Build the synthetic Standouts carousel showing cards[index] fully."""
    nodes = [
        Node(
            center=(270, 673),
            bounds=(0, 225, 540, 1121),
            scrollable=True,
        )
    ]
    card = cards[index]
    name = card["name"]
    nodes.extend(
        [
            Node(text=name, center=(104, 324), bounds=(74, 302, 135, 347)),
            Node(desc=card["topic"], center=(253, 831), bounds=(106, 818, 400, 844)),
            Node(desc=card["answer"], center=(270, 918), bounds=(106, 860, 434, 976)),
            Node(
                desc="Like",
                center=(421, 1023),
                bounds=(390, 992, 453, 1055),
                clickable=True,
            ),
        ]
    )
    if index + 1 < len(cards):
        next_name = cards[index + 1]["name"]
        nodes.append(
            Node(text=next_name, center=(537, 324), bounds=(534, 302, 540, 347))
        )
    nodes.extend(_standout_header(roses))
    nodes.extend(_standout_bottom_nav())
    return nodes


def standouts_end_nodes(*, roses: int = 1) -> list[Node]:
    """Build the Standouts end screen with the Back to start control."""
    nodes = [
        Node(
            center=(270, 673),
            bounds=(0, 225, 540, 1121),
            scrollable=True,
        ),
        Node(text="Next refresh in", center=(234, 731), bounds=(173, 720, 295, 743)),
        Node(text="15 hours", center=(334, 731), bounds=(300, 720, 368, 743)),
        Node(
            text="You've seen today's Standouts",
            center=(270, 832),
            bounds=(79, 793, 461, 872),
        ),
        Node(
            text="Check back later for a new set of profiles.",
            center=(270, 923),
            bounds=(79, 893, 461, 953),
        ),
        Node(
            text="Back to start",
            center=(270, 1021),
            bounds=(208, 1008, 332, 1034),
        ),
    ]
    nodes.extend(_standout_header(roses))
    nodes.extend(_standout_bottom_nav())
    return nodes


def standout_profile_nodes(
    name: str = "Ros",
    topic: str = "Do you agree or disagree that",
    answer: str = "il signore degli anelli è la migliore trilogia",
    *,
    extra: Iterable[Node] = (),
) -> list[Node]:
    """Build one opened Standouts full profile view."""
    nodes = [
        Node(desc="Back", center=(35, 157), bounds=(4, 126, 67, 189), clickable=True),
        Node(desc="Selfie Verified", center=(293, 157), bounds=(283, 147, 304, 168), clickable=True),
        Node(desc="More", center=(500, 157), bounds=(469, 126, 532, 189), clickable=True),
        Node(desc="Skip", center=(66, 1054), bounds=(26, 1014, 107, 1095), clickable=True),
        Node(text=name, center=(53, 210), bounds=(26, 188, 80, 233)),
        Node(desc=f"{name}'s photo", center=(270, 430), bounds=(26, 280, 514, 580)),
        Node(
            desc=f"Prompt: {topic} Answer: {answer}",
            center=(270, 760),
            bounds=(26, 650, 514, 870),
        ),
        Node(desc="Like prompt", center=(469, 900), bounds=(438, 869, 501, 932), clickable=True),
        Node(desc="Lives in: Napoli", center=(270, 980), bounds=(200, 960, 340, 1000)),
    ]
    nodes.extend(extra)
    nodes.extend(_standout_bottom_nav())
    return nodes


def standout_composer_nodes(
    name: str = "Ros",
    topic: str = "Do you agree or disagree that",
    answer: str = "il signore degli anelli è la migliore trilogia",
    *,
    with_message: bool = False,
    include_send: bool = True,
    extra: Iterable[Node] = (),
) -> list[Node]:
    """Build the clipped or scrolled Standouts rose composer."""
    if include_send:
        input_node = Node(
            desc="Edit comment",
            center=(270, 698),
            bounds=(47, 653, 493, 743),
        )
        send_label = "Send a Rose with message" if with_message else "Send a Rose"
        send_node = Node(
            desc=send_label,
            center=(270, 786),
            bounds=(47, 759, 493, 814),
            clickable=True,
        )
    else:
        input_node = Node(
            desc="Edit comment",
            center=(270, 1065),
            bounds=(47, 1020, 493, 1110),
        )
        send_node = None
    nodes = [
        Node(desc="Back", center=(35, 157), bounds=(4, 126, 67, 189), clickable=True),
        Node(desc="Selfie Verified", center=(293, 157), bounds=(283, 147, 304, 168), clickable=True),
        Node(desc="More", center=(500, 157), bounds=(469, 126, 532, 189), clickable=True),
        Node(desc="Skip", center=(66, 1054), bounds=(26, 1014, 107, 1095), clickable=True),
        Node(
            desc=f"Prompt: {topic} Answer: {answer}",
            center=(270, 495),
            bounds=(47, 354, 493, 637),
        ),
        input_node,
    ]
    if send_node is not None:
        nodes.append(send_node)
    nodes.extend(extra)
    nodes.extend(_standout_bottom_nav())
    return nodes


class FakeStandoutSelector:
    """In-memory Standouts selector with configurable selected candidate."""

    def __init__(
        self,
        selected_id: str = "c1",
        *,
        error: Exception | None = None,
        evidence: tuple[str, ...] = ("Shared interests",),
        reason: str = "Most compatible standout.",
        order=None,
    ) -> None:
        self.selected_id = selected_id
        self.error = error
        self.evidence = evidence
        self.reason = reason
        self.order = order
        self.calls: list[dict] = []

    def select(self, profiles, *, sender):
        self.calls.append({"profiles": list(profiles), "sender": sender})
        if self.error is not None:
            raise self.error
        ids = [f"c{index}" for index in range(1, len(self.calls[-1]["profiles"]) + 1)]
        selected = self.selected_id
        if selected not in ids:
            raise compatibility_mod.InvalidCompatibilityResult(
                f"test selector selected unknown id {selected}"
            )
        if self.order is not None:
            order = list(self.order)
        else:
            order = [selected] + [item for item in ids if item != selected]
        return compatibility_mod.StandoutSelectionResult(
            selected_id=selected,
            order=tuple(order),
            evidence=tuple(self.evidence),
            reason=self.reason,
        )
