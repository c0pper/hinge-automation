"""Read-only offline opener replay against stored profile audit records."""

from __future__ import annotations

import json
import random
import re
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote

from hinge_auto import db as db_mod
from hinge_auto import openers as openers_mod
from hinge_auto import profile as profile_mod
from hinge_auto import ranker as ranker_mod

DEFAULT_REPLAY_COUNT = 7
REVIEW_FILENAME = "review.md"
KEY_FILENAME = "key.json"
HOOK_COPY_THRESHOLD = 0.6


class ReplayError(RuntimeError):
    """Offline replay could not safely select, generate, or write results."""


@dataclass(frozen=True)
class ReplayProfile:
    """One complete confirmed-sent profile selected for offline replay."""

    run_id: str
    sequence: int
    profile_name: str
    profile: profile_mod.Profile
    selected_prompt: profile_mod.Prompt
    selected_prompt_payload: dict[str, Any]
    ranking_reason: str
    photo_description: str
    historical_opener: str


@dataclass(frozen=True)
class ReplayPair:
    """One blind historical-versus-challenger opener pair."""

    pair_number: int
    record: ReplayProfile
    challenger_opener: str
    historical_side: str
    challenger_side: str
    hook_overlap_score: float = 0.0
    hook_overlap_longest_run: int = 0
    hook_overlap_hook: str = ""
    hook_copy_flagged: bool = False


@dataclass(frozen=True)
class ReplayResult:
    """Outputs produced by one offline replay run."""

    requested_count: int
    selected_count: int
    shortfall: int
    output_dir: Path
    review_path: Path
    key_path: Path
    pairs: tuple[ReplayPair, ...]


def _normalize(text: Any) -> str:
    return " ".join(str(text or "").casefold().split())


def _run_start(row: Mapping[str, Any]) -> datetime:
    raw = row["start_time"] if "start_time" in row.keys() else None
    if isinstance(raw, str) and raw.strip():
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            pass
    parsed = db_mod.parse_run_id_start_time(str(row["run_id"]))
    return parsed if parsed is not None else datetime.min


def open_snapshot(path: str | Path) -> sqlite3.Connection:
    """Open a caller-supplied artifact snapshot with SQLite read-only mode."""
    db_path = Path(path).expanduser()
    if not db_path.is_file():
        raise ReplayError(f"artifact snapshot does not exist: {db_path}")
    uri_path = quote(str(db_path.resolve()), safe="/")
    try:
        conn = sqlite3.connect(f"file:{uri_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
    except sqlite3.Error as exc:
        raise ReplayError(f"cannot open artifact snapshot {db_path}: {exc}") from exc
    return conn


def _json_value(raw: Any, *, kind: type) -> Any:
    if raw is None:
        return None
    if isinstance(raw, kind):
        return raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except (ValueError, TypeError):
            return None
        return value if isinstance(value, kind) else None
    return None


def _parse_prompts(raw: Any) -> list[profile_mod.Prompt]:
    entries = _json_value(raw, kind=list)
    if not entries:
        return []
    prompts: list[profile_mod.Prompt] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        kind = entry.get("kind")
        topic = entry.get("topic")
        if not isinstance(kind, str) or not isinstance(topic, str):
            continue
        if kind.casefold() == "video":
            continue
        answer = entry.get("answer")
        if not isinstance(answer, str):
            answer = ""
        options_raw = entry.get("options")
        options = (
            tuple(option for option in options_raw if isinstance(option, str))
            if isinstance(options_raw, list)
            else ()
        )
        prompts.append(
            profile_mod.Prompt(
                kind=kind,
                topic=topic,
                answer=answer,
                options=options,
                screenshot_path="",
            )
        )
    return prompts


def _resolve_record(row: Mapping[str, Any]) -> ReplayProfile | None:
    if row["status"] != "sent":
        return None
    historical = row["opener"]
    if not isinstance(historical, str) or not historical.strip():
        return None
    selected_raw = _json_value(row["selected_prompt_json"], kind=dict)
    if not isinstance(selected_raw, dict):
        return None
    prompts = _parse_prompts(row["prompts_json"])
    if not prompts:
        return None
    selected_kind = selected_raw.get("kind")
    selected_topic = selected_raw.get("topic")
    if not isinstance(selected_kind, str) or not isinstance(selected_topic, str):
        return None
    match_index = -1
    for index, prompt in enumerate(prompts):
        if (
            _normalize(prompt.kind) == _normalize(selected_kind)
            and _normalize(prompt.topic) == _normalize(selected_topic)
        ):
            match_index = index
            break
    if match_index < 0:
        return None
    candidate = prompts[match_index]
    raw_answer = selected_raw.get("answer")
    answer = (
        raw_answer
        if isinstance(raw_answer, str) and raw_answer.strip()
        else candidate.answer
    )
    raw_options = selected_raw.get("options")
    selected_options = (
        tuple(option for option in raw_options if isinstance(option, str))
        if isinstance(raw_options, list)
        else ()
    )
    options = selected_options or candidate.options
    photo_description = ""
    if _normalize(selected_kind) == "photo":
        raw_description = selected_raw.get("photo_description")
        if isinstance(raw_description, str):
            photo_description = raw_description.strip()
    selected_prompt = replace(
        candidate,
        answer=answer,
        options=options,
        screenshot_path="",
    )
    prompts[match_index] = selected_prompt

    vitals_payload = _json_value(row["vitals_json"], kind=list) or []
    vitals: list[profile_mod.Vital] = []
    for item in vitals_payload:
        if not isinstance(item, dict):
            continue
        label = item.get("label")
        value = item.get("value")
        if isinstance(label, str) and isinstance(value, str):
            vitals.append(profile_mod.Vital(label=label, value=value))

    ranking = _json_value(row["ranking_json"], kind=dict)
    ranking_reason = ""
    if isinstance(ranking, dict) and isinstance(ranking.get("reason"), str):
        ranking_reason = ranking["reason"].strip()

    profile = profile_mod.Profile(
        name=str(row["profile_name"] or ""),
        prompts=tuple(prompts),
        vitals=tuple(vitals),
        selected_prompt=selected_prompt,
    ).with_selected_prompt(selected_prompt, photo_description)

    if _normalize(selected_prompt.kind) == "photo":
        selected_payload: dict[str, Any] = {
            "kind": selected_prompt.kind,
            "topic": selected_prompt.topic,
            "photo_description": photo_description,
        }
    else:
        selected_payload = {
            "kind": selected_prompt.kind,
            "topic": selected_prompt.topic,
            "answer": selected_prompt.answer,
            "options": list(selected_prompt.options),
        }
    return ReplayProfile(
        run_id=str(row["run_id"]),
        sequence=int(row["sequence"]),
        profile_name=str(row["profile_name"] or ""),
        profile=profile,
        selected_prompt=selected_prompt,
        selected_prompt_payload=selected_payload,
        ranking_reason=ranking_reason,
        photo_description=photo_description,
        historical_opener=historical.strip(),
    )


def select_replay_profiles(
    conn: sqlite3.Connection,
    count: int = DEFAULT_REPLAY_COUNT,
) -> list[ReplayProfile]:
    """Select the newest complete confirmed-sent records from a snapshot."""
    if count <= 0:
        return []
    try:
        rows = conn.execute(
            "SELECT p.run_id, p.sequence, p.profile_name, p.status, p.opener, "
            "p.prompts_json, p.selected_prompt_json, p.ranking_json, "
            "p.vitals_json, r.start_time "
            "FROM profiles p JOIN runs r ON r.run_id = p.run_id"
        ).fetchall()
    except sqlite3.Error as exc:
        raise ReplayError(f"cannot read profile records from snapshot: {exc}") from exc
    ordered = sorted(
        rows,
        key=lambda row: (
            _run_start(row),
            int(row["sequence"]),
            str(row["run_id"]),
        ),
        reverse=True,
    )
    selected: list[ReplayProfile] = []
    for row in ordered:
        if len(selected) >= count:
            break
        record = _resolve_record(row)
        if record is not None:
            selected.append(record)
    return selected


def _writer_for_config(config: Any) -> Any:
    return ranker_mod.ProfileRanker(
        ranker_mod.OpenCodeClient(),
        model=getattr(config, "ranker_model", ranker_mod.DEFAULT_MODEL),
        timeout_sec=getattr(
            config, "ranker_timeout_sec", ranker_mod.DEFAULT_TIMEOUT_SEC
        ),
    )


def generate_challenger(
    record: ReplayProfile,
    config: Any,
    writer: Any,
) -> str:
    """Generate and validate one fresh challenger opener without cache/device."""
    label = f"{record.run_id}#{record.sequence} ({record.profile_name})"
    try:
        raw = writer.write_opener(
            record.profile,
            record.selected_prompt,
            photo_description=record.photo_description,
            inspiration=config.openers,
            sender=config.sender,
            ranking_reason=record.ranking_reason,
        )
    except Exception as exc:
        raise ReplayError(
            f"challenger opener generation failed for {label}: {exc}"
        ) from exc
    try:
        return openers_mod.parse_opener_response(
            json.dumps({"opener": raw}, ensure_ascii=False)
        )
    except (openers_mod.InvalidOpenerResponse, TypeError, ValueError) as exc:
        raise ReplayError(
            f"challenger opener validation failed for {label}: {exc}"
        ) from exc


def _default_side_chooser() -> int:
    return random.SystemRandom().randrange(2)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", str(text).casefold())


def _longest_common_run(left: Sequence[str], right: Sequence[str]) -> int:
    if not left or not right:
        return 0
    previous = [0] * (len(right) + 1)
    best = 0
    for left_token in left:
        current = [0] * (len(right) + 1)
        for index, right_token in enumerate(right, start=1):
            if left_token == right_token:
                current[index] = previous[index - 1] + 1
                if current[index] > best:
                    best = current[index]
        previous = current
    return best


def measure_hook_overlap(
    opener: str, hooks: Sequence[str]
) -> dict[str, Any]:
    """Measure near-verbatim copying of a sender hook into an opener."""
    opener_tokens = _tokens(opener)
    best_score = 0.0
    best_run = 0
    best_index = 0
    best_hook = ""
    for index, hook in enumerate(hooks, start=1):
        hook_tokens = _tokens(hook)
        if not hook_tokens:
            continue
        run = _longest_common_run(hook_tokens, opener_tokens)
        score = run / len(hook_tokens)
        if score > best_score:
            best_score = score
            best_run = run
            best_index = index
            best_hook = hook
    return {
        "score": round(best_score, 3),
        "longest_run": best_run,
        "hook_index": best_index,
        "matched_hook": best_hook,
        "flagged": best_score >= HOOK_COPY_THRESHOLD,
    }


def build_replay_pairs(
    records: Sequence[ReplayProfile],
    config: Any,
    writer: Any,
    *,
    rng: Callable[[], int] | None = None,
) -> list[ReplayPair]:
    """Generate challengers and assign each pair to randomized neutral sides."""
    side_chooser = rng if rng is not None else _default_side_chooser
    sender = getattr(config, "sender", None)
    hooks = tuple(getattr(sender, "hooks", ()) or ())
    pairs: list[ReplayPair] = []
    for index, record in enumerate(records, start=1):
        challenger = generate_challenger(record, config, writer)
        overlap = measure_hook_overlap(challenger, hooks)
        if int(side_chooser()) == 0:
            historical_side, challenger_side = "A", "B"
        else:
            historical_side, challenger_side = "B", "A"
        pairs.append(
            ReplayPair(
                pair_number=index,
                record=record,
                challenger_opener=challenger,
                historical_side=historical_side,
                challenger_side=challenger_side,
                hook_overlap_score=overlap["score"],
                hook_overlap_longest_run=overlap["longest_run"],
                hook_overlap_hook=overlap["matched_hook"],
                hook_copy_flagged=overlap["flagged"],
            )
        )
    return pairs


def _format_prompt_detail(prompt: profile_mod.Prompt, photo_description: str) -> list[str]:
    lines = [f"- {prompt.kind}: {prompt.topic}"]
    if _normalize(prompt.kind) == "photo":
        lines.append(
            f"  photo description: {photo_description or '(none)'}"
        )
    elif prompt.options:
        lines.append("  options: " + " | ".join(prompt.options))
    elif prompt.answer:
        lines.append(f"  answer: {prompt.answer}")
    return lines


def render_review_sheet(pairs: Sequence[ReplayPair]) -> str:
    """Render the blind single-choice review sheet with no answer mapping."""
    lines = [
        "# Offline opener replay",
        "",
        "Manual single-choice review. Files contain personal data; do not share.",
        "",
    ]
    for pair in pairs:
        record = pair.record
        lines.extend(
            [
                f"## Pair {pair.pair_number}",
                "",
                f"Profile: {record.profile_name}",
                "",
                "Selected prompt:",
                *_format_prompt_detail(
                    record.selected_prompt, record.photo_description
                ),
                "",
                "Other profile prompts:",
            ]
        )
        others = [
            prompt
            for prompt in record.profile.prompts
            if prompt != record.selected_prompt
        ]
        if others:
            for prompt in others:
                lines.extend(_format_prompt_detail(prompt, ""))
        else:
            lines.append("- (none)")
        lines.extend(["", "Vitals:"])
        if record.profile.vitals:
            for vital in record.profile.vitals:
                lines.append(f"- {vital.label}: {vital.value}")
        else:
            lines.append("- (none)")
        opener_a = (
            record.historical_opener
            if pair.historical_side == "A"
            else pair.challenger_opener
        )
        opener_b = (
            record.historical_opener
            if pair.historical_side == "B"
            else pair.challenger_opener
        )
        lines.extend(
            [
                "",
                f"**A:** {opener_a}",
                "",
                f"**B:** {opener_b}",
                "",
                "Scelta (A/B):",
                "Nota:",
                "",
                "---",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def render_answer_key(
    pairs: Sequence[ReplayPair],
    *,
    generated_at: str,
    ranker_model: str = "",
) -> str:
    """Render the separate mapping key for the blind review pairs."""
    payload = {
        "generated_at": generated_at,
        "ranker_model": ranker_model,
        "summary": {
            "pairs": len(pairs),
            "hook_copy_threshold": HOOK_COPY_THRESHOLD,
            "hook_copy_flags": sum(
                1 for pair in pairs if pair.hook_copy_flagged
            ),
        },
        "pairs": [
            {
                "pair": pair.pair_number,
                "run_id": pair.record.run_id,
                "sequence": pair.record.sequence,
                "profile_name": pair.record.profile_name,
                "selected_prompt": pair.record.selected_prompt_payload,
                "historical_side": pair.historical_side,
                "challenger_side": pair.challenger_side,
                "historical_opener": pair.record.historical_opener,
                "challenger_opener": pair.challenger_opener,
                "hook_overlap_score": pair.hook_overlap_score,
                "hook_overlap_longest_run": pair.hook_overlap_longest_run,
                "hook_overlap_hook": pair.hook_overlap_hook,
                "hook_copy_flagged": pair.hook_copy_flagged,
            }
            for pair in pairs
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def resolve_output_dir(
    artifacts_dir: str | Path,
    output_dir: str | Path | None = None,
    *,
    timestamp: str | None = None,
) -> Path:
    """Resolve a replay output directory inside the configured artifacts tree."""
    root = Path(artifacts_dir).expanduser().resolve()
    if output_dir is None:
        stamp = timestamp or datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        return root / "opener-replay" / stamp
    if timestamp is not None and output_dir is not None:
        raise ReplayError("provide either output_dir or timestamp, not both")
    candidate = Path(output_dir).expanduser().resolve()
    if not candidate.is_relative_to(root):
        raise ReplayError(
            f"output directory must be inside artifacts directory {root}: "
            f"{candidate}"
        )
    return candidate


def write_replay_outputs(
    pairs: Sequence[ReplayPair],
    output_dir: Path,
    *,
    generated_at: str,
    ranker_model: str = "",
) -> tuple[Path, Path]:
    """Write review.md and key.json into the local output directory."""
    output_dir.mkdir(parents=True, exist_ok=True)
    review_path = output_dir / REVIEW_FILENAME
    key_path = output_dir / KEY_FILENAME
    review_path.write_text(render_review_sheet(pairs), encoding="utf-8")
    key_path.write_text(
        render_answer_key(
            pairs, generated_at=generated_at, ranker_model=ranker_model
        ),
        encoding="utf-8",
    )
    return review_path, key_path


def run_replay(
    snapshot_path: str | Path,
    config: Any,
    *,
    count: int = DEFAULT_REPLAY_COUNT,
    output_dir: str | Path | None = None,
    writer: Any | None = None,
    rng: Callable[[], int] | None = None,
    timestamp: str | None = None,
) -> ReplayResult:
    """Run offline replay for selected profiles and write blind review files."""
    if count < 1:
        raise ReplayError("replay count must be at least 1")
    conn = open_snapshot(snapshot_path)
    try:
        records = select_replay_profiles(conn, count=count)
    finally:
        conn.close()
    if not records:
        raise ReplayError(
            "no eligible confirmed-sent profiles with complete context found "
            "in snapshot"
        )
    active_writer = writer if writer is not None else _writer_for_config(config)
    pairs = build_replay_pairs(records, config, active_writer, rng=rng)
    resolved_output = resolve_output_dir(
        config.artifacts_dir, output_dir, timestamp=timestamp
    )
    generated_at = datetime.now().isoformat(timespec="seconds")
    review_path, key_path = write_replay_outputs(
        pairs,
        resolved_output,
        generated_at=generated_at,
        ranker_model=getattr(config, "ranker_model", ""),
    )
    return ReplayResult(
        requested_count=count,
        selected_count=len(records),
        shortfall=max(count - len(records), 0),
        output_dir=resolved_output,
        review_path=review_path,
        key_path=key_path,
        pairs=tuple(pairs),
    )
