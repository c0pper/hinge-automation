"""Run loop, configuration, stop conditions, dry run, and summary reporting."""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from hinge_auto import (
    profile as profile_mod,
    ranker as ranker_mod,
    signals,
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

STOP_LIMIT_REACHED = "limit_reached"
STOP_MAX_LIKES_REACHED = "max_likes_reached"
STOP_UNKNOWN_SCREEN = "unknown_screen"
STOP_OPENER_GENERATION_FAILED = "opener_generation_failed"
STOP_UNCONFIRMED_SEND = "unconfirmed_send"
STOP_SKIP_UNCONFIRMED = "skip_unconfirmed"
STOP_LIKE_FLOW_FAILED = "like_flow_failed"
STOP_RANKING_FAILED = "ranking_failed"
STOP_LIKE_TARGET_NOT_FOUND = "like_target_not_found"

DEFAULT_RANKER_MODEL = "opencode-go/deepseek-v4.1-flash"
DEFAULT_RANKER_TIMEOUT_SEC = 60.0

CLEAN_STOP_REASONS = frozenset({STOP_LIMIT_REACHED, STOP_MAX_LIKES_REACHED})


class ConfigError(ValueError):
    """The config file is missing or invalid."""


class PreflightError(RuntimeError):
    """The device/app is not in the expected state to start a run."""


@dataclass(frozen=True)
class Config:
    signals: dict[str, list[str]]
    openers: list[str]
    max_likes: int = 8
    settle_delay_sec: float = 0.5
    timeout_sec: float = 10.0
    poll_interval_sec: float = 0.5
    limit_markers: list[str] = field(default_factory=list)
    artifacts_dir: str = "artifacts"
    max_scrolls: int = 8
    ranker_model: str = DEFAULT_RANKER_MODEL
    ranker_timeout_sec: float = DEFAULT_RANKER_TIMEOUT_SEC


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


def config_from_dict(data: Any) -> Config:
    if not isinstance(data, dict):
        raise ConfigError("config must be a JSON object")

    signals_data = data.get("signals")
    if not isinstance(signals_data, dict) or not signals_data:
        raise ConfigError("config.signals must be a non-empty object of signal groups")
    signal_groups: dict[str, list[str]] = {}
    for group, values in signals_data.items():
        if not isinstance(group, str) or not isinstance(values, list):
            raise ConfigError(f"config.signals.{group} must be a list of strings")
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise ConfigError(f"config.signals.{group} must contain non-empty strings")
        signal_groups[group] = list(values)

    openers_data = data.get("openers")
    if (
        not isinstance(openers_data, list)
        or not openers_data
        or not all(isinstance(value, str) and value.strip() for value in openers_data)
    ):
        raise ConfigError(
            "config.openers must be a non-empty list of non-empty strings"
        )

    max_likes = data.get("max_likes")
    if isinstance(max_likes, bool) or not isinstance(max_likes, int) or max_likes < 0:
        raise ConfigError("config.max_likes must be a non-negative integer")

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

    ranker_model = data.get("ranker_model", DEFAULT_RANKER_MODEL)
    if not isinstance(ranker_model, str) or not ranker_model.strip():
        raise ConfigError("config.ranker_model must be a non-empty string")

    return Config(
        signals=signal_groups,
        openers=list(openers_data),
        max_likes=max_likes,
        settle_delay_sec=_require_number(data, "settle_delay_sec", 0.5),
        timeout_sec=_require_number(data, "timeout_sec", 10.0),
        poll_interval_sec=_require_number(data, "poll_interval_sec", 0.5),
        limit_markers=list(limit_markers),
        artifacts_dir=artifacts_dir.strip(),
        max_scrolls=max_scrolls,
        ranker_model=ranker_model.strip(),
        ranker_timeout_sec=_require_positive_number(
            data, "ranker_timeout_sec", DEFAULT_RANKER_TIMEOUT_SEC
        ),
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
    capture_dir: str | None = None
    photo_screenshots: dict[str, str] = field(default_factory=dict)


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


def extract_full_profile(
    driver: Any,
    config: Config,
    *,
    nodes: Sequence[ui.Node] | None = None,
    capture_photos: bool = False,
    sleep: Callable[[float], None] = time.sleep,
) -> ExtractionResult:
    """Scroll a Discover profile to the bottom using only safe swipe gestures."""
    current = list(nodes) if nodes is not None else list(driver.dump())
    state = states.classify_screen(current, config.limit_markers)
    if state != states.DISCOVER_PROFILE:
        return ExtractionResult(
            profile=profile_mod.Profile(incomplete=True),
            screen_state=state,
            complete=False,
            scrolls=0,
            nodes=current,
        )

    snapshots: list[list[ui.Node]] = [current]
    captured: dict[str, str] = {}
    heading_only: dict[str, str] = {}
    capture_dir: Path | None = None
    capture_counter = 0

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
    stitched = profile_mod.stitch_snapshots(
        [profile_mod.ordered_tokens(current)]
    )
    consecutive_empty = 0
    complete = False
    scrolls = 0
    final_state = states.DISCOVER_PROFILE

    while scrolls < config.max_scrolls:
        pre_state = states.classify_screen(current, config.limit_markers)
        if pre_state != states.DISCOVER_PROFILE:
            final_state = pre_state
            break
        driver.swipe(SCROLL_START, SCROLL_END, SCROLL_DURATION_MS)
        scrolls += 1
        if config.settle_delay_sec > 0:
            sleep(config.settle_delay_sec)
        next_nodes = list(driver.dump())
        next_state = states.classify_screen(next_nodes, config.limit_markers)
        if next_state != states.DISCOVER_PROFILE:
            final_state = next_state
            break
        current = next_nodes
        snapshots.append(current)
        maybe_capture(current)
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

    extracted = profile_mod.extract_profile_from_snapshots(
        snapshots, incomplete=not complete
    )
    extracted = profile_mod.attach_photo_screenshots(extracted, captured)
    return ExtractionResult(
        profile=extracted,
        screen_state=final_state,
        complete=complete,
        scrolls=scrolls,
        nodes=current,
        capture_dir=str(capture_dir) if capture_dir is not None else None,
        photo_screenshots=captured,
    )


def default_ranker(config: Config) -> Any:
    """Create the production ranker backed by the local OpenCode service."""
    return ranker_mod.ProfileRanker(
        ranker_mod.OpenCodeClient(),
        model=config.ranker_model,
        timeout_sec=config.ranker_timeout_sec,
    )


@dataclass(frozen=True)
class RankedSelection:
    result: ranker_mod.RankingResult
    profile: profile_mod.Profile
    prompt: profile_mod.Prompt


def rank_profile_selection(
    profile: profile_mod.Profile,
    matches: Sequence[str],
    active_ranker: Any,
    screenshots: Mapping[str, str] | None = None,
) -> RankedSelection | None:
    """Rank a qualified profile and resolve the selected prompt/fields."""
    result = ranker_mod.rank_if_qualified(
        profile, matches, active_ranker, screenshots=screenshots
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


@dataclass
class DryRunReport:
    profile_name: str = ""
    qualified: bool = False
    matched_signals: list[str] = field(default_factory=list)
    opener: str | None = None
    screen_state: str = states.UNKNOWN_SCREEN
    complete: bool = True
    scrolls: int = 0
    stop_reason: str | None = None
    selected_prompt_kind: str = ""
    selected_prompt_topic: str = ""

    def format(self) -> str:
        lines = ["Dry run (no device input)"]
        if self.screen_state != states.DISCOVER_PROFILE:
            lines.append(f"Screen: {self.screen_state}")
            return "\n".join(lines)
        lines.append(f"Profile: {self.profile_name or '(unknown)'}")
        lines.append(f"Qualified: {'yes' if self.qualified else 'no'}")
        signals_text = ", ".join(self.matched_signals) if self.matched_signals else "(none)"
        lines.append(f"Matched signals: {signals_text}")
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
    matched_signals: list[str] = field(default_factory=list)
    prompts: tuple[profile_mod.Prompt, ...] = ()
    vitals: tuple[profile_mod.Vital, ...] = ()
    complete: bool = True
    scrolls: int = 0
    capture_dir: str | None = None

    def format(self) -> str:
        lines = ["Profile inspection (read-only)"]
        if self.screen_state != states.DISCOVER_PROFILE:
            lines.append(f"Screen: {self.screen_state}")
            return "\n".join(lines)
        lines.append(f"Profile: {self.profile_name or '(unknown)'}")
        lines.append(f"Qualified: {'yes' if self.qualified else 'no'}")
        signals_text = (
            ", ".join(self.matched_signals) if self.matched_signals else "(none)"
        )
        lines.append(f"Matched signals: {signals_text}")
        lines.append(f"Extraction: {'complete' if self.complete else 'incomplete'} ({self.scrolls} scrolls)")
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
) -> DryRunReport:
    """Extract the full profile read-only, rank qualified profiles, and report."""
    active_ranker = ranker if ranker is not None else default_ranker(config)
    extraction = extract_full_profile(
        driver, config, nodes=nodes, capture_photos=True
    )
    try:
        if extraction.screen_state != states.DISCOVER_PROFILE:
            return DryRunReport(
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
            )
        profile = extraction.profile
        matches = signals.match_signals(profile.visible_text, config.signals)
        if not matches:
            return DryRunReport(
                profile_name=profile.name,
                qualified=False,
                matched_signals=[],
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
            )
        try:
            ranked = rank_profile_selection(
                profile,
                matches,
                active_ranker,
                extraction.photo_screenshots,
            )
        except ranker_mod.RankingError:
            return DryRunReport(
                profile_name=profile.name,
                qualified=True,
                matched_signals=matches,
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
                stop_reason=STOP_RANKING_FAILED,
            )
        if ranked is None:  # pragma: no cover - matches non-empty reaches ranking
            return DryRunReport(
                profile_name=profile.name,
                qualified=False,
                matched_signals=[],
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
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
            )
        except Exception:
            return DryRunReport(
                profile_name=profile.name,
                qualified=True,
                matched_signals=matches,
                opener=None,
                screen_state=extraction.screen_state,
                complete=extraction.complete,
                scrolls=extraction.scrolls,
                stop_reason=STOP_OPENER_GENERATION_FAILED,
                selected_prompt_kind=ranked.prompt.kind,
                selected_prompt_topic=ranked.prompt.topic,
            )
        return DryRunReport(
            profile_name=profile.name,
            qualified=True,
            matched_signals=matches,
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
) -> InspectReport:
    """Read-only scroll extraction with prompt/vitals/screenshot reporting."""
    extraction = extract_full_profile(
        driver, config, nodes=nodes, capture_photos=True
    )
    if extraction.screen_state != states.DISCOVER_PROFILE:
        return InspectReport(
            screen_state=extraction.screen_state,
            complete=extraction.complete,
            scrolls=extraction.scrolls,
            capture_dir=extraction.capture_dir,
        )
    profile = extraction.profile
    matches = signals.match_signals(profile.visible_text, config.signals)
    return InspectReport(
        screen_state=extraction.screen_state,
        profile_name=profile.name,
        qualified=bool(matches),
        matched_signals=matches,
        prompts=profile.prompts,
        vitals=profile.vitals,
        complete=extraction.complete,
        scrolls=extraction.scrolls,
        capture_dir=extraction.capture_dir,
    )


@dataclass
class RunResult:
    profiles_seen: int = 0
    qualified: int = 0
    skipped: int = 0
    likes_sent: int = 0
    stop_reason: str = ""
    screenshot_path: str | None = None

    def format_summary(self) -> str:
        lines = [
            "Summary",
            f"Profiles seen: {self.profiles_seen}",
            f"Qualified: {self.qualified}",
            f"Skipped: {self.skipped}",
            f"Likes sent: {self.likes_sent}",
            f"Stop reason: {self.stop_reason}",
            f"Screenshot: {self.screenshot_path or '(none)'}",
        ]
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
    ) -> None:
        self.driver = driver
        self.config = config
        self.max_likes = config.max_likes if max_likes is None else max_likes
        if self.max_likes < 0:
            raise ValueError("max_likes must be >= 0")
        self._sleep = sleep
        self._clock = clock
        self.ranker = ranker if ranker is not None else default_ranker(config)

    def _settle(self) -> None:
        if self.config.settle_delay_sec > 0:
            self._sleep(self.config.settle_delay_sec)

    def _screenshot_path(self, reason: str) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        return Path(self.config.artifacts_dir) / f"stop-{reason}-{stamp}.png"

    def _stop(self, result: RunResult, reason: str) -> RunResult:
        result.stop_reason = reason
        path = self._screenshot_path(reason)
        self.driver.screenshot(path)
        result.screenshot_path = str(path)
        return result

    def _wait_for_screen(
        self, accepted: set[str]
    ) -> tuple[str, list[ui.Node]]:
        deadline = self._clock() + self.config.timeout_sec
        while True:
            nodes = self.driver.dump()
            state = states.classify_screen(nodes, self.config.limit_markers)
            if state in accepted or state == states.LIMIT_PROMPT:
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

    def _locate_like_target(
        self, prompt: profile_mod.Prompt, start_nodes: Sequence[ui.Node]
    ) -> tuple[ui.Node | None, list[ui.Node], str]:
        """Locate the chosen card's own Like control, scrolling if needed."""
        current = list(start_nodes)
        control = states.find_card_like_control(current, prompt)
        if control is not None:
            return control, current, states.DISCOVER_PROFILE

        def signature(nodes: Sequence[ui.Node]) -> list[str]:
            return [
                token.label
                for token in profile_mod.extract_stable_tokens(nodes)
            ]

        previous = signature(current)
        # Scroll back to the top of the profile first.
        for _ in range(self.config.max_scrolls):
            state = states.classify_screen(current, self.config.limit_markers)
            if state != states.DISCOVER_PROFILE:
                return None, current, state
            self.driver.swipe(
                SCROLL_TOP_START, SCROLL_TOP_END, SCROLL_DURATION_MS
            )
            self._settle()
            current = list(self.driver.dump())
            state = states.classify_screen(current, self.config.limit_markers)
            if state != states.DISCOVER_PROFILE:
                return None, current, state
            control = states.find_card_like_control(current, prompt)
            if control is not None:
                return control, current, states.DISCOVER_PROFILE
            next_signature = signature(current)
            if next_signature == previous:
                break
            previous = next_signature

        # Then scan downward until the selected card and its control appear.
        empty_scrolls = 0
        previous = signature(current)
        for _ in range(self.config.max_scrolls):
            state = states.classify_screen(current, self.config.limit_markers)
            if state != states.DISCOVER_PROFILE:
                return None, current, state
            self.driver.swipe(SCROLL_START, SCROLL_END, SCROLL_DURATION_MS)
            self._settle()
            current = list(self.driver.dump())
            state = states.classify_screen(current, self.config.limit_markers)
            if state != states.DISCOVER_PROFILE:
                return None, current, state
            control = states.find_card_like_control(current, prompt)
            if control is not None:
                return control, current, states.DISCOVER_PROFILE
            next_signature = signature(current)
            if next_signature == previous:
                empty_scrolls += 1
            else:
                empty_scrolls = 0
                previous = next_signature
            if empty_scrolls >= 2:
                break
        return None, current, states.DISCOVER_PROFILE

    def run(self) -> RunResult:
        result = RunResult()
        pending_nodes: list[ui.Node] | None = None

        while True:
            nodes = pending_nodes if pending_nodes is not None else self.driver.dump()
            pending_nodes = None
            state = states.classify_screen(nodes, self.config.limit_markers)

            # Stop checks run before every action.
            if state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED)
            if result.likes_sent >= self.max_likes:
                return self._stop(result, STOP_MAX_LIKES_REACHED)
            if state != states.DISCOVER_PROFILE:
                return self._stop(result, STOP_UNKNOWN_SCREEN)

            extraction = extract_full_profile(
                driver=self.driver,
                config=self.config,
                nodes=nodes,
                capture_photos=True,
                sleep=self._sleep,
            )
            try:
                if extraction.screen_state != states.DISCOVER_PROFILE:
                    if extraction.screen_state == states.LIMIT_PROMPT:
                        return self._stop(result, STOP_LIMIT_REACHED)
                    return self._stop(result, STOP_UNKNOWN_SCREEN)

                result.profiles_seen += 1
                profile = extraction.profile
                top_profile = states.extract_profile(nodes)
                matches = signals.match_signals(
                    profile.visible_text, self.config.signals
                )

                if not matches:
                    result.skipped += 1
                    skip_node = states.find_label(
                        extraction.nodes, states.SKIP_PATTERN
                    )
                    if skip_node is None:
                        skip_node = states.find_label(
                            nodes, states.SKIP_PATTERN
                        )
                    if skip_node is None:
                        return self._stop(result, STOP_UNKNOWN_SCREEN)
                    before_key = top_profile.identity()
                    self.driver.tap(skip_node)
                    self._settle()
                    outcome, last_state, next_nodes = self._wait_for_profile_change(
                        before_key
                    )
                    if outcome == "timeout":
                        reason = (
                            STOP_UNKNOWN_SCREEN
                            if last_state == states.UNKNOWN_SCREEN
                            else STOP_SKIP_UNCONFIRMED
                        )
                        return self._stop(result, reason)
                    pending_nodes = next_nodes
                    continue

                result.qualified += 1
                try:
                    ranked = rank_profile_selection(
                        profile,
                        matches,
                        self.ranker,
                        extraction.photo_screenshots,
                    )
                except ranker_mod.RankingError:
                    return self._stop(result, STOP_RANKING_FAILED)
                if ranked is None:
                    return self._stop(result, STOP_RANKING_FAILED)
                selected_profile = ranked.profile
                chosen_prompt = ranked.prompt
            finally:
                cleanup_photo_captures(extraction.capture_dir)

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
                )
            except Exception:
                return self._stop(result, STOP_OPENER_GENERATION_FAILED)

            like_node, _, target_state = self._locate_like_target(
                chosen_prompt, extraction.nodes
            )
            if like_node is None:
                if target_state == states.LIMIT_PROMPT:
                    return self._stop(result, STOP_LIMIT_REACHED)
                return self._stop(result, STOP_LIKE_TARGET_NOT_FOUND)
            self.driver.tap(like_node)
            self._settle()

            composer_state, composer_nodes = self._wait_for_screen(
                {states.LIKE_COMPOSER}
            )
            if composer_state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED)
            if composer_state != states.LIKE_COMPOSER:
                reason = (
                    STOP_UNKNOWN_SCREEN
                    if composer_state == states.UNKNOWN_SCREEN
                    else STOP_LIKE_FLOW_FAILED
                )
                return self._stop(result, reason)

            input_node = states.find_label(
                composer_nodes, states.COMPOSER_INPUT_PATTERNS
            )
            if input_node is None:
                return self._stop(result, STOP_LIKE_FLOW_FAILED)
            self.driver.tap(input_node)
            self._settle()
            self.driver.type_text(opener_text)
            self._settle()

            after_type_nodes = self.driver.dump()
            after_type_state = states.classify_screen(
                after_type_nodes, self.config.limit_markers
            )
            if after_type_state == states.LIMIT_PROMPT:
                return self._stop(result, STOP_LIMIT_REACHED)
            if after_type_state == states.UNKNOWN_SCREEN:
                return self._stop(result, STOP_UNKNOWN_SCREEN)
            if after_type_state != states.LIKE_COMPOSER:
                return self._stop(result, STOP_LIKE_FLOW_FAILED)

            send_node = states.find_label(after_type_nodes, states.SEND_PATTERNS)
            if send_node is None:
                return self._stop(result, STOP_LIKE_FLOW_FAILED)

            before_key = top_profile.identity()
            self.driver.tap(send_node)
            self._settle()
            outcome, _, post_nodes = self._wait_for_send_result(before_key)
            if outcome == "confirmation":
                confirm_node = states.find_label(
                    post_nodes, states.CONFIRM_SEND_PATTERNS
                )
                if confirm_node is None:
                    return self._stop(result, STOP_LIKE_FLOW_FAILED)
                self.driver.tap(confirm_node)
                self._settle()
                outcome, post_state, post_nodes = self._wait_for_send_result(
                    before_key, accept_confirmation=False
                )
                if outcome == "timeout" and post_state == states.SEND_CONFIRMATION:
                    return self._stop(result, STOP_LIKE_FLOW_FAILED)
            if outcome == "limit":
                return self._stop(result, STOP_LIMIT_REACHED)
            if outcome != "new_profile":
                return self._stop(result, STOP_UNCONFIRMED_SEND)

            result.likes_sent += 1
            pending_nodes = post_nodes


def run(
    driver: Any,
    config: Config,
    *,
    max_likes: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    ranker: Any | None = None,
) -> RunResult:
    return Runner(
        driver,
        config,
        max_likes=max_likes,
        sleep=sleep,
        clock=clock,
        ranker=ranker,
    ).run()
