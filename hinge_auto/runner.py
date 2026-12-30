"""Run loop, configuration, stop conditions, dry run, and summary reporting."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from hinge_auto import (
    audit_log,
    compatibility as compatibility_mod,
    location as location_mod,
    openers as openers_mod,
    profile as profile_mod,
    profile_photo as profile_photo_mod,
    progress as progress_mod,
    ranker as ranker_mod,
    result_cache,
    states,
    ui,
)

HINGE_PACKAGE = "co.hinge.app"

# Scroll gesture in the central content-safe zone, away from Like/Save/Skip.
SCROLL_START = (540, 1700)
SCROLL_END = (540, 700)
SCROLL_DURATION_MS = 300
SCROLL_TOP_START = (540, 700)
SCROLL_TOP_END = (540, 1700)
# Fast fling-style top reset in the same central-safe zone; the short swipe
# duration gives each gesture more travel so fewer dump/classify cycles are
# needed to reach and confirm the top.
SCROLL_TOP_QUICK_START = SCROLL_TOP_START
SCROLL_TOP_QUICK_END = SCROLL_TOP_END
SCROLL_TOP_QUICK_DURATION_MS = 100
# Extraction may stop at its max_scrolls cap with the selected card's Like
# control still hidden behind the bottom navigation. Allow a few extra
# downward scrolls during Like-target lookup to bring that control into the
# tap-safe area.
LIKE_TARGET_EXTRA_SCROLLS = 2
HORIZONTAL_SCROLL_DURATION_MS = 300
DEFAULT_MAX_HORIZONTAL_SCROLLS = 16
DEFAULT_MAX_STANDOUTS = 30
DEFAULT_MAX_STANDOUT_PROFILES = 4
BASE_SCREEN_WIDTH = 1080
BASE_SCREEN_HEIGHT = 2400


def _screen_size(driver: Any) -> tuple[int, int]:
    getter = getattr(driver, "screen_size", None)
    if callable(getter):
        try:
            size = getter()
        except Exception:
            size = None
        if (
            isinstance(size, tuple)
            and len(size) == 2
            and all(isinstance(value, int) and value > 0 for value in size)
        ):
            return size
    return (BASE_SCREEN_WIDTH, BASE_SCREEN_HEIGHT)


def vertical_scroll_points(driver: Any) -> tuple[tuple[int, int], tuple[int, int]]:
    """Return a downward-content swipe scaled to the current display."""
    width, height = _screen_size(driver)
    x = max(1, width // 2)
    start_y = int(round(height * 1700 / BASE_SCREEN_HEIGHT))
    end_y = int(round(height * 700 / BASE_SCREEN_HEIGHT))
    return (x, start_y), (x, end_y)


def top_scroll_points(driver: Any) -> tuple[tuple[int, int], tuple[int, int]]:
    """Return an upward-content (scroll-to-top) swipe scaled to the display."""
    start, end = vertical_scroll_points(driver)
    return end, start


STOP_LIMIT_REACHED = "limit_reached"
STOP_MAX_LIKES_REACHED = "max_likes_reached"
STOP_UNKNOWN_SCREEN = "unknown_screen"
STOP_OPENER_GENERATION_FAILED = "opener_generation_failed"
STOP_PROFILE_TOP_FAILED = "profile_top_failed"
STOP_UNCONFIRMED_SEND = "unconfirmed_send"
STOP_SKIP_UNCONFIRMED = "skip_unconfirmed"
STOP_LIKE_FLOW_FAILED = "like_flow_failed"
STOP_RANKING_FAILED = "ranking_failed"
STOP_LIKE_TARGET_NOT_FOUND = "like_target_not_found"
STOP_QUALIFICATION_FAILED = "qualification_failed"
STOP_STANDOUT_TARGET_NOT_FOUND = "standout_target_not_found"

DEFAULT_RANKER_MODEL = "opencode-go/deepseek-v4.1-flash"
DEFAULT_RANKER_TIMEOUT_SEC = 60.0
DEFAULT_QUALIFIER_MODEL = location_mod.DEFAULT_MODEL
DEFAULT_QUALIFIER_TIMEOUT_SEC = location_mod.DEFAULT_TIMEOUT_SEC
DEFAULT_STANDOUT_TIMEOUT_SEC = 180.0

CLEAN_STOP_REASONS = frozenset({STOP_LIMIT_REACHED, STOP_MAX_LIKES_REACHED})


class ConfigError(ValueError):
    """The config file is missing or invalid."""


class PreflightError(RuntimeError):
    """The device/app is not in the expected state to start a run."""


@dataclass(frozen=True)
class QualificationConfig:
    model: str = DEFAULT_QUALIFIER_MODEL
    timeout_sec: float = DEFAULT_QUALIFIER_TIMEOUT_SEC
    extra_places: list[str] = field(default_factory=list)
    extra_institutions: list[str] = field(default_factory=list)
    extra_tie_only_cues: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Config:
    qualification: QualificationConfig
    openers: tuple[openers_mod.OpenerExample, ...]
    sender: openers_mod.SenderPersona
    compatibility: compatibility_mod.CompatibilityConfig = field(
        default_factory=compatibility_mod.CompatibilityConfig
    )
    max_likes: int | None = None
    settle_delay_sec: float = 0.5
    timeout_sec: float = 10.0
    poll_interval_sec: float = 0.5
    limit_markers: list[str] = field(default_factory=list)
    artifacts_dir: str = "artifacts"
    max_scrolls: int = 8
    max_horizontal_scrolls: int = DEFAULT_MAX_HORIZONTAL_SCROLLS
    max_standout_profiles: int = DEFAULT_MAX_STANDOUT_PROFILES
    ranker_model: str = DEFAULT_RANKER_MODEL
    ranker_timeout_sec: float = DEFAULT_RANKER_TIMEOUT_SEC
    standout_timeout_sec: float = DEFAULT_STANDOUT_TIMEOUT_SEC
    prioritize_standout_rose: bool = False
    enable_dnd: bool = True


def _require_positive_number(
    data: Mapping[str, Any], key: str, default: float
) -> float:
    value = _require_number(data, key, default)
    if value <= 0:
        raise ConfigError(f"config.{key} must be > 0")
    return value


def _require_number(data: Mapping[str, Any], key: str, default: float) -> float:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"config.{key} must be a number")
    if value < 0:
        raise ConfigError(f"config.{key} must be >= 0")
    return float(value)


def _require_string_list(
    data: Mapping[str, Any], key: str, prefix: str
) -> list[str]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ConfigError(f"{prefix}.{key} must be a list of non-empty strings")
    return list(value)


def _parse_qualification(data: Mapping[str, Any]) -> QualificationConfig:
    qualification = data.get("qualification")
    if not isinstance(qualification, dict):
        raise ConfigError("config.qualification must be an object")
    model = qualification.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(
            "config.qualification.model must be a non-empty string"
        )
    timeout = qualification.get("timeout_sec")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or timeout <= 0
    ):
        raise ConfigError(
            "config.qualification.timeout_sec must be a number > 0"
        )
    return QualificationConfig(
        model=model.strip(),
        timeout_sec=float(timeout),
        extra_places=_require_string_list(
            qualification, "extra_places", "config.qualification"
        ),
        extra_institutions=_require_string_list(
            qualification, "extra_institutions", "config.qualification"
        ),
        extra_tie_only_cues=_require_string_list(
            qualification, "extra_tie_only_cues", "config.qualification"
        ),
    )


def _parse_compatibility(
    data: Mapping[str, Any],
) -> compatibility_mod.CompatibilityConfig:
    compatibility = data.get("compatibility")
    if not isinstance(compatibility, dict):
        raise ConfigError("config.compatibility must be an object")
    allowed = {"model", "timeout_sec", "soft"}
    keys = set(compatibility)
    if keys != allowed:
        missing = sorted(allowed - keys)
        extra = sorted(keys - allowed)
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if extra:
            details.append("unknown " + ", ".join(extra))
        raise ConfigError(
            "config.compatibility must contain exactly model, timeout_sec, "
            "and soft (" + "; ".join(details) + ")"
        )
    model = compatibility.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(
            "config.compatibility.model must be a non-empty string"
        )
    timeout = compatibility.get("timeout_sec")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or timeout <= 0
    ):
        raise ConfigError(
            "config.compatibility.timeout_sec must be a number > 0"
        )
    soft = compatibility.get("soft")
    if not isinstance(soft, list) or not all(
        isinstance(item, str) and item.strip() for item in soft
    ):
        raise ConfigError(
            "config.compatibility.soft must be a list of non-empty strings"
        )
    return compatibility_mod.CompatibilityConfig(
        model=model.strip(),
        timeout_sec=float(timeout),
        soft=tuple(item.strip() for item in soft),
    )


def config_from_dict(data: Any) -> Config:
    if not isinstance(data, dict):
        raise ConfigError("config must be a JSON object")

    qualification = _parse_qualification(data)
    compatibility = _parse_compatibility(data)

    try:
        parsed_openers = openers_mod.parse_opener_examples(data.get("openers"))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    try:
        sender = openers_mod.parse_sender_persona(data.get("sender"))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc

    max_likes = data.get("max_likes")
    if max_likes is not None and (
        isinstance(max_likes, bool)
        or not isinstance(max_likes, int)
        or max_likes < 0
    ):
        raise ConfigError(
            "config.max_likes must be a non-negative integer or null"
        )

    limit_markers = data.get("limit_markers", [])
    if not isinstance(limit_markers, list) or not all(
        isinstance(value, str) for value in limit_markers
    ):
        raise ConfigError("config.limit_markers must be a list of strings")

    artifacts_dir = data.get("artifacts_dir", "artifacts")
    if not isinstance(artifacts_dir, str) or not artifacts_dir.strip():
        raise ConfigError("config.artifacts_dir must be a non-empty string")

    max_scrolls = data.get("max_scrolls", 8)
    if (
        isinstance(max_scrolls, bool)
        or not isinstance(max_scrolls, int)
        or max_scrolls < 0
    ):
        raise ConfigError("config.max_scrolls must be a non-negative integer")

    max_horizontal_scrolls = data.get(
        "max_horizontal_scrolls", DEFAULT_MAX_HORIZONTAL_SCROLLS
    )
    if (
        isinstance(max_horizontal_scrolls, bool)
        or not isinstance(max_horizontal_scrolls, int)
        or max_horizontal_scrolls < 0
    ):
        raise ConfigError(
            "config.max_horizontal_scrolls must be a non-negative integer"
        )

    max_standout_profiles = data.get(
        "max_standout_profiles", DEFAULT_MAX_STANDOUT_PROFILES
    )
    if (
        isinstance(max_standout_profiles, bool)
        or not isinstance(max_standout_profiles, int)
        or max_standout_profiles < 0
    ):
        raise ConfigError(
            "config.max_standout_profiles must be a non-negative integer"
        )

    ranker_model = data.get("ranker_model", DEFAULT_RANKER_MODEL)
    if not isinstance(ranker_model, str) or not ranker_model.strip():
        raise ConfigError("config.ranker_model must be a non-empty string")

    prioritize_standout_rose = data.get("prioritize_standout_rose", False)
    if not isinstance(prioritize_standout_rose, bool):
        raise ConfigError("config.prioritize_standout_rose must be a boolean")

    enable_dnd = data.get("enable_dnd", True)
    if not isinstance(enable_dnd, bool):
        raise ConfigError("config.enable_dnd must be a boolean")

    return Config(
        qualification=qualification,
        openers=parsed_openers,
        sender=sender,
        compatibility=compatibility,
        max_likes=max_likes,
        settle_delay_sec=_require_number(data, "settle_delay_sec", 0.5),
        timeout_sec=_require_number(data, "timeout_sec", 10.0),
        poll_interval_sec=_require_number(data, "poll_interval_sec", 0.5),
        limit_markers=list(limit_markers),
        artifacts_dir=artifacts_dir.strip(),
        max_scrolls=max_scrolls,
        max_horizontal_scrolls=max_horizontal_scrolls,
        max_standout_profiles=max_standout_profiles,
        ranker_model=ranker_model.strip(),
        ranker_timeout_sec=_require_positive_number(
            data, "ranker_timeout_sec", DEFAULT_RANKER_TIMEOUT_SEC
        ),
        standout_timeout_sec=_require_positive_number(
            data, "standout_timeout_sec", DEFAULT_STANDOUT_TIMEOUT_SEC
        ),
        prioritize_standout_rose=prioritize_standout_rose,
        enable_dnd=enable_dnd,
    )


def load_config(path: str | Path) -> Config:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read config {path}: {exc}") from exc
    return config_from_dict(data)


def preflight(driver: Any, config: Config) -> list[ui.Node]:
    """Verify Hinge is foreground and showing a Discover profile; no taps."""
    package = driver.foreground_package()
    if package != HINGE_PACKAGE:
        raise PreflightError(
            "Hinge is not in the foreground "
            f"(foreground package: {package or 'unknown'})"
        )
    nodes = driver.dump()
    state = states.classify_screen(nodes, config.limit_markers)
    if state != states.DISCOVER_PROFILE:
        raise PreflightError(
            "Hinge Discover controls are not visible "
            f"(screen classified as {state})"
        )
    return nodes


@dataclass
class ExtractionResult:
    """Result of the scroll-only full-profile extraction pass."""

    profile: profile_mod.Profile = field(default_factory=profile_mod.Profile)
    screen_state: str = states.UNKNOWN_SCREEN
    complete: bool = True
    scrolls: int = 0
    nodes: list[ui.Node] = field(default_factory=list)
    start_nodes: list[ui.Node] = field(default_factory=list)
    top_reached: bool = True
    capture_dir: str | None = None
    photo_screenshots: dict[str, str] = field(default_factory=dict)
    profile_photo_png: bytes | None = None


@dataclass
class ScrollTopResult:
    """Result of scrolling a Discover profile back to its top."""

    nodes: list[ui.Node]
    screen_state: str
    scrolls: int
    reached_top: bool


def _stable_signature(nodes: Sequence[ui.Node]) -> list[str]:
    return [token.label for token in profile_mod.extract_stable_tokens(nodes)]


def _top_signature(nodes: Sequence[ui.Node]) -> list[tuple[str, int]]:
    """Stable content labels plus their vertical positions.

    A partial swipe can keep the same visible labels while shifting them
    vertically; comparing only labels would falsely declare the profile top
    reached mid-scroll.
    """
    return [
        (token.label, token.y)
        for token in profile_mod.extract_stable_tokens(nodes)
    ]


def _quick_scroll_to_top_steps(
    driver: Any,
    config: Config,
    *,
    start_nodes: Sequence[ui.Node],
    max_attempts: int,
    sleep: Callable[[float], None],
) -> Iterator[tuple[list[ui.Node], str, bool]]:
    """Yield nodes, screen state, and top-stability after each quick swipe."""
    previous = _top_signature(start_nodes)
    top_start, top_end = top_scroll_points(driver)
    for _ in range(max_attempts):
        driver.swipe(
            top_start,
            top_end,
            SCROLL_TOP_QUICK_DURATION_MS,
        )
        if config.settle_delay_sec > 0:
            sleep(config.settle_delay_sec)
        next_nodes = list(driver.dump())
        next_state = states.classify_screen(next_nodes, config.limit_markers)
        if not states.is_profile_screen(next_state):
            yield next_nodes, next_state, False
            return
        next_signature = _top_signature(next_nodes)
        stable = next_signature == previous
        yield next_nodes, next_state, stable
        if stable:
            return
        previous = next_signature


def scroll_to_top(
    driver: Any,
    config: Config,
    *,
    nodes: Sequence[ui.Node] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ScrollTopResult:
    """Quick-swipe to the profile top until content stabilizes."""
    current = list(nodes) if nodes is not None else list(driver.dump())
    state = states.classify_screen(current, config.limit_markers)
    if not states.is_profile_screen(state):
        return ScrollTopResult(current, state, 0, False)

    max_attempts = max(config.max_scrolls, 12)
    scrolls = 0
    for next_nodes, next_state, stable in _quick_scroll_to_top_steps(
        driver,
        config,
        start_nodes=current,
        max_attempts=max_attempts,
        sleep=sleep,
    ):
        scrolls += 1
        if not states.is_profile_screen(next_state):
            return ScrollTopResult(next_nodes, next_state, scrolls, False)
        current = next_nodes
        if stable:
            return ScrollTopResult(next_nodes, next_state, scrolls, True)
    return ScrollTopResult(current, state, scrolls, False)


def cleanup_photo_captures(capture_dir: str | Path | None) -> None:
    """Remove temporary photo-prompt screenshots after ranking/inspection."""
    if capture_dir:
        shutil.rmtree(Path(capture_dir), ignore_errors=True)


def _snapshot_photo_titles(nodes: Sequence[ui.Node]) -> tuple[list[str], bool]:
    titles: list[str] = []
    has_photo_card = False
    for token in profile_mod.ordered_tokens(nodes):
        match = profile_mod.PHOTO_PROMPT_PATTERN.match(token.label)
        if match:
            title = match.group("topic").strip()
            if title and title not in titles:
                titles.append(title)
        elif token.kind == profile_mod.TOKEN_PHOTO_CARD:
            has_photo_card = True
    return titles, has_photo_card


@dataclass
class _HorizontalScan:
    """Result of exploring one horizontally scrollable vitals strip."""

    vitals_snapshots: list[list[ui.Node]] = field(default_factory=list)
    screen_state: str = states.DISCOVER_PROFILE
    swipes: int = 0
    complete: bool = True
    nodes: list[ui.Node] = field(default_factory=list)


def _strip_swipe_points(
    bounds: tuple[int, int, int, int], *, forward: bool
) -> tuple[tuple[int, int], tuple[int, int]] | None:
    x1, y1, x2, y2 = bounds
    width = x2 - x1
    height = y2 - y1
    if width <= 0 or height <= 0:
        return None
    margin = max(20, min(120, width // 8))
    left = x1 + margin
    right = x2 - margin
    if right <= left:
        return None
    y = (y1 + y2) // 2
    if forward:
        return (right, y), (left, y)
    return (left, y), (right, y)


def _scan_horizontal_vitals(
    driver: Any,
    config: Config,
    nodes: Sequence[ui.Node],
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> _HorizontalScan:
    """Explore a clear Age-row strip in both directions and end at its left edge."""
    current = list(nodes)
    initial_state = states.classify_screen(current, config.limit_markers)
    result = _HorizontalScan(nodes=current, screen_state=initial_state)
    container = profile_mod.find_horizontal_vitals_container(current)
    if container is None:
        return result
    bounds = container.bounds
    current_sig = profile_mod.vitals_strip_signature(current, bounds)
    budget = config.max_horizontal_scrolls

    def step(forward: bool) -> list[ui.Node] | None:
        nonlocal budget
        if budget <= 0:
            return None
        points = _strip_swipe_points(bounds, forward=forward)
        if points is None:
            return None
        budget -= 1
        result.swipes += 1
        driver.swipe(
            points[0], points[1], HORIZONTAL_SCROLL_DURATION_MS
        )
        if config.settle_delay_sec > 0:
            sleep(config.settle_delay_sec)
        next_nodes = list(driver.dump())
        state = states.classify_screen(next_nodes, config.limit_markers)
        if not states.is_profile_screen(state):
            result.screen_state = state
            result.complete = False
            result.nodes = next_nodes
            return None
        return next_nodes

    def fail_incomplete(fallback: list[ui.Node]) -> _HorizontalScan:
        result.complete = False
        if states.is_profile_screen(result.screen_state):
            result.nodes = fallback
        return result

    # Sweep right from wherever the strip starts, then all the way left. The
    # two passes cover every page even when the strip started mid-scroll and
    # leave it at its left edge so later vertical snapshots stay consistent.
    while True:
        next_nodes = step(forward=True)
        if next_nodes is None:
            return fail_incomplete(current)
        result.vitals_snapshots.append(next_nodes)
        next_sig = profile_mod.vitals_strip_signature(next_nodes, bounds)
        moved = next_sig != current_sig
        current = next_nodes
        current_sig = next_sig
        if not moved:
            break

    while True:
        next_nodes = step(forward=False)
        if next_nodes is None:
            return fail_incomplete(current)
        result.vitals_snapshots.append(next_nodes)
        next_sig = profile_mod.vitals_strip_signature(next_nodes, bounds)
        moved = next_sig != current_sig
        current = next_nodes
        current_sig = next_sig
        if not moved:
            break

    result.nodes = current
    return result


def extract_full_profile(
    driver: Any,
    config: Config,
    *,
    nodes: Sequence[ui.Node] | None = None,
    capture_photos: bool = False,
    capture_profile_photo: bool = False,
    ensure_top: bool = False,
    name_hint: str = "",
    sleep: Callable[[float], None] = time.sleep,
) -> ExtractionResult:
    """Scroll a profile view to the bottom using only safe swipe gestures."""
    current = list(nodes) if nodes is not None else list(driver.dump())
    state = states.classify_screen(current, config.limit_markers)
    top_scrolls = 0
    top_reached = True
    initial_state = state
    if ensure_top and states.is_profile_screen(state):
        top = scroll_to_top(driver, config, nodes=current, sleep=sleep)
        current = top.nodes
        state = top.screen_state
        top_scrolls = top.scrolls
        top_reached = top.reached_top
        if not top_reached and states.is_profile_screen(state):
            return ExtractionResult(
                profile=profile_mod.Profile(incomplete=True),
                screen_state=state,
                complete=False,
                scrolls=top_scrolls,
                nodes=current,
                start_nodes=current,
                top_reached=False,
            )
    if not states.is_profile_screen(state):
        return ExtractionResult(
            profile=profile_mod.Profile(incomplete=True),
            screen_state=state,
            complete=False,
            scrolls=top_scrolls,
            nodes=current,
            start_nodes=current,
            top_reached=top_reached,
        )
    start_nodes = list(current)

    snapshots: list[list[ui.Node]] = [current]
    captured: dict[str, str] = {}
    heading_only: dict[str, str] = {}
    capture_dir: Path | None = None
    capture_counter = 0
    profile_photo_png: bytes | None = None
    profile_photo_attempted = False

    def maybe_capture_profile_photo(snapshot: Sequence[ui.Node]) -> None:
        nonlocal profile_photo_png, profile_photo_attempted
        if not capture_profile_photo or profile_photo_attempted:
            return
        card = profile_photo_mod.find_top_photo_card(snapshot)
        if card is None:
            return
        profile_photo_attempted = True
        try:
            with tempfile.TemporaryDirectory(
                prefix="hinge-profile-photo-"
            ) as temp_dir:
                target = Path(temp_dir) / "screen.png"
                driver.screenshot(target)
                image_bytes = target.read_bytes()
            profile_photo_png = profile_photo_mod.build_thumbnail_png(
                image_bytes, card.bounds
            )
        except Exception:
            profile_photo_png = None

    def maybe_capture(snapshot: Sequence[ui.Node]) -> None:
        nonlocal capture_dir, capture_counter
        if not capture_photos:
            return
        titles, has_photo_card = _snapshot_photo_titles(snapshot)
        if not titles:
            return
        for title in titles:
            key = " ".join(title.casefold().split())
            if key in captured:
                continue
            if not has_photo_card and key in heading_only:
                continue
            if capture_dir is None:
                capture_dir = Path(
                    tempfile.mkdtemp(prefix="hinge-photo-prompts-")
                )
            capture_counter += 1
            target = capture_dir / f"photo-prompt-{capture_counter}.png"
            driver.screenshot(target)
            if has_photo_card:
                captured[key] = str(target)
                heading_only.pop(key, None)
            else:
                heading_only[key] = str(target)

    maybe_capture(current)
    maybe_capture_profile_photo(current)
    consecutive_empty = 0
    complete = False
    scrolls = 0
    final_state = initial_state
    horizontal_vitals_snapshots: list[list[ui.Node]] = []
    horizontal_swipes = 0
    horizontal_complete = True
    horizontal_scanned = False

    def explore_horizontal(
        nodes: Sequence[ui.Node],
    ) -> tuple[list[ui.Node] | None, str]:
        nonlocal horizontal_swipes, horizontal_complete, horizontal_scanned
        if horizontal_scanned:
            return None, initial_state
        if profile_mod.find_horizontal_vitals_container(nodes) is None:
            return None, initial_state
        horizontal_scanned = True
        scan = _scan_horizontal_vitals(driver, config, nodes, sleep=sleep)
        horizontal_vitals_snapshots.extend(scan.vitals_snapshots)
        horizontal_swipes += scan.swipes
        if not scan.complete:
            horizontal_complete = False
        if not states.is_profile_screen(scan.screen_state):
            return None, scan.screen_state
        return scan.nodes, scan.screen_state

    restored, scan_state = explore_horizontal(current)
    aborted = not states.is_profile_screen(scan_state)
    if aborted:
        final_state = scan_state
    elif restored is not None:
        current = restored
        snapshots[-1] = current
    stitched = profile_mod.stitch_snapshots(
        [profile_mod.ordered_tokens(snapshot) for snapshot in snapshots]
    )
    scroll_start, scroll_end = vertical_scroll_points(driver)

    while not aborted and scrolls < config.max_scrolls:
        pre_state = states.classify_screen(current, config.limit_markers)
        if not states.is_profile_screen(pre_state):
            final_state = pre_state
            break
        driver.swipe(scroll_start, scroll_end, SCROLL_DURATION_MS)
        scrolls += 1
        if config.settle_delay_sec > 0:
            sleep(config.settle_delay_sec)
        next_nodes = list(driver.dump())
        next_state = states.classify_screen(next_nodes, config.limit_markers)
        if not states.is_profile_screen(next_state):
            final_state = next_state
            break
        current = next_nodes
        snapshots.append(current)
        maybe_capture(current)
        maybe_capture_profile_photo(current)
        restored, scan_state = explore_horizontal(current)
        if not states.is_profile_screen(scan_state):
            final_state = scan_state
            break
        if restored is not None:
            current = restored
            snapshots[-1] = current
        new_stitched = profile_mod.stitch_snapshots(
            [profile_mod.ordered_tokens(snapshot) for snapshot in snapshots]
        )
        if new_stitched == stitched:
            consecutive_empty += 1
        else:
            stitched = new_stitched
            consecutive_empty = 0
        if consecutive_empty >= 2:
            complete = True
            break

    for key, path in heading_only.items():
        captured.setdefault(key, path)

    extraction_complete = complete and horizontal_complete
    extracted = profile_mod.extract_profile_from_snapshots(
        snapshots,
        incomplete=not extraction_complete,
        vitals_snapshots=horizontal_vitals_snapshots,
        name_hint=name_hint,
    )
    extracted = profile_mod.attach_photo_screenshots(extracted, captured)
    return ExtractionResult(
        profile=extracted,
        screen_state=final_state,
        complete=extraction_complete,
        scrolls=top_scrolls + scrolls + horizontal_swipes,
        nodes=current,
        start_nodes=start_nodes,
        top_reached=top_reached,
        capture_dir=str(capture_dir) if capture_dir is not None else None,
        photo_screenshots=captured,
        profile_photo_png=profile_photo_png,
    )


def default_qualifier(config: Config) -> location_mod.ProfileQualifier:
    """Create the production Campania qualifier backed by the OpenCode client."""
    qualification = config.qualification
    return location_mod.ProfileQualifier(
        ranker_mod.OpenCodeClient(),
        model=qualification.model,
        timeout_sec=qualification.timeout_sec,
        extra_places=qualification.extra_places,
        extra_institutions=qualification.extra_institutions,
        extra_tie_only_cues=qualification.extra_tie_only_cues,
    )


def default_ranker(config: Config) -> Any:
    """Create the production ranker backed by the local OpenCode service."""
    return result_cache.CachedRanker(
        ranker_mod.ProfileRanker(
            ranker_mod.OpenCodeClient(),
            model=config.ranker_model,
            timeout_sec=config.ranker_timeout_sec,
        ),
        result_cache.ModelResultCache(config.artifacts_dir),
    )


def default_compatibility(config: Config) -> Any:
    """Create the production compatibility evaluator with local caching."""
    compatibility = config.compatibility
    evaluator = compatibility_mod.ProfileCompatibilityEvaluator(
        ranker_mod.OpenCodeClient(),
        model=compatibility.model,
        timeout_sec=compatibility.timeout_sec,
        soft=compatibility.soft,
    )
    return result_cache.CachedCompatibilityEvaluator(
        evaluator,
        result_cache.ModelResultCache(config.artifacts_dir),
        model=compatibility.model,
        soft=compatibility.soft,
    )


def default_standout_selector(config: Config) -> Any:
    """Create the production Standouts compatibility selector."""
    compatibility = config.compatibility
    return compatibility_mod.StandoutSelector(
        ranker_mod.OpenCodeClient(),
        model=compatibility.model,
        timeout_sec=config.standout_timeout_sec,
        soft=compatibility.soft,
    )


@dataclass(frozen=True)
class RankedSelection:
    result: ranker_mod.RankingResult
    profile: profile_mod.Profile
    prompt: profile_mod.Prompt


def rank_profile_selection(
    profile: profile_mod.Profile,
    qualification: Any,
    active_ranker: Any,
    screenshots: Mapping[str, str] | None = None,
) -> RankedSelection | None:
    """Rank a location-qualified profile and resolve the selected prompt/fields."""
    result = ranker_mod.rank_if_qualified(
        profile, qualification, active_ranker, screenshots=screenshots
    )
    if result is None:
        return None
    candidates = ranker_mod.build_candidates(profile, screenshots)
    candidate = next(
        (item for item in candidates if item.id == result.selected_id), None
    )
    if candidate is None:
        raise ranker_mod.InvalidRankingResult(
            f"selected candidate id not found: {result.selected_id}"
        )
    if not 0 <= candidate.prompt_index < len(profile.prompts):
        raise ranker_mod.InvalidRankingResult(
            f"selected prompt index out of range: {candidate.prompt_index}"
        )
    prompt = profile.prompts[candidate.prompt_index]
    photo_description = (
        result.photo_description if prompt.kind == "photo" else ""
    )
    return RankedSelection(
        result=result,
        profile=profile.with_selected_prompt(prompt, photo_description),
        prompt=prompt,
    )


def _qualification_fields(
    qualification: location_mod.QualificationResult,
) -> dict[str, Any]:
    return {
        "source": qualification.source,
        "verdict": qualification.verdict,
        "cues": list(qualification.cue_texts),
        "evidence": list(qualification.evidence),
        "reason": qualification.reason,
    }


def _compatibility_fields(
    compatibility: Any,
) -> dict[str, Any]:
    return {
        "compatibility_source": compatibility.source,
        "compatibility_verdict": compatibility.verdict,
        "compatibility_evidence": list(compatibility.evidence),
        "compatibility_reason": compatibility.reason,
    }


def _format_compatibility_log(compatibility: Any) -> str:
    evidence = "; ".join(compatibility.evidence) or "(none)"
    return (
        f"source={compatibility.source} | verdict={compatibility.verdict} "
        f"| evidence={evidence} | reason={compatibility.reason}"
    )


def _format_location_lines(report: Any) -> list[str]:
    cues = "; ".join(report.cues) if report.cues else "(none)"
    evidence = "; ".join(report.evidence) if report.evidence else "(none)"
    return [
        f"Qualification source: {report.source or '(none)'}",
        f"Location verdict: {report.verdict or '(none)'}",
        f"Location cues: {cues}",
        f"Location evidence: {evidence}",
        f"Location reason: {report.reason or '(none)'}",
    ]


def _format_selected_prompt(
    prompt: profile_mod.Prompt, photo_description: str = ""
) -> str:
    base = f"[{prompt.kind}] {prompt.topic}"
    if prompt.kind == "photo":
        if photo_description:
            base += f" | photo: {photo_description}"
    elif prompt.kind == "option" and prompt.options:
        base += f" | options: {'; '.join(prompt.options)}"
    elif prompt.answer:
        base += f" | answer: {prompt.answer}"
    return base


def _choose_option_index(
    prompt: profile_mod.Prompt, opener_text: str
) -> int:
    """Pick the prompt-poll option most referenced by the generated opener."""
    if prompt.kind != "option" or len(prompt.options) <= 1:
        return 0
    opener_tokens = {
        token
        for token in re.findall(r"\w+", opener_text.casefold())
        if len(token) >= 3
    }
    best_index = 0
    best_score = 0
    for index, option in enumerate(prompt.options):
        option_tokens = {
            token
            for token in re.findall(r"\w+", option.casefold())
            if len(token) >= 3
        }
        score = len(option_tokens & opener_tokens)
        if score > best_score:
            best_index = index
            best_score = score
    return best_index


def _format_qualification_log(
    result: location_mod.QualificationResult,
) -> str:
    cues = "; ".join(result.cue_texts) or "(none)"
    evidence = "; ".join(result.evidence) or "(none)"
    return (
        f"source={result.source} | verdict={result.verdict} | cues={cues} "
        f"| evidence={evidence} | reason={result.reason}"
    )


@dataclass
class DryRunReport:
    profile_name: str = ""
    qualified: bool = False
    source: str = ""
    verdict: str = ""
    cues: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    reason: str = ""
    opener: str | None = None
    screen_state: str = states.UNKNOWN_SCREEN
    complete: bool = True
    scrolls: int = 0
    stop_reason: str | None = None
    selected_prompt_kind: str = ""
    selected_prompt_topic: str = ""
    compatibility_source: str = ""
    compatibility_verdict: str = ""
    compatibility_evidence: list[str] = field(default_factory=list)
    compatibility_reason: str = ""
    compatibility_failure: str = ""

    @property
    def qualification_source(self) -> str:
        return self.source

    @property
    def qualification_verdict(self) -> str:
        return self.verdict

    @property
    def qualification_cues(self) -> list[str]:
        return self.cues

    @property
    def qualification_evidence(self) -> list[str]:
        return self.evidence

    @property
    def qualification_reason(self) -> str:
        return self.reason

    def format(self) -> str:
        lines = ["Dry run (no device input)"]
        if self.screen_state != states.DISCOVER_PROFILE:
            lines.append(f"Screen: {self.screen_state}")
            return "\n".join(lines)
        lines.append(f"Profile: {self.profile_name or '(unknown)'}")
        lines.append(f"Qualified: {'yes' if self.qualified else 'no'}")
        lines.extend(_format_location_lines(self))
        if any(
            (
                self.compatibility_source,
                self.compatibility_verdict,
                self.compatibility_evidence,
                self.compatibility_reason,
            )
        ):
            evidence = (
                "; ".join(self.compatibility_evidence) or "(none)"
            )
            lines.append(
                "Compatibility source: "
                f"{self.compatibility_source or '(none)'}"
            )
            lines.append(
                "Compatibility verdict: "
                f"{self.compatibility_verdict or '(none)'}"
            )
            lines.append(f"Compatibility evidence: {evidence}")
            lines.append(
                "Compatibility reason: "
                f"{self.compatibility_reason or '(none)'}"
            )
        if self.compatibility_failure:
            lines.append(
                "Compatibility failure: "
                f"{compatibility_mod.format_failure_kinds([self.compatibility_failure])}"
            )
        if self.selected_prompt_topic:
            lines.append(
                "Selected prompt: "
                f"[{self.selected_prompt_kind}] {self.selected_prompt_topic}"
            )
        lines.append(
            f"Opener: {self.opener if self.opener else '(none generated)'}"
        )
        extraction_text = "complete" if self.complete else "incomplete"
        lines.append(f"Extraction: {extraction_text} ({self.scrolls} scrolls)")
        if self.stop_reason:
            lines.append(f"Stop reason: {self.stop_reason}")
        return "\n".join(lines)


@dataclass
class InspectReport:
    screen_state: str = states.DISCOVER_PROFILE
    profile_name: str = ""
    qualified: bool = False
    source: str = ""
    verdict: str = ""
    cues: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    reason: str = ""
    prompts: tuple[profile_mod.Prompt, ...] = ()
    vitals: tuple[profile_mod.Vital, ...] = ()
    complete: bool = True
    scrolls: int = 0
    capture_dir: str | None = None
    stop_reason: str | None = None

    @property
    def qualification_source(self) -> str:
        return self.source

    @property
    def qualification_verdict(self) -> str:
        return self.verdict

    @property
    def qualification_cues(self) -> list[str]:
        return self.cues

    @property
    def qualification_evidence(self) -> list[str]:
        return self.evidence

    @property
    def qualification_reason(self) -> str:
        return self.reason

    def format(self) -> str:
        lines = ["Profile inspection (read-only)"]
        if self.screen_state != states.DISCOVER_PROFILE:
            lines.append(f"Screen: {self.screen_state}")
            return "\n".join(lines)
        lines.append(f"Profile: {self.profile_name or '(unknown)'}")
        lines.append(f"Qualified: {'yes' if self.qualified else 'no'}")
        lines.extend(_format_location_lines(self))
        if self.stop_reason:
            lines.append(f"Stop reason: {self.stop_reason}")
        lines.append(
            f"Extraction: {'complete' if self.complete else 'incomplete'} "
            f"({self.scrolls} scrolls)"
        )
        lines.append(f"Vitals: {len(self.vitals)}")
        if not self.vitals:
            lines.append("  (none)")
        for vital in self.vitals:
            lines.append(f"  {vital.label}: {vital.value}")
        lines.append(f"Prompts: {len(self.prompts)}")
        if not self.prompts:
            lines.append("  (none)")
        for prompt in self.prompts:
            if prompt.kind == "photo":
                lines.append(f"  [photo] {prompt.topic}")
                lines.append(
                    f"    Screenshot: {prompt.screenshot_path or '(none)'}"
                )
            elif prompt.kind == "option":
                lines.append(f"  [option] {prompt.topic}")
                options = "; ".join(prompt.options)
                lines.append(f"    Options: {options or '(none)'}")
            else:
                lines.append(f"  [text] {prompt.topic}")
                lines.append(f"    Answer: {prompt.answer or '(none)'}")
        return "\n".join(lines)

    def cleanup(self) -> None:
        cleanup_photo_captures(self.capture_dir)


def dry_run(
    driver: Any,
    config: Config,
    *,
    nodes: Sequence[ui.Node] | None = None,
    ranker: Any | None = None,
    qualifier: Any | None = None,
    compatibility: Any | None = None,
    progress: progress_mod.ProgressLog | None = None,
) -> DryRunReport:
    """Extract the full profile read-only, rank qualified profiles, and report."""
    active_ranker = ranker if ranker is not None else default_ranker(config)
    active_qualifier = (
        qualifier if qualifier is not None else default_qualifier(config)
    )
    active_compatibility = (
        compatibility if compatibility is not None else default_compatibility(config)
    )
    run_started = time.monotonic()
    if progress is not None:
        progress.log("Dry run: extracting current profile (read-only, scroll only)…")
    extraction = extract_full_profile(
        driver, config, nodes=nodes, capture_photos=True, ensure_top=True
    )
    extract_elapsed = time.monotonic() - run_started
    try:
        if extraction.screen_state != states.DISCOVER_PROFILE:
            if progress is not None:
                progress.log(
                    f"Dry run: extraction stopped on screen={extraction.screen_state} "
                    f"| scrolls={extraction.scrolls} ({extract_elapsed:.2f}s)"
                )
            return DryRunReport(
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
            )
        if not extraction.top_reached:
            if progress is not None:
                progress.log(
                    f"Dry run: profile top not confirmed | scrolls={extraction.scrolls} "
                    f"({extract_elapsed:.2f}s)"
                )
            return DryRunReport(
                screen_state=extraction.screen_state,
                complete=False,
                scrolls=extraction.scrolls,
                stop_reason=STOP_PROFILE_TOP_FAILED,
            )
        profile = extraction.profile
        profile_label = profile.name or "(unnamed)"
        if progress is not None:
            progress.log(
                f"Profile: {profile_label} | extraction="
                f"{'complete' if extraction.complete else 'incomplete'} "
                f"| scrolls={extraction.scrolls} | prompts={len(profile.prompts)} "
                f"| vitals: {progress_mod.format_vitals(profile.vitals)} "
                f"({extract_elapsed:.2f}s)"
            )
            progress.log(
                f"Profile prompts: {progress_mod.format_prompts(profile.prompts)}"
            )
        q_started = time.monotonic()
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: checking Campania residence qualification…"
            )
        try:
            qualification = active_qualifier.qualify(profile)
        except Exception:
            if progress is not None:
                progress.log(
                    f"Profile {profile_label}: qualification failed "
                    f"({time.monotonic() - q_started:.2f}s)"
                )
            return DryRunReport(
                profile_name=profile.name,
                qualified=False,
                source=location_mod.SOURCE_MODEL,
                reason="Qualification model adjudication failed.",
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
                stop_reason=STOP_QUALIFICATION_FAILED,
            )
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: "
                f"{'qualified' if qualification.qualified else 'not qualified'} | "
                f"{_format_qualification_log(qualification)} "
                f"({time.monotonic() - q_started:.2f}s)"
            )
        fields = _qualification_fields(qualification)
        if not qualification.qualified:
            return DryRunReport(
                profile_name=profile.name,
                qualified=False,
                **fields,
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
            )
        compat_started = time.monotonic()
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: checking profile compatibility…"
            )
        compat_fields: dict[str, Any]
        try:
            compatibility_result = active_compatibility.evaluate(
                profile, sender=config.sender
            )
        except Exception as exc:
            failure = compatibility_mod.failure_kind(exc)
            if progress is not None:
                progress.log(
                    f"Profile {profile_label}: compatibility failed "
                    f"({compatibility_mod.format_failure_kinds([failure])}) "
                    f"({time.monotonic() - compat_started:.2f}s); "
                    "continuing without compatibility verdict"
                )
            compat_fields = {"compatibility_failure": failure}
        else:
            if progress is not None:
                progress.log(
                    f"Profile {profile_label}: compatibility "
                    f"{compatibility_result.verdict} | "
                    f"{_format_compatibility_log(compatibility_result)} "
                    f"({time.monotonic() - compat_started:.2f}s)"
                )
            compat_fields = _compatibility_fields(compatibility_result)
            if not compatibility_mod.verdict_allows_like(
                compatibility_result.verdict
            ):
                return DryRunReport(
                    profile_name=profile.name,
                    qualified=True,
                    **fields,
                    **compat_fields,
                    opener=None,
                    screen_state=extraction.screen_state,
                    complete=extraction.complete,
                    scrolls=extraction.scrolls,
                )
        r_started = time.monotonic()
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: ranking prompts with "
                f"{config.ranker_model}…"
            )
        try:
            ranked = rank_profile_selection(
                profile,
                qualification,
                active_ranker,
                extraction.photo_screenshots,
            )
        except ranker_mod.RankingError:
            if progress is not None:
                progress.log(
                    f"Profile {profile_label}: ranking failed "
                    f"({time.monotonic() - r_started:.2f}s)"
                )
            return DryRunReport(
                profile_name=profile.name,
                qualified=True,
                **fields,
                **compat_fields,
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
                stop_reason=STOP_RANKING_FAILED,
            )
        if ranked is None:  # pragma: no cover - qualified reaches ranking
            return DryRunReport(
                profile_name=profile.name,
                qualified=False,
                **fields,
                **compat_fields,
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
            )
        photo_description = (
            ranked.result.photo_description
            if ranked.prompt.kind == "photo"
            else ""
        )
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: selected "
                f"{_format_selected_prompt(ranked.prompt, photo_description)} | "
                f"reason={ranked.result.reason} "
                f"({time.monotonic() - r_started:.2f}s)"
            )
        o_started = time.monotonic()
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: generating opener with "
                f"{config.ranker_model}…"
            )
        try:
            selected_opener = active_ranker.write_opener(
                ranked.profile,
                ranked.prompt,
                photo_description=(
                    ranked.result.photo_description
                    if ranked.prompt.kind == "photo"
                    else ""
                ),
                inspiration=config.openers,
                sender=config.sender,
                ranking_reason=ranked.result.reason,
                photo_path=(
                    ranked.prompt.screenshot_path
                    if ranked.prompt.kind == "photo"
                    else ""
                ),
            )
        except Exception:
            if progress is not None:
                progress.log(
                    f"Profile {profile_label}: opener generation failed "
                    f"({time.monotonic() - o_started:.2f}s)"
                )
            return DryRunReport(
                profile_name=profile.name,
                qualified=True,
                **fields,
                **compat_fields,
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
                stop_reason=STOP_OPENER_GENERATION_FAILED,
                selected_prompt_kind=ranked.prompt.kind,
                selected_prompt_topic=ranked.prompt.topic,
            )
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: opener "
                f"({time.monotonic() - o_started:.2f}s): {selected_opener}"
            )
            progress.log(
                f"Dry run finished in {time.monotonic() - run_started:.2f}s"
            )
        return DryRunReport(
            profile_name=profile.name,
            qualified=True,
            **fields,
            **compat_fields,
            opener=selected_opener,
            screen_state=extraction.screen_state,
            complete=extraction.complete,
            scrolls=extraction.scrolls,
            selected_prompt_kind=ranked.prompt.kind,
            selected_prompt_topic=ranked.prompt.topic,
        )
    finally:
        cleanup_photo_captures(extraction.capture_dir)


def inspect_profile(
    driver: Any,
    config: Config,
    *,
    nodes: Sequence[ui.Node] | None = None,
    qualifier: Any | None = None,
    progress: progress_mod.ProgressLog | None = None,
) -> InspectReport:
    """Read-only scroll extraction with prompt/vitals/screenshot reporting."""
    run_started = time.monotonic()
    if progress is not None:
        progress.log("Inspect: extracting current profile (read-only, scroll only)…")
    extraction = extract_full_profile(
        driver, config, nodes=nodes, capture_photos=True, ensure_top=True
    )
    extract_elapsed = time.monotonic() - run_started
    if extraction.screen_state != states.DISCOVER_PROFILE:
        if progress is not None:
            progress.log(
                f"Inspect: extraction stopped on screen={extraction.screen_state} "
                f"| scrolls={extraction.scrolls} ({extract_elapsed:.2f}s)"
            )
        return InspectReport(
            screen_state=extraction.screen_state,
            complete=extraction.complete,
            scrolls=extraction.scrolls,
            capture_dir=extraction.capture_dir,
        )
    if not extraction.top_reached:
        if progress is not None:
            progress.log(
                f"Inspect: profile top not confirmed | scrolls={extraction.scrolls} "
                f"({extract_elapsed:.2f}s)"
            )
        return InspectReport(
            screen_state=extraction.screen_state,
            complete=False,
            scrolls=extraction.scrolls,
            capture_dir=extraction.capture_dir,
            stop_reason=STOP_PROFILE_TOP_FAILED,
        )
    profile = extraction.profile
    profile_label = profile.name or "(unnamed)"
    if progress is not None:
        progress.log(
            f"Profile: {profile_label} | extraction="
            f"{'complete' if extraction.complete else 'incomplete'} "
            f"| scrolls={extraction.scrolls} | prompts={len(profile.prompts)} "
            f"| vitals: {progress_mod.format_vitals(profile.vitals)} "
            f"({extract_elapsed:.2f}s)"
        )
        progress.log(
            f"Profile prompts: {progress_mod.format_prompts(profile.prompts)}"
        )
    active_qualifier = (
        qualifier if qualifier is not None else default_qualifier(config)
    )
    q_started = time.monotonic()
    if progress is not None:
        progress.log(
            f"Profile {profile_label}: checking Campania residence qualification…"
        )
    try:
        qualification = active_qualifier.qualify(profile)
    except Exception:
        if progress is not None:
            progress.log(
                f"Profile {profile_label}: qualification failed "
                f"({time.monotonic() - q_started:.2f}s)"
            )
        return InspectReport(
            screen_state=extraction.screen_state,
            profile_name=profile.name,
            qualified=False,
            source=location_mod.SOURCE_MODEL,
            reason="Qualification model adjudication failed.",
            prompts=profile.prompts,
            vitals=profile.vitals,
            complete=extraction.complete,
            scrolls=extraction.scrolls,
            capture_dir=extraction.capture_dir,
            stop_reason=STOP_QUALIFICATION_FAILED,
        )
    if progress is not None:
        progress.log(
            f"Profile {profile_label}: "
            f"{'qualified' if qualification.qualified else 'not qualified'} | "
            f"{_format_qualification_log(qualification)} "
            f"({time.monotonic() - q_started:.2f}s)"
        )
        progress.log(
            f"Inspect finished in {time.monotonic() - run_started:.2f}s"
        )
    return InspectReport(
        screen_state=extraction.screen_state,
        profile_name=profile.name,
        qualified=qualification.qualified,
        **_qualification_fields(qualification),
        prompts=profile.prompts,
        vitals=profile.vitals,
        complete=extraction.complete,
        scrolls=extraction.scrolls,
        capture_dir=extraction.capture_dir,
    )


@dataclass
class StandoutCandidate:
    """One scanned Standouts profile eligible for the rose selection."""

    index: int
    card_name: str
    profile: profile_mod.Profile
    qualification: location_mod.QualificationResult


@dataclass
class RunResult:
    profiles_seen: int = 0
    qualified: int = 0
    skipped: int = 0
    likes_sent: int = 0
    roses_sent: int = 0
    rose_status: str = "not_attempted"
    rose_remaining: int | None = None
    rose_candidates_scanned: int = 0
    rose_candidates_eligible: int = 0
    stop_reason: str = ""
    screenshot_path: str | None = None
    log_path: str | None = None
    run_id: str | None = None
    audit_db_path: str | None = None
    compatibility_failures: list[str] = field(default_factory=list)

    def format_summary(self) -> str:
        lines = [
            "Summary",
            f"Profiles seen: {self.profiles_seen}",
            f"Qualified: {self.qualified}",
            f"Skipped: {self.skipped}",
            f"Likes sent: {self.likes_sent}",
        ]
        if self.roses_sent:
            lines.append(f"Roses sent: {self.roses_sent}")
        lines.append(f"Stop reason: {self.stop_reason}")
        if self.compatibility_failures:
            label = (
                "Compatibility failure"
                if len(self.compatibility_failures) == 1
                else "Compatibility failures"
            )
            lines.append(
                f"{label}: "
                f"{compatibility_mod.format_failure_kinds(self.compatibility_failures)}"
            )
        lines.append(f"Screenshot: {self.screenshot_path or '(none)'}")
        if self.run_id:
            lines.append(f"Run ID: {self.run_id}")
        if self.audit_db_path:
            lines.append(f"Audit DB: {self.audit_db_path}")
        if self.log_path:
            lines.append(f"Log: {self.log_path}")
        return "\n".join(lines)


class Runner:
    """State-machine loop over dumps; fails closed on any unknown screen."""

    def __init__(
        self,
        driver: Any,
        config: Config,
        *,
        max_likes: int | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        ranker: Any | None = None,
        qualifier: Any | None = None,
        compatibility: Any | None = None,
        standout_selector: Any | None = None,
        audit_writer: audit_log.AuditWriter | None = None,
        progress: progress_mod.ProgressLog | None = None,
    ) -> None:
        self._progress = progress
        self._driver_stats = (
            progress_mod.CountingDriver(driver) if progress is not None else None
        )
        self.driver = self._driver_stats if self._driver_stats is not None else driver
        self.config = config
        self.max_likes = config.max_likes if max_likes is None else max_likes
        if self.max_likes is not None and self.max_likes < 0:
            raise ValueError("max_likes must be >= 0 or None")
        self._sleep = sleep
        self._clock = clock
        self.ranker = ranker if ranker is not None else default_ranker(config)
        self.qualifier = (
            qualifier if qualifier is not None else default_qualifier(config)
        )
        self.compatibility = (
            compatibility
            if compatibility is not None
            else default_compatibility(config)
        )
        self.standout_selector = (
            standout_selector
            if standout_selector is not None
            else default_standout_selector(config)
        )
        self.audit_writer = (
            audit_writer
            if audit_writer is not None
            else audit_log.AuditLogWriter(config.artifacts_dir)
        )

    def _log(self, message: str) -> None:
        if self._progress is not None:
            self._progress.log(message)

    def _elapsed(self, started: float) -> float:
        return self._clock() - started

    def _driver_counts(self) -> str:
        if self._driver_stats is None:
            return ""
        return self._driver_stats.format_counts()

    def _settle(self) -> None:
        if self.config.settle_delay_sec > 0:
            self._sleep(self.config.settle_delay_sec)

    def _screenshot_path(self, reason: str) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        return Path(self.config.artifacts_dir) / f"stop-{reason}-{stamp}.png"

    def _audit_write(self, record: dict[str, Any]) -> None:
        try:
            self.audit_writer.write(record)
        except Exception:
            pass

    def _write_profile(
        self,
        record: audit_log.ProfileAuditRecord | None,
        status: str,
    ) -> None:
        if record is None:
            return
        self._audit_write(record.to_dict(status))

    def _write_rose(
        self,
        record: audit_log.RoseAuditRecord | None,
        status: str,
    ) -> None:
        if record is None:
            return
        self._audit_write(record.to_dict(status))

    def _save_profile_photo(
        self, extraction: ExtractionResult, sequence: int
    ) -> str | None:
        if not extraction.profile_photo_png:
            return None
        try:
            return profile_photo_mod.save_thumbnail(
                self.config.artifacts_dir,
                self.audit_writer.run_id,
                sequence,
                extraction.profile_photo_png,
            )
        except Exception:
            return None

    def _stop(
        self,
        result: RunResult,
        reason: str,
        profile_record: audit_log.ProfileAuditRecord | None = None,
        *,
        rose_record: audit_log.RoseAuditRecord | None = None,
    ) -> RunResult:
        result.stop_reason = reason
        self._log(
            f"Stop condition: {reason} | profiles_seen={result.profiles_seen} "
            f"qualified={result.qualified} skipped={result.skipped} "
            f"likes_sent={result.likes_sent} roses_sent={result.roses_sent} "
            f"rose_status={result.rose_status}"
        )
        path = self._screenshot_path(reason)
        self.driver.screenshot(path)
        result.screenshot_path = str(path)
        self._log(f"Saved stop screenshot: {path}")
        self._write_profile(profile_record, reason)
        self._write_rose(rose_record, reason)
        self._audit_write(
            audit_log.build_run_record(
                profiles_seen=result.profiles_seen,
                qualified=result.qualified,
                skipped=result.skipped,
                likes_sent=result.likes_sent,
                roses_sent=result.roses_sent,
                rose_status=result.rose_status,
                rose_remaining=result.rose_remaining,
                rose_candidates_scanned=result.rose_candidates_scanned,
                rose_candidates_eligible=result.rose_candidates_eligible,
                stop_reason=result.stop_reason,
                screenshot_path=result.screenshot_path,
            )
        )
        if getattr(self.audit_writer, "written", False):
            result.run_id = self.audit_writer.run_id
            result.audit_db_path = self.audit_writer.database_path
        result.log_path = None
        return result

    def _wait_for_screen(
        self, accepted: Sequence[str]
    ) -> tuple[str, list[ui.Node]]:
        """Poll until one of the accepted states or the limit prompt appears."""
        accepted_set = set(accepted)
        deadline = self._clock() + self.config.timeout_sec
        while True:
            nodes = self.driver.dump()
            state = states.classify_screen(nodes, self.config.limit_markers)
            if state in accepted_set or state == states.LIMIT_PROMPT:
                return state, nodes
            if self._clock() >= deadline:
                return state, nodes
            self._sleep(self.config.poll_interval_sec)

    def _wait_for_composer(
        self, *, rose: bool = False
    ) -> tuple[str, list[ui.Node]]:
        """Wait for the like/rose composer, scrolling clipped controls into view."""
        deadline = self._clock() + self.config.timeout_sec
        scroll_attempts = 0
        max_scroll_attempts = 3
        send_patterns = (
            states.ROSE_SEND_PATTERNS if rose else states.SEND_PATTERNS
        )
        composer_states = (
            (states.STANDOUT_COMPOSER,)
            if rose
            else (states.LIKE_COMPOSER,)
        )
        profile_states = (
            states.DISCOVER_PROFILE,
            states.STANDOUT_PROFILE,
            states.UNKNOWN_SCREEN,
        )
        while True:
            nodes = self.driver.dump()
            state = states.classify_screen(nodes, self.config.limit_markers)
            if state == states.LIMIT_PROMPT:
                return state, nodes
            if state in composer_states:
                input_node = states.find_label(
                    nodes, states.COMPOSER_INPUT_PATTERNS
                )
                send_node = states.find_label(nodes, send_patterns)
                controls = [
                    node
                    for node in (input_node, send_node)
                    if node is not None
                ]
                needs_scroll = send_node is None or any(
                    not states.is_safe_tap_target(node, nodes)
                    for node in controls
                )
            else:
                needs_scroll = (
                    state in profile_states
                    and states.has_label(
                        nodes, states.COMPOSER_INPUT_PATTERNS
                    )
                )
            if needs_scroll and self._clock() < deadline:
                if scroll_attempts >= max_scroll_attempts:
                    return state, nodes
                scroll_start, scroll_end = vertical_scroll_points(self.driver)
                self.driver.swipe(scroll_start, scroll_end, SCROLL_DURATION_MS)
                self._settle()
                scroll_attempts += 1
                continue
            if state in composer_states and not needs_scroll:
                return state, nodes
            if self._clock() >= deadline:
                return state, nodes
            self._sleep(self.config.poll_interval_sec)

    def _wait_for_profile_change(
        self, before_key: tuple[str, str]
    ) -> tuple[str, str, list[ui.Node]]:
        deadline = self._clock() + self.config.timeout_sec
        while True:
            nodes = self.driver.dump()
            state = states.classify_screen(nodes, self.config.limit_markers)
            if state == states.LIMIT_PROMPT:
                return "limit", state, nodes
            if state == states.DISCOVER_PROFILE:
                profile = states.extract_profile(nodes)
                if profile.identity() != before_key:
                    return "changed", state, nodes
            if self._clock() >= deadline:
                return "timeout", state, nodes
            self._sleep(self.config.poll_interval_sec)

    def _wait_for_send_result(
        self, before_key: tuple[str, str], *, accept_confirmation: bool = True
    ) -> tuple[str, str, list[ui.Node]]:
        deadline = self._clock() + self.config.timeout_sec
        while True:
            nodes = self.driver.dump()
            state = states.classify_screen(nodes, self.config.limit_markers)
            if state == states.SEND_CONFIRMATION and accept_confirmation:
                return "confirmation", state, nodes
            if state == states.LIMIT_PROMPT:
                return "limit", state, nodes
            if state == states.DISCOVER_PROFILE:
                profile = states.extract_profile(nodes)
                if profile.identity() != before_key:
                    return "new_profile", state, nodes
            if self._clock() >= deadline:
                return "timeout", state, nodes
            self._sleep(self.config.poll_interval_sec)

    def _wait_for_standout_send_result(
        self, before_key: tuple[str, str]
    ) -> tuple[str, str, list[ui.Node]]:
        """Wait for the rose composer to close after submitting a rose."""
        deadline = self._clock() + self.config.timeout_sec
        while True:
            nodes = self.driver.dump()
            state = states.classify_screen(nodes, self.config.limit_markers)
            if state == states.LIMIT_PROMPT:
                return "limit", state, nodes
            if state == states.SEND_CONFIRMATION:
                return "confirmation", state, nodes
            if state == states.ROSE_SENT_CONFIRMATION:
                dismiss = states.find_label(
                    nodes, states.ROSE_SENT_DISMISS_PATTERNS
                )
                if dismiss is None:
                    return "confirmation", state, nodes
                self._log(
                    "Standouts: rose sent confirmation shown; dismissing with "
                    "Not now…"
                )
                self.driver.tap(dismiss)
                self._settle()
                if self._clock() >= deadline:
                    return "sent", states.ROSE_SENT_CONFIRMATION, nodes
                continue
            if state == states.STANDOUT_COMPOSER:
                pass
            elif state == states.STANDOUT_PROFILE:
                profile = states.extract_profile(nodes)
                if profile.identity() != before_key:
                    return "sent", state, nodes
                return "sent", state, nodes
            elif state in (states.STANDOUTS, states.DISCOVER_PROFILE):
                return "sent", state, nodes
            if self._clock() >= deadline:
                return "timeout", state, nodes
            self._sleep(self.config.poll_interval_sec)

    def _locate_like_target(
        self,
        prompt: profile_mod.Prompt,
        start_nodes: Sequence[ui.Node],
        *,
        option_index: int = 0,
    ) -> tuple[ui.Node | None, list[ui.Node], str]:
        """Locate the chosen card's own Like control, scrolling if needed."""
        current = list(start_nodes)
        state = states.classify_screen(current, self.config.limit_markers)
        control = states.find_card_like_control(
            current, prompt, option_index=option_index
        )
        if control is not None:
            return control, current, state

        def signature(nodes: Sequence[ui.Node]) -> list[str]:
            return [
                token.label
                for token in profile_mod.extract_stable_tokens(nodes)
            ]

        # Scroll back to the top of the profile first with quick swipes.
        if not states.is_profile_screen(state):
            return None, current, state
        for next_nodes, next_state, stable in _quick_scroll_to_top_steps(
            self.driver,
            self.config,
            start_nodes=current,
            max_attempts=max(self.config.max_scrolls, 12),
            sleep=self._sleep,
        ):
            current = next_nodes
            state = next_state
            if not states.is_profile_screen(next_state):
                return None, current, next_state
            control = states.find_card_like_control(
                current, prompt, option_index=option_index
            )
            if control is not None:
                return control, current, state
            if stable:
                break

        # Then scan downward until the selected card and its control appear.
        empty_scrolls = 0
        previous = signature(current)
        scroll_start, scroll_end = vertical_scroll_points(self.driver)
        for _ in range(
            self.config.max_scrolls + LIKE_TARGET_EXTRA_SCROLLS
        ):
            state = states.classify_screen(current, self.config.limit_markers)
            if not states.is_profile_screen(state):
                return None, current, state
            self.driver.swipe(scroll_start, scroll_end, SCROLL_DURATION_MS)
            self._settle()
            current = list(self.driver.dump())
            state = states.classify_screen(current, self.config.limit_markers)
            if not states.is_profile_screen(state):
                return None, current, state
            control = states.find_card_like_control(
                current, prompt, option_index=option_index
            )
            if control is not None:
                return control, current, state
            next_signature = signature(current)
            if next_signature == previous:
                empty_scrolls += 1
            else:
                empty_scrolls = 0
                previous = next_signature
            if empty_scrolls >= 2:
                break
        return None, current, state

    @staticmethod
    def _standout_carousel_container(
        nodes: Sequence[ui.Node],
    ) -> ui.Node | None:
        candidates = [
            node
            for node in nodes
            if node.scrollable
            and node.bounds[2] > node.bounds[0]
            and node.bounds[3] > node.bounds[1]
        ]
        if not candidates:
            return None
        return max(
            candidates,
            key=lambda node: (node.bounds[2] - node.bounds[0])
            * (node.bounds[3] - node.bounds[1]),
        )

    def _standout_card_tap_node(
        self, nodes: Sequence[ui.Node]
    ) -> ui.Node | None:
        container = self._standout_carousel_container(nodes)
        if container is None:
            return None
        x1, y1, x2, y2 = container.bounds
        x = (x1 + x2) // 2
        y = y1 + max(1, (y2 - y1) * 2 // 5)
        return ui.Node(
            center=(x, y),
            bounds=(x - 1, y - 1, x + 1, y + 1),
            clickable=True,
        )

    def _standout_swipe_points(
        self, nodes: Sequence[ui.Node], *, forward: bool = True
    ) -> tuple[tuple[int, int], tuple[int, int]] | None:
        container = self._standout_carousel_container(nodes)
        if container is None:
            return None
        x1, y1, x2, y2 = container.bounds
        width = x2 - x1
        if width <= 0:
            return None
        margin = max(20, min(120, width // 8))
        left = x1 + margin
        right = x2 - margin
        if right <= left:
            return None
        y = (y1 + y2) // 2
        if forward:
            return (right, y), (left, y)
        return (left, y), (right, y)

    def _standout_card_name(self, nodes: Sequence[ui.Node]) -> str:
        container = self._standout_carousel_container(nodes)
        if container is None:
            return ""
        x1, y1, x2, y2 = container.bounds
        midpoint = (x1 + x2) // 2
        for token in profile_mod.extract_stable_tokens(nodes):
            if not (x1 <= token.x < midpoint and y1 <= token.y <= y2):
                continue
            label = token.label.strip()
            if label:
                return label
        return ""

    @staticmethod
    def _same_standout_name(first: str, second: str) -> bool:
        normalize = lambda value: " ".join(value.casefold().split())
        return normalize(first) == normalize(second)

    def _leave_standouts_to_discover(
        self, result: RunResult, nodes: Sequence[ui.Node]
    ) -> tuple[RunResult | None, list[ui.Node] | None]:
        state = states.classify_screen(nodes, self.config.limit_markers)
        if state == states.LIMIT_PROMPT:
            return self._stop(result, STOP_LIMIT_REACHED), None
        if state == states.DISCOVER_PROFILE:
            return None, list(nodes)
        discover_nav = states.find_bottom_nav(nodes, "Discover")
        if discover_nav is None:
            self._log("Standouts: Discover navigation button not found")
            return self._stop(result, STOP_UNKNOWN_SCREEN), None
        self.driver.tap(discover_nav)
        self._settle()
        next_state, next_nodes = self._wait_for_screen(
            (states.DISCOVER_PROFILE,)
        )
        if next_state == states.LIMIT_PROMPT:
            return self._stop(result, STOP_LIMIT_REACHED), None
        if next_state != states.DISCOVER_PROFILE:
            self._log(
                f"Standouts: could not return to Discover (state={next_state})"
            )
            return self._stop(result, STOP_UNKNOWN_SCREEN), None
        return None, next_nodes

    def _run_standout_rose(
        self, result: RunResult, nodes: Sequence[ui.Node]
    ) -> tuple[RunResult | None, list[ui.Node] | None]:
        """Prioritize spending one available rose on the best Standout profile."""
        nav = states.find_bottom_nav(nodes, "Standouts")
        if nav is None:
            self._log(
                "Standouts: navigation button not visible; skipping rose priority"
            )
            return None, list(nodes)
        self._log("Standouts: opening Standouts to check rose availability…")
        result.rose_status = "failed"
        self.driver.tap(nav)
        self._settle()
        state, nodes = self._wait_for_screen((states.STANDOUTS,))
        if state == states.LIMIT_PROMPT:
            return self._stop(result, STOP_LIMIT_REACHED), None
        if state != states.STANDOUTS:
            self._log(f"Standouts: did not open (state={state})")
            return self._stop(result, STOP_UNKNOWN_SCREEN), None
        count = states.rose_count(nodes)
        if count is None:
            rose_deadline = self._clock() + min(self.config.timeout_sec, 5.0)
            while count is None and self._clock() < rose_deadline:
                self._sleep(self.config.poll_interval_sec)
                next_nodes = list(self.driver.dump())
                next_state = states.classify_screen(
                    next_nodes, self.config.limit_markers
                )
                if next_state == states.LIMIT_PROMPT:
                    return self._stop(result, STOP_LIMIT_REACHED), None
                if next_state != states.STANDOUTS:
                    self._log(
                        "Standouts: screen changed while checking rose count "
                        f"(state={next_state})"
                    )
                    return self._stop(result, STOP_UNKNOWN_SCREEN), None
                nodes = next_nodes
                count = states.rose_count(nodes)
        if count is None or count <= 0:
            shown = "unknown" if count is None else str(count)
            result.rose_status = "unavailable"
            result.rose_remaining = count if count is not None else None
            self._log(
                f"Standouts: no rose available (count={shown}); "
                "continuing with Discover"
            )
            return self._leave_standouts_to_discover(result, nodes)
        result.rose_remaining = count
        self._log(
            f"Standouts: {count} rose{'s' if count != 1 else ''} available; "
            "scanning profiles…"
        )
        if states.has_standout_end_marker(nodes):
            back_to_start = states.find_label(
                nodes, states.BACK_TO_START_PATTERN
            )
            if back_to_start is None:
                return (
                    self._stop(result, STOP_STANDOUT_TARGET_NOT_FOUND),
                    None,
                )
            self.driver.tap(back_to_start)
            self._settle()
            state, nodes = self._wait_for_screen((states.STANDOUTS,))
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED), None
            if state != states.STANDOUTS:
                return self._stop(result, STOP_UNKNOWN_SCREEN), None

        candidates: list[StandoutCandidate] = []
        first_card_name = ""
        card_index = 0
        scan_limit = self.config.max_standout_profiles
        while card_index < scan_limit:
            state = states.classify_screen(nodes, self.config.limit_markers)
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED), None
            if state != states.STANDOUTS:
                self._log(f"Standouts: unexpected screen while scanning ({state})")
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
            if states.has_standout_end_marker(nodes):
                break
            card_name = self._standout_card_name(nodes)
            if card_index == 0:
                first_card_name = card_name
            self._log(
                f"Standouts #{card_index + 1}: opening "
                f"{card_name or '(unnamed)'}…"
            )
            tap_node = self._standout_card_tap_node(nodes)
            if tap_node is None:
                self._log("Standouts: carousel container not found")
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
            self.driver.tap(tap_node)
            self._settle()
            state, profile_nodes = self._wait_for_screen(
                (states.STANDOUT_PROFILE,)
            )
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED), None
            if state != states.STANDOUT_PROFILE:
                self._log(
                    f"Standouts #{card_index + 1}: profile did not open "
                    f"(state={state})"
                )
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
            result.rose_candidates_scanned += 1
            extraction_started = self._clock()
            extraction = extract_full_profile(
                self.driver,
                self.config,
                nodes=profile_nodes,
                capture_photos=False,
                ensure_top=True,
                name_hint=card_name,
                sleep=self._sleep,
            )
            try:
                if extraction.screen_state == states.LIMIT_PROMPT:
                    return self._stop(result, STOP_LIMIT_REACHED), None
                if extraction.screen_state != states.STANDOUT_PROFILE:
                    self._log(
                        f"Standouts #{card_index + 1}: extraction stopped "
                        f"(state={extraction.screen_state})"
                    )
                    return self._stop(result, STOP_UNKNOWN_SCREEN), None
                profile = extraction.profile
                label = profile.name or card_name or "(unnamed)"
                self._log(
                    f"Standouts #{card_index + 1} {label}: extraction="
                    f"{'complete' if extraction.complete else 'incomplete'} "
                    f"| scrolls={extraction.scrolls} "
                    f"| prompts={len(profile.prompts)} "
                    f"| vitals: {progress_mod.format_vitals(profile.vitals)} "
                    f"({self._elapsed(extraction_started):.2f}s)"
                )
                if not extraction.top_reached:
                    self._log(
                        f"Standouts #{card_index + 1} {label}: top not "
                        "confirmed; skipping rose candidate"
                    )
                else:
                    q_started = self._clock()
                    self._log(
                        f"Standouts #{card_index + 1} {label}: checking "
                        "Campania residence qualification…"
                    )
                    try:
                        qualification = self.qualifier.qualify(profile)
                    except Exception:
                        self._log(
                            f"Standouts #{card_index + 1} {label}: "
                            "qualification failed "
                            f"({self._elapsed(q_started):.2f}s); "
                            "skipping rose candidate"
                        )
                    else:
                        self._log(
                            f"Standouts #{card_index + 1} {label}: "
                            f"{'qualified' if qualification.qualified else 'not qualified'} "
                            f"| {_format_qualification_log(qualification)} "
                            f"({self._elapsed(q_started):.2f}s)"
                        )
                        if qualification.qualified:
                            hard = compatibility_mod.evaluate_hard_rule(
                                profile, sender=self.config.sender
                            )
                            if hard is not None:
                                self._log(
                                    f"Standouts #{card_index + 1} {label}: "
                                    "hard-rule incompatible | "
                                    f"{hard.reason}; skipping rose candidate"
                                )
                            elif not ranker_mod.build_candidates(profile):
                                self._log(
                                    f"Standouts #{card_index + 1} {label}: "
                                    "no eligible prompt cards; "
                                    "skipping rose candidate"
                                )
                            else:
                                candidates.append(
                                    StandoutCandidate(
                                        index=card_index,
                                        card_name=card_name,
                                        profile=profile,
                                        qualification=qualification,
                                    )
                                )
                                result.rose_candidates_eligible = len(
                                    candidates
                                )
            finally:
                cleanup_photo_captures(extraction.capture_dir)
            back_node = states.find_label(extraction.nodes, states.BACK_PATTERN)
            if back_node is None:
                back_node = states.find_label(
                    self.driver.dump(), states.BACK_PATTERN
                )
            if back_node is None:
                self._log(f"Standouts #{card_index + 1}: Back control not found")
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
            self.driver.tap(back_node)
            self._settle()
            state, nodes = self._wait_for_screen((states.STANDOUTS,))
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED), None
            if state != states.STANDOUTS:
                self._log(
                    f"Standouts #{card_index + 1}: did not return to carousel "
                    f"(state={state})"
                )
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
            card_index += 1
            if states.has_standout_end_marker(nodes):
                continue
            points = self._standout_swipe_points(nodes, forward=True)
            if points is None:
                self._log("Standouts: carousel container not found while advancing")
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
            self.driver.swipe(points[0], points[1], HORIZONTAL_SCROLL_DURATION_MS)
            self._settle()
            state, nodes = self._wait_for_screen((states.STANDOUTS,))
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED), None
            if state != states.STANDOUTS:
                self._log(f"Standouts: carousel navigation failed (state={state})")
                return self._stop(result, STOP_UNKNOWN_SCREEN), None

        if not states.has_standout_end_marker(nodes):
            for _ in range(max(DEFAULT_MAX_STANDOUTS, scan_limit)):
                points = self._standout_swipe_points(nodes, forward=True)
                if points is None:
                    break
                self.driver.swipe(
                    points[0], points[1], HORIZONTAL_SCROLL_DURATION_MS
                )
                self._settle()
                state, nodes = self._wait_for_screen((states.STANDOUTS,))
                if state == states.LIMIT_PROMPT:
                    return self._stop(result, STOP_LIMIT_REACHED), None
                if state != states.STANDOUTS:
                    return self._stop(result, STOP_UNKNOWN_SCREEN), None
                if states.has_standout_end_marker(nodes):
                    break

        if not candidates:
            result.rose_status = "no_candidates"
            result.rose_candidates_eligible = 0
            self._log(
                "Standouts: no qualified standout profiles; continuing with Discover"
            )
            return self._leave_standouts_to_discover(result, nodes)

        self._log(
            f"Standouts: choosing most compatible among {len(candidates)} "
            f"candidates with {self.config.compatibility.model}…"
        )
        selection_started = self._clock()
        try:
            selection = self.standout_selector.select(
                [candidate.profile for candidate in candidates],
                sender=self.config.sender,
            )
        except Exception as exc:
            failure = compatibility_mod.failure_kind(exc)
            result.rose_status = "selection_failed"
            self._log(
                "Standouts: selection failed "
                f"({compatibility_mod.format_failure_kinds([failure])}) "
                f"({self._elapsed(selection_started):.2f}s); skipping rose"
            )
            return self._leave_standouts_to_discover(result, nodes)
        candidate_ids = [
            f"c{index}" for index in range(1, len(candidates) + 1)
        ]
        try:
            chosen_position = candidate_ids.index(selection.selected_id)
        except ValueError:
            result.rose_status = "selection_failed"
            self._log(
                "Standouts: selection returned unknown candidate "
                f"{selection.selected_id!r}; skipping rose"
            )
            return self._leave_standouts_to_discover(result, nodes)
        selected = candidates[chosen_position]
        selected_label = selected.profile.name or selected.card_name or "(unnamed)"
        self._log(
            f"Standouts: selected {selection.selected_id} {selected_label} | "
            f"evidence={'; '.join(selection.evidence)} | "
            f"reason={selection.reason} "
            f"({self._elapsed(selection_started):.2f}s)"
        )

        # The model call can take a minute or more; re-read the live screen
        # instead of trusting the carousel/end-screen nodes captured before it.
        nodes = list(self.driver.dump())
        state = states.classify_screen(nodes, self.config.limit_markers)
        if state == states.LIMIT_PROMPT:
            return self._stop(result, STOP_LIMIT_REACHED), None
        if state != states.STANDOUTS:
            self._log(
                "Standouts: screen changed during compatibility selection "
                f"(state={state})"
            )
            return self._stop(result, STOP_UNKNOWN_SCREEN), None
        back_to_start = states.find_label(nodes, states.BACK_TO_START_PATTERN)
        if back_to_start is not None:
            self.driver.tap(back_to_start)
            self._settle()
            state, nodes = self._wait_for_screen((states.STANDOUTS,))
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED), None
            if state != states.STANDOUTS:
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
        else:
            if states.has_standout_end_marker(nodes):
                self._log(
                    "Standouts: Back to start control not found after selection"
                )
                return self._stop(result, STOP_STANDOUT_TARGET_NOT_FOUND), None
            # Hinge may return from the end screen to a card during the model
            # call. Walk backwards until the first card is visible again.
            if first_card_name and not self._same_standout_name(
                self._standout_card_name(nodes), first_card_name
            ):
                self._log(
                    "Standouts: returning to the first card by reverse swipes…"
                )
                reached_first = False
                for _ in range(
                    max(DEFAULT_MAX_STANDOUTS, scan_limit)
                ):
                    points = self._standout_swipe_points(nodes, forward=False)
                    if points is None:
                        break
                    self.driver.swipe(
                        points[0], points[1], HORIZONTAL_SCROLL_DURATION_MS
                    )
                    self._settle()
                    state, nodes = self._wait_for_screen((states.STANDOUTS,))
                    if state == states.LIMIT_PROMPT:
                        return self._stop(result, STOP_LIMIT_REACHED), None
                    if state != states.STANDOUTS:
                        self._log(
                            "Standouts: reverse navigation to the first card "
                            f"failed (state={state})"
                        )
                        return self._stop(result, STOP_UNKNOWN_SCREEN), None
                    if self._same_standout_name(
                        self._standout_card_name(nodes), first_card_name
                    ):
                        reached_first = True
                        break
                if not reached_first:
                    self._log(
                        "Standouts: could not return to the first card "
                        f"(expected {first_card_name!r}, got "
                        f"{self._standout_card_name(nodes)!r})"
                    )
                    return (
                        self._stop(result, STOP_STANDOUT_TARGET_NOT_FOUND),
                        None,
                    )
        if first_card_name and not self._same_standout_name(
            self._standout_card_name(nodes), first_card_name
        ):
            self._log(
                "Standouts: Back to start did not return to the first card "
                f"(expected {first_card_name!r}, got "
                f"{self._standout_card_name(nodes)!r})"
            )
            return self._stop(result, STOP_STANDOUT_TARGET_NOT_FOUND), None
        for _ in range(selected.index):
            points = self._standout_swipe_points(nodes, forward=True)
            if points is None:
                return self._stop(result, STOP_STANDOUT_TARGET_NOT_FOUND), None
            self.driver.swipe(points[0], points[1], HORIZONTAL_SCROLL_DURATION_MS)
            self._settle()
            state, nodes = self._wait_for_screen((states.STANDOUTS,))
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED), None
            if state != states.STANDOUTS:
                self._log(
                    f"Standouts: navigation to selected card failed "
                    f"(state={state})"
                )
                return self._stop(result, STOP_UNKNOWN_SCREEN), None
        if selected.card_name and not self._same_standout_name(
            self._standout_card_name(nodes), selected.card_name
        ):
            self._log(
                "Standouts: selected card not at expected position "
                f"(expected {selected.card_name!r}, got "
                f"{self._standout_card_name(nodes)!r})"
            )
            return self._stop(result, STOP_STANDOUT_TARGET_NOT_FOUND), None
        tap_node = self._standout_card_tap_node(nodes)
        if tap_node is None:
            return self._stop(result, STOP_STANDOUT_TARGET_NOT_FOUND), None
        self.driver.tap(tap_node)
        self._settle()
        state, profile_nodes = self._wait_for_screen((states.STANDOUT_PROFILE,))
        if state == states.LIMIT_PROMPT:
            return self._stop(result, STOP_LIMIT_REACHED), None
        if state != states.STANDOUT_PROFILE:
            self._log(
                f"Standouts: selected profile did not open (state={state})"
            )
            return self._stop(result, STOP_UNKNOWN_SCREEN), None
        extraction = extract_full_profile(
            self.driver,
            self.config,
            nodes=profile_nodes,
            capture_photos=True,
            ensure_top=True,
            name_hint=selected.card_name,
            sleep=self._sleep,
        )
        try:
            profile = extraction.profile
            rose_record = audit_log.build_rose_record(
                sequence=1,
                profile=profile,
                card_index=selected.index,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
            )
            rose_record.set_qualification(selected.qualification)
            rose_record.set_selection(selection, len(candidates))

            def stop_rose(reason: str) -> tuple[RunResult, None]:
                return self._stop(result, reason, rose_record=rose_record), None

            if extraction.screen_state == states.LIMIT_PROMPT:
                return stop_rose(STOP_LIMIT_REACHED)
            if extraction.screen_state != states.STANDOUT_PROFILE:
                return stop_rose(STOP_UNKNOWN_SCREEN)
            if not extraction.top_reached:
                return stop_rose(STOP_PROFILE_TOP_FAILED)
            if (
                selected.profile.name
                and profile.name
                and not self._same_standout_name(
                    selected.profile.name, profile.name
                )
            ):
                self._log(
                    "Standouts: reopened profile name mismatch "
                    f"(expected {selected.profile.name!r}, got {profile.name!r})"
                )
                return stop_rose(STOP_STANDOUT_TARGET_NOT_FOUND)
            profile_label = profile.name or selected.card_name or "(unnamed)"
            ranking_started = self._clock()
            self._log(
                f"Standout {profile_label}: ranking prompts with "
                f"{self.config.ranker_model}…"
            )
            try:
                ranked = rank_profile_selection(
                    profile,
                    selected.qualification,
                    self.ranker,
                    extraction.photo_screenshots,
                )
            except ranker_mod.RankingError:
                self._log(
                    f"Standout {profile_label}: ranking failed "
                    f"({self._elapsed(ranking_started):.2f}s)"
                )
                return stop_rose(STOP_RANKING_FAILED)
            if ranked is None:
                return stop_rose(STOP_RANKING_FAILED)
            chosen_prompt = ranked.prompt
            photo_description = (
                ranked.result.photo_description
                if chosen_prompt.kind == "photo"
                else ""
            )
            ranking_candidates = ranker_mod.build_candidates(
                profile, extraction.photo_screenshots
            )
            rose_record.set_ranking(ranked.result, ranking_candidates)
            rose_record.set_selected_prompt(chosen_prompt, photo_description)
            self._log(
                f"Standout {profile_label}: selected "
                f"{_format_selected_prompt(chosen_prompt, photo_description)} "
                f"| reason={ranked.result.reason} "
                f"({self._elapsed(ranking_started):.2f}s)"
            )
            opener_started = self._clock()
            self._log(
                f"Standout {profile_label}: generating opener with "
                f"{self.config.ranker_model}…"
            )
            try:
                opener_text = self.ranker.write_opener(
                    ranked.profile,
                    chosen_prompt,
                    photo_description=photo_description,
                    inspiration=self.config.openers,
                    sender=self.config.sender,
                    ranking_reason=ranked.result.reason,
                    photo_path=(
                        chosen_prompt.screenshot_path
                        if chosen_prompt.kind == "photo"
                        else ""
                    ),
                )
            except Exception:
                self._log(
                    f"Standout {profile_label}: opener generation failed "
                    f"({self._elapsed(opener_started):.2f}s)"
                )
                return stop_rose(STOP_OPENER_GENERATION_FAILED)
            rose_record.opener = opener_text
            self._log(
                f"Standout {profile_label}: opener "
                f"({self._elapsed(opener_started):.2f}s): {opener_text}"
            )
            rose_flow_started = self._clock()
            self._log(
                f"Standout {profile_label}: opening rose for "
                f"{chosen_prompt.like_label}…"
            )
            option_index = _choose_option_index(chosen_prompt, opener_text)
            if chosen_prompt.kind == "option" and option_index < len(
                chosen_prompt.options
            ):
                self._log(
                    f"Standout {profile_label}: selected option "
                    f"{option_index + 1}/{len(chosen_prompt.options)}: "
                    f"{chosen_prompt.options[option_index]}"
                )
            like_node, _, target_state = self._locate_like_target(
                chosen_prompt,
                extraction.nodes,
                option_index=option_index,
            )
            if like_node is None:
                self._log(
                    f"Standout {profile_label}: like target not found "
                    f"(state={target_state})"
                )
                if target_state == states.LIMIT_PROMPT:
                    return stop_rose(STOP_LIMIT_REACHED)
                return stop_rose(STOP_LIKE_TARGET_NOT_FOUND)
            self.driver.tap(like_node)
            self._settle()
            composer_started = self._clock()
            composer_state, composer_nodes = self._wait_for_composer(rose=True)
            if composer_state == states.LIMIT_PROMPT:
                return stop_rose(STOP_LIMIT_REACHED)
            if composer_state != states.STANDOUT_COMPOSER:
                self._log(
                    f"Standout {profile_label}: composer did not open "
                    f"(state={composer_state})"
                )
                reason = (
                    STOP_UNKNOWN_SCREEN
                    if composer_state == states.UNKNOWN_SCREEN
                    else STOP_LIKE_FLOW_FAILED
                )
                return stop_rose(reason)
            self._log(
                f"Standout {profile_label}: rose composer opened "
                f"({self._elapsed(composer_started):.2f}s)"
            )
            input_node = states.find_label(
                composer_nodes, states.COMPOSER_INPUT_PATTERNS
            )
            if input_node is None:
                self._log(
                    f"Standout {profile_label}: composer input not found"
                )
                return stop_rose(STOP_LIKE_FLOW_FAILED)
            self.driver.tap(input_node)
            self._settle()
            self._log(
                f"Standout {profile_label}: typing opener "
                f"({len(opener_text)} chars)…"
            )
            self.driver.type_text(opener_text)
            self._settle()
            after_type_nodes = self.driver.dump()
            after_type_state = states.classify_screen(
                after_type_nodes, self.config.limit_markers
            )
            if after_type_state == states.LIMIT_PROMPT:
                return stop_rose(STOP_LIMIT_REACHED)
            if after_type_state == states.UNKNOWN_SCREEN:
                return stop_rose(STOP_UNKNOWN_SCREEN)
            if after_type_state != states.STANDOUT_COMPOSER:
                self._log(
                    f"Standout {profile_label}: rose composer changed after "
                    f"typing (state={after_type_state})"
                )
                return stop_rose(STOP_LIKE_FLOW_FAILED)
            send_node = states.find_label(
                after_type_nodes, states.ROSE_SEND_PATTERNS
            )
            if send_node is None or not states.is_safe_tap_target(
                send_node, after_type_nodes
            ):
                composer_state, after_type_nodes = self._wait_for_composer(
                    rose=True
                )
                if composer_state == states.LIMIT_PROMPT:
                    return stop_rose(STOP_LIMIT_REACHED)
                if composer_state != states.STANDOUT_COMPOSER:
                    return stop_rose(STOP_LIKE_FLOW_FAILED)
                send_node = states.find_label(
                    after_type_nodes, states.ROSE_SEND_PATTERNS
                )
            if send_node is None:
                self._log(
                    f"Standout {profile_label}: rose send control not found"
                )
                return stop_rose(STOP_LIKE_FLOW_FAILED)
            send_started = self._clock()
            self._log(f"Standout {profile_label}: submitting rose…")
            before_key = profile.identity()
            self.driver.tap(send_node)
            self._settle()
            outcome, _, post_nodes = self._wait_for_standout_send_result(
                before_key
            )
            if outcome == "limit":
                return stop_rose(STOP_LIMIT_REACHED)
            if outcome == "confirmation":
                self._log(
                    f"Standout {profile_label}: unexpected confirmation sheet "
                    "after rose send"
                )
                return stop_rose(STOP_LIKE_FLOW_FAILED)
            if outcome != "sent":
                self._log(
                    f"Standout {profile_label}: rose send not confirmed "
                    f"(outcome={outcome}) "
                    f"({self._elapsed(send_started):.2f}s)"
                )
                return stop_rose(STOP_UNCONFIRMED_SEND)
            result.roses_sent += 1
            result.rose_status = "sent"
            self._write_rose(rose_record, "sent")
            self._log(
                f"Standout {profile_label}: rose sent and composer closed "
                f"(send {self._elapsed(send_started):.2f}s, total flow "
                f"{self._elapsed(rose_flow_started):.2f}s)"
            )
            forget = getattr(self.ranker, "forget", None)
            if callable(forget):
                try:
                    forget(
                        ranked.profile,
                        chosen_prompt,
                        screenshots=extraction.photo_screenshots,
                        photo_description=photo_description,
                        inspiration=self.config.openers,
                        sender=self.config.sender,
                        ranking_reason=ranked.result.reason,
                    )
                except Exception:
                    pass
            return self._leave_standouts_to_discover(result, post_nodes)
        finally:
            cleanup_photo_captures(extraction.capture_dir)
    def _restore_ime(self) -> None:
        restore = getattr(self.driver, "restore_ime", None)
        if not callable(restore):
            return
        try:
            restored = restore()
        except Exception:
            self._log("Warning: failed to restore previous keyboard IME")
            return
        if restored:
            self._log("Restored previous keyboard IME")

    def _skip_profile(
        self,
        result: RunResult,
        record: audit_log.ProfileAuditRecord,
        *,
        profile_number: int,
        profile_label: str,
        reason_text: str,
        extraction: ExtractionResult,
        top_nodes: Sequence[ui.Node],
        top_profile: profile_mod.Profile,
    ) -> tuple[RunResult | None, list[ui.Node] | None]:
        result.skipped += 1
        skip_node = states.find_label(extraction.nodes, states.SKIP_PATTERN)
        if skip_node is None:
            skip_node = states.find_label(top_nodes, states.SKIP_PATTERN)
        if skip_node is None:
            return self._stop(result, STOP_UNKNOWN_SCREEN, record), None
        skip_started = self._clock()
        self._log(
            f"Profile #{profile_number} {profile_label}: skipping "
            f"({reason_text})…"
        )
        before_key = top_profile.identity()
        self.driver.tap(skip_node)
        self._settle()
        outcome, last_state, next_nodes = self._wait_for_profile_change(
            before_key
        )
        if outcome == "timeout":
            self._log(
                f"Profile #{profile_number} {profile_label}: skip not "
                f"confirmed (state={last_state}) "
                f"({self._elapsed(skip_started):.2f}s)"
            )
            reason = (
                STOP_UNKNOWN_SCREEN
                if last_state == states.UNKNOWN_SCREEN
                else STOP_SKIP_UNCONFIRMED
            )
            return self._stop(result, reason, record), None
        self._log(
            f"Profile #{profile_number} {profile_label}: skip confirmed "
            f"({self._elapsed(skip_started):.2f}s)"
        )
        self._write_profile(record, "skipped")
        return None, next_nodes

    def run(self) -> RunResult:
        started = self._clock()
        max_likes_label = (
            "unlimited" if self.max_likes is None else self.max_likes
        )
        self._log(
            f"Live run started | max_likes={max_likes_label} "
            f"| qualifier={self.config.qualification.model} "
            f"| compatibility={self.config.compatibility.model} "
            f"| ranker={self.config.ranker_model}"
        )
        try:
            result = self._run()
        except Exception:
            self._log(f"Run aborted after {self._elapsed(started):.2f}s")
            raise
        else:
            counts = self._driver_counts()
            suffix = f" | actions: {counts}" if counts else ""
            self._log(
                f"Run finished in {self._elapsed(started):.2f}s | "
                f"profiles_seen={result.profiles_seen} "
                f"qualified={result.qualified} skipped={result.skipped} "
                f"likes_sent={result.likes_sent} "
                f"stop_reason={result.stop_reason}{suffix}"
            )
            return result
        finally:
            self._restore_ime()
            try:
                self.audit_writer.close()
            except Exception:
                pass

    def _run(self) -> RunResult:
        result = RunResult()
        pending_nodes: list[ui.Node] | None = None

        if self.config.prioritize_standout_rose:
            initial_nodes = list(self.driver.dump())
            initial_state = states.classify_screen(
                initial_nodes, self.config.limit_markers
            )
            if initial_state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED)
            if (
                self.max_likes is not None
                and result.likes_sent >= self.max_likes
            ):
                return self._stop(result, STOP_MAX_LIKES_REACHED)
            if initial_state != states.DISCOVER_PROFILE:
                return self._stop(result, STOP_UNKNOWN_SCREEN)
            stopped, returned_nodes = self._run_standout_rose(
                result, initial_nodes
            )
            if stopped is not None:
                return stopped
            pending_nodes = returned_nodes

        while True:
            nodes = pending_nodes if pending_nodes is not None else self.driver.dump()
            pending_nodes = None
            state = states.classify_screen(nodes, self.config.limit_markers)

            # Stop checks run before every action.
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED)
            if (
                self.max_likes is not None
                and result.likes_sent >= self.max_likes
            ):
                return self._stop(result, STOP_MAX_LIKES_REACHED)
            if state != states.DISCOVER_PROFILE:
                return self._stop(result, STOP_UNKNOWN_SCREEN)

            profile_number = result.profiles_seen + 1
            self._log(
                f"Profile #{profile_number}: extracting full profile "
                "(scroll-to-top + scroll scan)…"
            )
            extraction_started = self._clock()
            extraction = extract_full_profile(
                driver=self.driver,
                config=self.config,
                nodes=nodes,
                capture_photos=True,
                capture_profile_photo=True,
                ensure_top=True,
                sleep=self._sleep,
            )
            extraction_elapsed = self._elapsed(extraction_started)
            try:
                photo = self._save_profile_photo(extraction, profile_number)
                if extraction.screen_state != states.DISCOVER_PROFILE:
                    self._log(
                        f"Profile #{profile_number}: extraction stopped on "
                        f"screen={extraction.screen_state} | "
                        f"scrolls={extraction.scrolls} "
                        f"({extraction_elapsed:.2f}s)"
                    )
                    profile_record = audit_log.build_profile_record(
                        sequence=result.profiles_seen + 1,
                        profile=extraction.profile,
                        complete=extraction.complete,
                        scrolls=extraction.scrolls,
                        photo=photo,
                    )
                    if extraction.screen_state == states.LIMIT_PROMPT:
                        return self._stop(
                            result, STOP_LIMIT_REACHED, profile_record
                        )
                    return self._stop(
                        result, STOP_UNKNOWN_SCREEN, profile_record
                    )
                if not extraction.top_reached:
                    self._log(
                        f"Profile #{profile_number}: top not confirmed | "
                        f"scrolls={extraction.scrolls} "
                        f"({extraction_elapsed:.2f}s)"
                    )
                    profile_record = audit_log.build_profile_record(
                        sequence=result.profiles_seen + 1,
                        profile=extraction.profile,
                        complete=extraction.complete,
                        scrolls=extraction.scrolls,
                        photo=photo,
                    )
                    return self._stop(
                        result, STOP_PROFILE_TOP_FAILED, profile_record
                    )

                result.profiles_seen += 1
                profile = extraction.profile
                profile_label = profile.name or "(unnamed)"
                self._log(
                    f"Profile #{profile_number} {profile_label}: extraction="
                    f"{'complete' if extraction.complete else 'incomplete'} "
                    f"| scrolls={extraction.scrolls} "
                    f"| prompts={len(profile.prompts)} "
                    f"| vitals: {progress_mod.format_vitals(profile.vitals)} "
                    f"({extraction_elapsed:.2f}s)"
                )
                self._log(
                    f"Profile #{profile_number} prompts: "
                    f"{progress_mod.format_prompts(profile.prompts)}"
                )
                profile_record = audit_log.build_profile_record(
                    sequence=result.profiles_seen,
                    profile=profile,
                    complete=extraction.complete,
                    scrolls=extraction.scrolls,
                    photo=photo,
                )
                top_nodes = extraction.start_nodes or list(nodes)
                top_profile = states.extract_profile(top_nodes)
                qualification_started = self._clock()
                self._log(
                    f"Profile #{profile_number} {profile_label}: checking "
                    "Campania residence qualification…"
                )
                try:
                    qualification = self.qualifier.qualify(profile)
                except Exception:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: "
                        f"qualification failed "
                        f"({self._elapsed(qualification_started):.2f}s)"
                    )
                    return self._stop(
                        result, STOP_QUALIFICATION_FAILED, profile_record
                    )
                self._log(
                    f"Profile #{profile_number} {profile_label}: "
                    f"{'qualified' if qualification.qualified else 'not qualified'} "
                    f"| {_format_qualification_log(qualification)} "
                    f"({self._elapsed(qualification_started):.2f}s)"
                )
                profile_record.set_qualification(qualification)

                if not qualification.qualified:
                    stopped, pending_nodes = self._skip_profile(
                        result,
                        profile_record,
                        profile_number=profile_number,
                        profile_label=profile_label,
                        reason_text="not qualified",
                        extraction=extraction,
                        top_nodes=top_nodes,
                        top_profile=top_profile,
                    )
                    if stopped is not None:
                        return stopped
                    continue

                result.qualified += 1
                compatibility_started = self._clock()
                self._log(
                    f"Profile #{profile_number} {profile_label}: checking "
                    "profile compatibility…"
                )
                try:
                    compatibility = self.compatibility.evaluate(
                        profile, sender=self.config.sender
                    )
                except Exception as exc:
                    failure = compatibility_mod.failure_kind(exc)
                    result.compatibility_failures.append(failure)
                    self._log(
                        f"Profile #{profile_number} {profile_label}: "
                        f"compatibility failed "
                        f"({compatibility_mod.format_failure_kinds([failure])}) "
                        f"({self._elapsed(compatibility_started):.2f}s); "
                        "continuing to ranking and like"
                    )
                else:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: compatibility "
                        f"{compatibility.verdict} | "
                        f"{_format_compatibility_log(compatibility)} "
                        f"({self._elapsed(compatibility_started):.2f}s)"
                    )
                    profile_record.set_compatibility(compatibility)
                    if not compatibility_mod.verdict_allows_like(
                        compatibility.verdict
                    ):
                        stopped, pending_nodes = self._skip_profile(
                            result,
                            profile_record,
                            profile_number=profile_number,
                            profile_label=profile_label,
                            reason_text="compatibility rejected",
                            extraction=extraction,
                            top_nodes=top_nodes,
                            top_profile=top_profile,
                        )
                        if stopped is not None:
                            return stopped
                        continue

                ranking_started = self._clock()
                self._log(
                    f"Profile #{profile_number} {profile_label}: ranking prompts "
                    f"with {self.config.ranker_model}…"
                )
                try:
                    ranked = rank_profile_selection(
                        profile,
                        qualification,
                        self.ranker,
                        extraction.photo_screenshots,
                    )
                except ranker_mod.RankingError:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: ranking failed "
                        f"({self._elapsed(ranking_started):.2f}s)"
                    )
                    return self._stop(
                        result, STOP_RANKING_FAILED, profile_record
                    )
                if ranked is None:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: ranking "
                        f"returned no selection "
                        f"({self._elapsed(ranking_started):.2f}s)"
                    )
                    return self._stop(
                        result, STOP_RANKING_FAILED, profile_record
                    )
                selected_profile = ranked.profile
                chosen_prompt = ranked.prompt
                photo_description = (
                    ranked.result.photo_description
                    if chosen_prompt.kind == "photo"
                    else ""
                )
                candidates = ranker_mod.build_candidates(
                    profile, extraction.photo_screenshots
                )
                candidate_by_id = {candidate.id: candidate for candidate in candidates}
                order_text = " > ".join(
                    (
                        f"{cid}:[{candidate_by_id[cid].kind}] "
                        f"{candidate_by_id[cid].topic}"
                        if cid in candidate_by_id
                        else cid
                    )
                    for cid in ranked.result.order
                )
                self._log(
                    f"Profile #{profile_number} {profile_label}: selected "
                    f"{_format_selected_prompt(chosen_prompt, photo_description)} "
                    f"| reason={ranked.result.reason} "
                    f"({self._elapsed(ranking_started):.2f}s)"
                )
                if order_text:
                    self._log(
                        f"Profile #{profile_number} ranking order: {order_text}"
                    )
                profile_record.set_ranking(ranked.result, candidates)
                profile_record.set_selected_prompt(
                    chosen_prompt,
                    (
                        ranked.result.photo_description
                        if chosen_prompt.kind == "photo"
                        else ""
                    ),
                )
                opener_started = self._clock()
                self._log(
                    f"Profile #{profile_number} {profile_label}: generating opener "
                    f"with {self.config.ranker_model}…"
                )
                try:
                    opener_text = self.ranker.write_opener(
                        selected_profile,
                        chosen_prompt,
                        photo_description=(
                            ranked.result.photo_description
                            if chosen_prompt.kind == "photo"
                            else ""
                        ),
                        inspiration=self.config.openers,
                        sender=self.config.sender,
                        ranking_reason=ranked.result.reason,
                        photo_path=(
                            chosen_prompt.screenshot_path
                            if chosen_prompt.kind == "photo"
                            else ""
                        ),
                    )
                except Exception:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: opener "
                        f"generation failed "
                        f"({self._elapsed(opener_started):.2f}s)"
                    )
                    return self._stop(
                        result, STOP_OPENER_GENERATION_FAILED, profile_record
                    )
                self._log(
                    f"Profile #{profile_number} {profile_label}: opener "
                    f"({self._elapsed(opener_started):.2f}s): {opener_text}"
                )
                profile_record.opener = opener_text

                like_flow_started = self._clock()
                self._log(
                    f"Profile #{profile_number} {profile_label}: opening like for "
                    f"{chosen_prompt.like_label}…"
                )
                option_index = _choose_option_index(chosen_prompt, opener_text)
                if chosen_prompt.kind == "option" and option_index < len(
                    chosen_prompt.options
                ):
                    self._log(
                        f"Profile #{profile_number} {profile_label}: selected "
                        f"option {option_index + 1}/{len(chosen_prompt.options)}: "
                        f"{chosen_prompt.options[option_index]}"
                    )
                like_node, _, target_state = self._locate_like_target(
                    chosen_prompt,
                    extraction.nodes,
                    option_index=option_index,
                )
                if like_node is None:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: like target "
                        f"not found (state={target_state}) "
                        f"({self._elapsed(like_flow_started):.2f}s)"
                    )
                    if target_state == states.LIMIT_PROMPT:
                        return self._stop(
                            result, STOP_LIMIT_REACHED, profile_record
                        )
                    return self._stop(
                        result, STOP_LIKE_TARGET_NOT_FOUND, profile_record
                    )
                self.driver.tap(like_node)
                self._settle()

                composer_started = self._clock()
                composer_state, composer_nodes = self._wait_for_composer()
                if composer_state == states.LIMIT_PROMPT:
                    return self._stop(
                        result, STOP_LIMIT_REACHED, profile_record
                    )
                if composer_state != states.LIKE_COMPOSER:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: composer did "
                        f"not open (state={composer_state}) "
                        f"({self._elapsed(composer_started):.2f}s)"
                    )
                    reason = (
                        STOP_UNKNOWN_SCREEN
                        if composer_state == states.UNKNOWN_SCREEN
                        else STOP_LIKE_FLOW_FAILED
                    )
                    return self._stop(result, reason, profile_record)
                self._log(
                    f"Profile #{profile_number} {profile_label}: composer opened "
                    f"({self._elapsed(composer_started):.2f}s)"
                )

                input_node = states.find_label(
                    composer_nodes, states.COMPOSER_INPUT_PATTERNS
                )
                if input_node is None:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: composer "
                        "input field not found"
                    )
                    return self._stop(
                        result, STOP_LIKE_FLOW_FAILED, profile_record
                    )
                self.driver.tap(input_node)
                self._settle()
                self._log(
                    f"Profile #{profile_number} {profile_label}: typing opener "
                    f"({len(opener_text)} chars)…"
                )
                self.driver.type_text(opener_text)
                self._settle()

                after_type_nodes = self.driver.dump()
                after_type_state = states.classify_screen(
                    after_type_nodes, self.config.limit_markers
                )
                if after_type_state == states.LIMIT_PROMPT:
                    return self._stop(
                        result, STOP_LIMIT_REACHED, profile_record
                    )
                if after_type_state == states.UNKNOWN_SCREEN:
                    return self._stop(
                        result, STOP_UNKNOWN_SCREEN, profile_record
                    )
                if after_type_state != states.LIKE_COMPOSER:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: composer "
                        f"changed after typing (state={after_type_state})"
                    )
                    return self._stop(
                        result, STOP_LIKE_FLOW_FAILED, profile_record
                    )

                send_node = states.find_label(after_type_nodes, states.SEND_PATTERNS)
                if send_node is None:
                    self._log(
                        f"Profile #{profile_number} {profile_label}: send control "
                        "not found after typing"
                    )
                    return self._stop(
                        result, STOP_LIKE_FLOW_FAILED, profile_record
                    )

                send_started = self._clock()
                self._log(
                    f"Profile #{profile_number} {profile_label}: submitting like…"
                )
                before_key = top_profile.identity()
                self.driver.tap(send_node)
                self._settle()
                outcome, _, post_nodes = self._wait_for_send_result(before_key)
                if outcome == "confirmation":
                    self._log(
                        f"Profile #{profile_number} {profile_label}: send "
                        "confirmation upsell shown; confirming Send Like anyway…"
                    )
                    confirm_node = states.find_label(
                        post_nodes, states.CONFIRM_SEND_PATTERNS
                    )
                    if confirm_node is None:
                        return self._stop(
                            result, STOP_LIKE_FLOW_FAILED, profile_record
                        )
                    self.driver.tap(confirm_node)
                    self._settle()
                    outcome, post_state, post_nodes = self._wait_for_send_result(
                        before_key, accept_confirmation=False
                    )
                    if outcome == "timeout" and post_state == states.SEND_CONFIRMATION:
                        return self._stop(
                            result, STOP_LIKE_FLOW_FAILED, profile_record
                        )
                if outcome == "limit":
                    return self._stop(
                        result, STOP_LIMIT_REACHED, profile_record
                    )
                if outcome != "new_profile":
                    self._log(
                        f"Profile #{profile_number} {profile_label}: send not "
                        f"confirmed (outcome={outcome}) "
                        f"({self._elapsed(send_started):.2f}s)"
                    )
                    return self._stop(
                        result, STOP_UNCONFIRMED_SEND, profile_record
                    )

                result.likes_sent += 1
                self._log(
                    f"Profile #{profile_number} {profile_label}: like sent and "
                    f"new profile confirmed "
                    f"(send {self._elapsed(send_started):.2f}s, total flow "
                    f"{self._elapsed(like_flow_started):.2f}s)"
                )
                self._write_profile(profile_record, "sent")
                forget = getattr(self.ranker, "forget", None)
                if callable(forget):
                    try:
                        forget(
                            selected_profile,
                            chosen_prompt,
                            screenshots=extraction.photo_screenshots,
                            photo_description=photo_description,
                            inspiration=self.config.openers,
                            sender=self.config.sender,
                            ranking_reason=ranked.result.reason,
                        )
                    except Exception:
                        pass
                forget_compatibility = getattr(
                    self.compatibility, "forget", None
                )
                if callable(forget_compatibility):
                    try:
                        forget_compatibility(
                            profile, sender=self.config.sender
                        )
                    except Exception:
                        pass
                pending_nodes = post_nodes
            finally:
                cleanup_photo_captures(extraction.capture_dir)


def run(
    driver: Any,
    config: Config,
    *,
    max_likes: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    ranker: Any | None = None,
    qualifier: Any | None = None,
    compatibility: Any | None = None,
    standout_selector: Any | None = None,
    audit_writer: audit_log.AuditWriter | None = None,
    progress: progress_mod.ProgressLog | None = None,
) -> RunResult:
    return Runner(
        driver,
        config,
        max_likes=max_likes,
        sleep=sleep,
        clock=clock,
        ranker=ranker,
        qualifier=qualifier,
        compatibility=compatibility,
        standout_selector=standout_selector,
        audit_writer=audit_writer,
        progress=progress,
    ).run()
