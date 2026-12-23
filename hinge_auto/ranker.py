"""Prompt ranking through the local OpenCode service with strict validation."""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

from hinge_auto import openers
from hinge_auto import profile as profile_mod

DEFAULT_MODEL = "opencode-go/deepseek-v4.1-flash"
DEFAULT_TIMEOUT_SEC = 60.0
ELIGIBLE_KINDS = ("text", "option", "photo")


class RankingError(RuntimeError):
    """Base class for fail-closed ranking failures."""


class RankerUnavailable(RankingError):
    """The local OpenCode service could not be invoked."""


class RankerTimeout(RankingError):
    """The local OpenCode ranking call timed out."""


class InvalidRankingResult(RankingError):
    """The ranker response was malformed or selected an invalid candidate."""


@dataclass(frozen=True)
class Candidate:
    """One eligible prompt card sent to the ranker."""

    id: str
    kind: str
    topic: str
    answer: str = ""
    options: tuple[str, ...] = ()
    photo_path: str = ""
    prompt_index: int = 0

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "topic": self.topic,
        }
        if self.answer:
            data["answer"] = self.answer
        if self.options:
            data["options"] = list(self.options)
        if self.kind == "photo":
            data["photo_attached"] = bool(self.photo_path)
        return data


@dataclass(frozen=True)
class RankingResult:
    """Validated ranker selection."""

    selected_id: str
    order: tuple[str, ...]
    reason: str
    photo_description: str = ""


class CompletionClient(Protocol):
    """Injectable transport used to request one model completion."""

    def complete(
        self,
        prompt: str,
        *,
        images: Sequence[str] = (),
        model: str = DEFAULT_MODEL,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    ) -> str:  # pragma: no cover - protocol declaration
        ...


def build_candidates(
    profile: profile_mod.Profile,
    screenshots: Mapping[str, str] | None = None,
) -> list[Candidate]:
    """Build eligible text/option/photo candidates, excluding videos."""
    normalized_screenshots = {
        " ".join(key.casefold().split()): value
        for key, value in (screenshots or {}).items()
    }
    candidates: list[Candidate] = []
    for index, prompt in enumerate(profile.prompts):
        if prompt.kind not in ELIGIBLE_KINDS:
            continue
        if not prompt.topic.strip():
            continue
        photo_path = prompt.screenshot_path
        if prompt.kind == "photo" and not photo_path:
            key = " ".join(prompt.topic.casefold().split())
            photo_path = normalized_screenshots.get(key, "")
        candidates.append(
            Candidate(
                id=f"p{index + 1}",
                kind=prompt.kind,
                topic=prompt.topic,
                answer=prompt.answer,
                options=prompt.options,
                photo_path=photo_path,
                prompt_index=index,
            )
        )
    return candidates


def _compact_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False)


def build_ranking_prompt(
    profile: profile_mod.Profile, candidates: Sequence[Candidate]
) -> str:
    """Build the structured prompt sent to the ranker."""
    candidate_payload = [candidate.to_dict() for candidate in candidates]
    profile_payload = {
        "name": profile.name,
        "vitals": [
            {"label": vital.label, "value": vital.value}
            for vital in profile.vitals
        ],
        "candidates": candidate_payload,
    }
    ids = [candidate.id for candidate in candidates]
    return (
        "You are selecting the most interesting prompt on a dating profile so "
        "the user can write a relevant opening comment in Italian.\n"
        "Only use the provided candidate list. Video cards are excluded and "
        "must not be chosen. Photo-prompt screenshots are attached separately; "
        "each photo candidate has kind \"photo\" and photo_attached=true when "
        "an image is attached.\n"
        "Choose exactly one eligible candidate and rank all candidates from "
        "most to least interesting for an opener.\n"
        "Respond with strict JSON only, no markdown fences and no extra text, "
        "using this exact object shape:\n"
        '{"order": ["<all candidate ids, best first>"], '
        '"selected": "<candidate id, must equal order[0]>", '
        '"reason": "<short non-empty reason>", '
        '"photo_description": "<optional short Italian description of the '
        'selected photo prompt\'s image>"}\n'
        "The order array must contain every candidate id exactly once without "
        "duplicates. Include photo_description only when the selected "
        "candidate is a photo prompt.\n"
        "Profile data:\n"
        f"{_compact_json(profile_payload)}"
    )


def _validate_candidate_ids(candidate_ids: Sequence[str]) -> list[str]:
    ids = [str(candidate_id) for candidate_id in candidate_ids]
    if not ids:
        raise InvalidRankingResult("no eligible candidates to rank")
    if len(set(ids)) != len(ids):
        raise InvalidRankingResult("candidate ids are not unique")
    return ids


def parse_ranking_result(
    raw: str, candidate_ids: Sequence[str]
) -> RankingResult:
    """Strictly validate a raw JSON ranking response."""
    ids = _validate_candidate_ids(candidate_ids)
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidRankingResult("ranking response was empty")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InvalidRankingResult(
            f"ranking response was not valid JSON: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise InvalidRankingResult("ranking response must be a JSON object")

    order = data.get("order")
    if not isinstance(order, list) or not order:
        raise InvalidRankingResult(
            "ranking result must include a non-empty order list"
        )
    if not all(isinstance(item, str) and item.strip() for item in order):
        raise InvalidRankingResult(
            "ranking result order must contain candidate id strings"
        )
    if len(set(order)) != len(order):
        raise InvalidRankingResult(
            "ranking result order contains duplicate candidate ids"
        )
    unknown = [item for item in order if item not in ids]
    if unknown:
        raise InvalidRankingResult(
            f"ranking result contains unknown candidate ids: {', '.join(unknown)}"
        )
    missing = [item for item in ids if item not in order]
    if missing:
        raise InvalidRankingResult(
            "ranking result order is missing candidate ids: "
            + ", ".join(missing)
        )

    selected = data.get("selected")
    if not isinstance(selected, str) or not selected.strip():
        raise InvalidRankingResult(
            "ranking result must include a selected candidate id"
        )
    selected = selected.strip()
    if selected not in ids:
        raise InvalidRankingResult(
            f"ranking result selected unknown candidate id: {selected}"
        )
    if selected != order[0]:
        raise InvalidRankingResult(
            "ranking result is ambiguous: selected id does not match order[0]"
        )

    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRankingResult(
            "ranking result must include a non-empty reason"
        )

    photo_description = ""
    if "photo_description" in data and data["photo_description"] is not None:
        raw_description = data["photo_description"]
        if not isinstance(raw_description, str):
            raise InvalidRankingResult(
                "ranking result photo_description must be a string"
            )
        photo_description = raw_description.strip()
        if not photo_description:
            photo_description = ""

    return RankingResult(
        selected_id=selected,
        order=tuple(order),
        reason=reason.strip(),
        photo_description=photo_description,
    )


def _is_qualified(qualification: Any) -> bool:
    if isinstance(qualification, bool):
        return qualification
    qualified = getattr(qualification, "qualified", None)
    if qualified is not None:
        return bool(qualified)
    return bool(qualification)


def rank_if_qualified(
    profile: profile_mod.Profile,
    qualification: Any,
    ranker: Any,
    *,
    screenshots: Mapping[str, str] | None = None,
) -> RankingResult | None:
    """Invoke ranking only for profiles that passed location qualification."""
    if not _is_qualified(qualification):
        return None
    if ranker is None:
        raise RankerUnavailable("no ranker configured")
    return ranker.rank(profile, screenshots=screenshots)


def _parse_model_ref(model: str) -> dict[str, str]:
    base, _, variant = str(model).partition("#")
    provider, separator, model_id = base.partition("/")
    if not separator or not provider.strip() or not model_id.strip():
        raise RankerUnavailable(
            f"invalid ranker model identifier (expected provider/model): {model!r}"
        )
    ref = {"providerID": provider.strip(), "id": model_id.strip()}
    if variant.strip():
        ref["variant"] = variant.strip()
    return ref


def _extract_assistant_text(messages: Any) -> str:
    data = messages.get("data") if isinstance(messages, dict) else None
    if not isinstance(data, list):
        raise InvalidRankingResult(
            "OpenCode message response did not contain a data list"
        )
    for message in data:
        if not isinstance(message, dict) or message.get("type") != "assistant":
            continue
        if message.get("finish") == "error" or message.get("error"):
            raise RankerUnavailable("OpenCode ranking message reported an error")
        content = message.get("content")
        if not isinstance(content, list):
            continue
        texts = [
            part["text"]
            for part in content
            if isinstance(part, dict)
            and part.get("type") == "text"
            and isinstance(part.get("text"), str)
        ]
        text = "\n".join(text for text in texts if text.strip())
        if text:
            return text
    raise InvalidRankingResult("OpenCode ranking returned no assistant text")


class OpenCodeClient:
    """Invoke the local OpenCode service CLI with an archived, tool-denied session."""

    def __init__(
        self,
        *,
        opencode_bin: str = "opencode",
        runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        self.opencode_bin = opencode_bin
        self._run = runner or subprocess.run

    def _api(
        self,
        method: str,
        path: str,
        *,
        data: Mapping[str, Any] | None = None,
        params: Mapping[str, str] | None = None,
        timeout: float,
    ) -> Any:
        args = [self.opencode_bin, "api", method, path]
        if data is not None:
            args.extend(["--data", json.dumps(data, ensure_ascii=False)])
        for key, value in (params or {}).items():
            args.extend(["--param", f"{key}={value}"])
        try:
            result = self._run(
                args, capture_output=True, text=True, timeout=timeout
            )
        except subprocess.TimeoutExpired as exc:
            raise RankerTimeout(
                f"OpenCode API call timed out: {method} {path}"
            ) from exc
        except OSError as exc:
            raise RankerUnavailable(
                f"OpenCode service unavailable: {exc}"
            ) from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise RankerUnavailable(
                f"OpenCode API {method} {path} failed: {detail or 'unknown error'}"
            )
        output = result.stdout or ""
        if not output.strip():
            return {}
        try:
            return json.loads(output)
        except json.JSONDecodeError as exc:
            raise RankerUnavailable(
                f"OpenCode API {method} {path} returned invalid JSON: {exc}"
            ) from exc

    def complete(
        self,
        prompt: str,
        *,
        images: Sequence[str] = (),
        model: str = DEFAULT_MODEL,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    ) -> str:
        deadline = time.monotonic() + float(timeout_sec)

        def remaining() -> float:
            value = deadline - time.monotonic()
            if value <= 0:
                raise RankerTimeout("OpenCode ranking timed out")
            return value

        model_ref = _parse_model_ref(model)
        session_response = self._api(
            "POST",
            "/api/session",
            data={
                "title": "hinge-profile-ranking",
                "model": model_ref,
                "permissions": [
                    {"action": "*", "resource": "*", "effect": "deny"}
                ],
            },
            timeout=remaining(),
        )
        session_data = (
            session_response.get("data")
            if isinstance(session_response, dict)
            else None
        )
        session_id = (
            session_data.get("id") if isinstance(session_data, dict) else None
        )
        if not isinstance(session_id, str) or not session_id.strip():
            raise RankerUnavailable(
                "OpenCode session creation returned no session id"
            )
        session_id = session_id.strip()

        self._api(
            "PATCH",
            f"/api/session/{session_id}",
            data={"archived": True},
            timeout=remaining(),
        )

        files = [
            {
                "uri": Path(image).resolve().as_uri(),
                "name": Path(image).name,
            }
            for image in images
        ]
        prompt_data: dict[str, Any] = {"text": prompt}
        if files:
            prompt_data["files"] = files
        self._api(
            "POST",
            f"/api/session/{session_id}/prompt",
            data=prompt_data,
            timeout=remaining(),
        )
        self._api(
            "POST",
            f"/api/experimental/session/{session_id}/wait",
            timeout=remaining(),
        )
        messages = self._api(
            "GET",
            f"/api/session/{session_id}/message",
            params={"order": "desc", "limit": "20"},
            timeout=remaining(),
        )
        return _extract_assistant_text(messages)


class ProfileRanker:
    """Rank a profile's eligible prompts through an injected completion client."""

    def __init__(
        self,
        client: CompletionClient,
        *,
        model: str = DEFAULT_MODEL,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    ) -> None:
        self.client = client
        self.model = model
        self.timeout_sec = timeout_sec

    def rank(
        self,
        profile: profile_mod.Profile,
        *,
        screenshots: Mapping[str, str] | None = None,
    ) -> RankingResult:
        candidates = build_candidates(profile, screenshots)
        if not candidates:
            raise InvalidRankingResult(
                "qualified profile has no eligible ranking candidates"
            )
        prompt = build_ranking_prompt(profile, candidates)
        images = [
            candidate.photo_path
            for candidate in candidates
            if candidate.kind == "photo" and candidate.photo_path
        ]
        try:
            raw = self.client.complete(
                prompt,
                images=images,
                model=self.model,
                timeout_sec=self.timeout_sec,
            )
        except RankingError:
            raise
        except Exception as exc:  # pragma: no cover - defensive wrapper
            raise RankerUnavailable(f"ranker client failed: {exc}") from exc
        return parse_ranking_result(raw, [candidate.id for candidate in candidates])

    def write_opener(
        self,
        profile: profile_mod.Profile,
        prompt: profile_mod.Prompt | None = None,
        photo_description: str = "",
        inspiration: Sequence[openers.OpenerExample] = (),
        *,
        sender: openers.SenderPersona,
        ranking_reason: str = "",
        photo_path: str = "",
    ) -> str:
        """Generate one opener for the selected prompt through the model client."""
        selected_prompt = prompt if prompt is not None else profile.selected_prompt
        if selected_prompt is None:
            raise InvalidRankingResult(
                "no selected prompt for opener generation"
            )
        prompt_text = openers.build_opener_prompt(
            profile,
            selected_prompt,
            photo_description=photo_description,
            inspiration=inspiration,
            sender=sender,
            ranking_reason=ranking_reason,
        )
        images = (
            [photo_path]
            if selected_prompt.kind == "photo" and photo_path
            else []
        )
        try:
            raw = self.client.complete(
                prompt_text,
                images=images,
                model=self.model,
                timeout_sec=self.timeout_sec,
            )
        except RankingError:
            raise
        except Exception as exc:  # pragma: no cover - defensive wrapper
            raise RankerUnavailable(f"opener client failed: {exc}") from exc
        try:
            return openers.parse_opener_response(raw)
        except openers.InvalidOpenerResponse as exc:
            raise InvalidRankingResult(str(exc)) from exc

    def select_candidate(
        self,
        profile: profile_mod.Profile,
        result: RankingResult,
        *,
        screenshots: Mapping[str, str] | None = None,
    ) -> tuple[Candidate, profile_mod.Prompt | None]:
        """Resolve a validated result back to its candidate and profile prompt."""
        for candidate in build_candidates(profile, screenshots):
            if candidate.id == result.selected_id:
                prompt = (
                    profile.prompts[candidate.prompt_index]
                    if 0 <= candidate.prompt_index < len(profile.prompts)
                    else None
                )
                return candidate, prompt
        raise InvalidRankingResult(
            f"selected candidate id not found: {result.selected_id}"
        )
