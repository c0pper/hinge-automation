"""Content-addressed cache for validated ranking results and generated openers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from hinge_auto import compatibility as compatibility_mod
from hinge_auto import openers as openers_mod
from hinge_auto import profile as profile_mod
from hinge_auto import ranker as ranker_mod

CACHE_SCHEMA_VERSION = 1
PROMPT_TEMPLATE_VERSION = "2026-12-24"
COMPATIBILITY_PROMPT_TEMPLATE_VERSION = "2026-12-25"
_KEY_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _normalize(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def _canonical_json(data: Any) -> str:
    return json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _digest(payload: Any) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _normalized_screenshots(
    screenshots: Mapping[str, str] | None,
) -> dict[str, str]:
    return {
        _normalize(key): value
        for key, value in (screenshots or {}).items()
    }


def _photo_attached(
    prompt: profile_mod.Prompt, screenshots: Mapping[str, str]
) -> bool:
    if prompt.screenshot_path:
        return True
    return bool(screenshots.get(_normalize(prompt.topic)))


def canonical_profile_fingerprint(
    profile: profile_mod.Profile,
    screenshots: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Build the stable, path-free profile content used in cache keys."""
    normalized_screenshots = _normalized_screenshots(screenshots)
    prompts: list[dict[str, Any]] = []
    for prompt in profile.prompts:
        payload: dict[str, Any] = {
            "kind": _normalize(prompt.kind),
            "topic": _normalize(prompt.topic),
            "answer": _normalize(prompt.answer),
            "options": [_normalize(option) for option in prompt.options],
        }
        if prompt.kind == "photo":
            payload["photo_attached"] = _photo_attached(
                prompt, normalized_screenshots
            )
        prompts.append(payload)
    return {
        "name": _normalize(profile.name),
        "vitals": [
            {
                "label": _normalize(vital.label),
                "value": _normalize(vital.value),
            }
            for vital in profile.vitals
        ],
        "prompts": prompts,
    }


def ranking_key(
    profile: profile_mod.Profile,
    model: str,
    screenshots: Mapping[str, str] | None = None,
) -> str:
    """Return the content-addressed key for one profile ranking result."""
    return _digest(
        {
            "kind": "ranking",
            "cache_schema_version": CACHE_SCHEMA_VERSION,
            "prompt_template_version": PROMPT_TEMPLATE_VERSION,
            "model": str(model),
            "profile": canonical_profile_fingerprint(profile, screenshots),
        }
    )


def compatibility_profile_fingerprint(
    profile: profile_mod.Profile,
) -> dict[str, Any]:
    """Build the path-free profile content used in compatibility cache keys."""
    prompts: list[dict[str, Any]] = []
    for prompt in profile.prompts:
        if _normalize(prompt.kind) == "video":
            continue
        prompts.append(
            {
                "kind": _normalize(prompt.kind),
                "topic": _normalize(prompt.topic),
                "answer": _normalize(prompt.answer),
                "options": [_normalize(option) for option in prompt.options],
            }
        )
    return {
        "name": _normalize(profile.name),
        "vitals": [
            {
                "label": _normalize(vital.label),
                "value": _normalize(vital.value),
            }
            for vital in profile.vitals
        ],
        "prompts": prompts,
    }


def _sender_payload(sender: Any) -> dict[str, Any]:
    if hasattr(sender, "to_payload"):
        payload = sender.to_payload()
        if isinstance(payload, Mapping):
            return dict(payload)
    if isinstance(sender, Mapping):
        return dict(sender)
    raise TypeError("sender must be a SenderPersona or mapping")


def compatibility_key(
    profile: profile_mod.Profile,
    model: str,
    *,
    sender: Any,
    soft: Sequence[str] = (),
) -> str:
    """Return the content-addressed key for one compatibility verdict."""
    return _digest(
        {
            "kind": "compatibility",
            "cache_schema_version": CACHE_SCHEMA_VERSION,
            "compatibility_prompt_template_version": (
                COMPATIBILITY_PROMPT_TEMPLATE_VERSION
            ),
            "model": str(model),
            "profile": compatibility_profile_fingerprint(profile),
            "sender": _sender_payload(sender),
            "soft": [str(item) for item in soft],
        }
    )


def opener_key(
    profile: profile_mod.Profile,
    prompt: profile_mod.Prompt,
    *,
    model: str,
    photo_description: str = "",
    ranking_reason: str = "",
    sender: openers_mod.SenderPersona,
    inspiration: Sequence[openers_mod.OpenerExample] = (),
    screenshots: Mapping[str, str] | None = None,
) -> str:
    """Return the content-addressed key for one generated opener."""
    return _digest(
        {
            "kind": "opener",
            "cache_schema_version": CACHE_SCHEMA_VERSION,
            "prompt_template_version": PROMPT_TEMPLATE_VERSION,
            "model": str(model),
            "profile": canonical_profile_fingerprint(profile, screenshots),
            "selected_prompt": {
                "kind": _normalize(prompt.kind),
                "topic": _normalize(prompt.topic),
                "answer": _normalize(prompt.answer),
                "options": [_normalize(option) for option in prompt.options],
            },
            "photo_description": _normalize(photo_description),
            "ranking_reason": str(ranking_reason or "").strip(),
            "sender": sender.to_payload(),
            "inspiration": [example.to_payload() for example in inspiration],
        }
    )


class ModelResultCache:
    """Best-effort atomic file store for validated model results."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        *,
        warn: Callable[[str], None] | None = None,
    ) -> None:
        self.root = (
            Path(artifacts_dir) / "model-cache" / f"v{CACHE_SCHEMA_VERSION}"
        )
        self._ranking_dir = self.root / "ranking"
        self._opener_dir = self.root / "opener"
        self._compatibility_dir = self.root / "compatibility"
        self._warn = warn
        self._warned = False

    def _warn_once(self, message: str) -> None:
        if self._warned:
            return
        self._warned = True
        if self._warn is not None:
            self._warn(message)
        else:
            print(message, file=sys.stderr)

    @staticmethod
    def _entry_path(directory: Path, key: str) -> Path | None:
        if not isinstance(key, str) or not _KEY_PATTERN.match(key):
            return None
        return directory / f"{key}.json"

    def _read_json(self, path: Path) -> Any:
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError:
            return None
        except Exception as exc:
            self._warn_once(
                f"warning: ignoring unreadable cache entry {path}: {exc}"
            )
            return None

    def _store(self, directory: Path, key: str, payload: Any) -> bool:
        path = self._entry_path(directory, key)
        if path is None:
            return False
        tmp_path: Path | None = None
        try:
            directory.mkdir(parents=True, exist_ok=True)
            handle_fd, tmp_name = tempfile.mkstemp(
                prefix=f".{key}.", suffix=".tmp", dir=directory
            )
            tmp_path = Path(tmp_name)
            with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
                json.dump(
                    payload,
                    handle,
                    ensure_ascii=False,
                    sort_keys=True,
                )
                handle.write("\n")
                handle.flush()
            os.replace(tmp_path, path)
            tmp_path = None
            return True
        except Exception as exc:
            self._warn_once(
                f"warning: cache write failed ({path}): {exc}"
            )
            return False
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def _delete(self, directory: Path, key: str) -> bool:
        path = self._entry_path(directory, key)
        if path is None:
            return False
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return False
        except Exception as exc:
            self._warn_once(
                f"warning: cache cleanup failed ({path}): {exc}"
            )
            return False

    def load_ranking(
        self, key: str, candidate_ids: Sequence[str]
    ) -> ranker_mod.RankingResult | None:
        path = self._entry_path(self._ranking_dir, key)
        if path is None:
            return None
        data = self._read_json(path)
        if data is None:
            return None
        try:
            return ranker_mod.parse_ranking_result(
                json.dumps(data, ensure_ascii=False), candidate_ids
            )
        except (ranker_mod.InvalidRankingResult, TypeError, ValueError) as exc:
            self._warn_once(
                f"warning: ignoring invalid cached ranking {path}: {exc}"
            )
            return None

    def store_ranking(
        self, key: str, result: ranker_mod.RankingResult
    ) -> bool:
        payload: dict[str, Any] = {
            "order": list(result.order),
            "selected": result.selected_id,
            "reason": result.reason,
        }
        if result.photo_description:
            payload["photo_description"] = result.photo_description
        return self._store(self._ranking_dir, key, payload)

    def delete_ranking(self, key: str) -> bool:
        return self._delete(self._ranking_dir, key)

    def load_opener(self, key: str) -> str | None:
        path = self._entry_path(self._opener_dir, key)
        if path is None:
            return None
        data = self._read_json(path)
        if data is None:
            return None
        try:
            return openers_mod.parse_opener_response(
                json.dumps(data, ensure_ascii=False)
            )
        except (openers_mod.InvalidOpenerResponse, TypeError, ValueError) as exc:
            self._warn_once(
                f"warning: ignoring invalid cached opener {path}: {exc}"
            )
            return None

    def store_opener(self, key: str, opener: str) -> bool:
        return self._store(self._opener_dir, key, {"opener": opener})

    def delete_opener(self, key: str) -> bool:
        return self._delete(self._opener_dir, key)

    def load_compatibility(
        self, key: str
    ) -> compatibility_mod.CompatibilityResult | None:
        path = self._entry_path(self._compatibility_dir, key)
        if path is None:
            return None
        data = self._read_json(path)
        if data is None:
            return None
        try:
            parsed = compatibility_mod.parse_compatibility_response(
                json.dumps(data, ensure_ascii=False)
            )
        except (
            compatibility_mod.InvalidCompatibilityResult,
            TypeError,
            ValueError,
        ) as exc:
            self._warn_once(
                f"warning: ignoring invalid cached compatibility {path}: {exc}"
            )
            return None
        return compatibility_mod.CompatibilityResult(
            source=compatibility_mod.SOURCE_MODEL,
            verdict=parsed.verdict,
            evidence=parsed.evidence,
            reason=parsed.reason,
        )

    def store_compatibility(
        self,
        key: str,
        result: compatibility_mod.CompatibilityResult,
    ) -> bool:
        if getattr(result, "source", None) != compatibility_mod.SOURCE_MODEL:
            return False
        payload: dict[str, Any] = {
            "verdict": result.verdict,
            "evidence": list(result.evidence),
            "reason": result.reason,
        }
        try:
            compatibility_mod.parse_compatibility_response(
                json.dumps(payload, ensure_ascii=False)
            )
        except compatibility_mod.InvalidCompatibilityResult:
            return False
        return self._store(self._compatibility_dir, key, payload)

    def delete_compatibility(self, key: str) -> bool:
        return self._delete(self._compatibility_dir, key)


class CachedRanker:
    """Decorator that caches validated ranking and opener results."""

    def __init__(
        self,
        inner: Any,
        cache: ModelResultCache,
        *,
        model: str | None = None,
    ) -> None:
        self.inner = inner
        self.cache = cache
        if model is None:
            model = getattr(inner, "model", ranker_mod.DEFAULT_MODEL)
        self.model = model
        self.timeout_sec = getattr(
            inner, "timeout_sec", ranker_mod.DEFAULT_TIMEOUT_SEC
        )

    def rank(
        self,
        profile: profile_mod.Profile,
        *,
        screenshots: Mapping[str, str] | None = None,
    ) -> ranker_mod.RankingResult:
        candidates = ranker_mod.build_candidates(profile, screenshots)
        if not candidates:
            return self.inner.rank(profile, screenshots=screenshots)
        candidate_ids = [candidate.id for candidate in candidates]
        key = ranking_key(profile, self.model, screenshots)
        cached = self.cache.load_ranking(key, candidate_ids)
        if cached is not None:
            return cached
        result = self.inner.rank(profile, screenshots=screenshots)
        self.cache.store_ranking(key, result)
        return result

    def write_opener(
        self,
        profile: profile_mod.Profile,
        prompt: profile_mod.Prompt | None = None,
        photo_description: str = "",
        inspiration: Sequence[openers_mod.OpenerExample] = (),
        *,
        sender: openers_mod.SenderPersona,
        ranking_reason: str = "",
        photo_path: str = "",
    ) -> str:
        selected_prompt = (
            prompt if prompt is not None else profile.selected_prompt
        )
        if selected_prompt is None:
            return self.inner.write_opener(
                profile,
                prompt,
                photo_description=photo_description,
                inspiration=inspiration,
                sender=sender,
                ranking_reason=ranking_reason,
                photo_path=photo_path,
            )
        key = opener_key(
            profile,
            selected_prompt,
            model=self.model,
            photo_description=photo_description,
            ranking_reason=ranking_reason,
            sender=sender,
            inspiration=inspiration,
        )
        cached = self.cache.load_opener(key)
        if cached is not None:
            return cached
        opener_text = self.inner.write_opener(
            profile,
            prompt,
            photo_description=photo_description,
            inspiration=inspiration,
            sender=sender,
            ranking_reason=ranking_reason,
            photo_path=photo_path,
        )
        self.cache.store_opener(key, opener_text)
        return opener_text

    def forget(
        self,
        profile: profile_mod.Profile,
        prompt: profile_mod.Prompt | None = None,
        *,
        screenshots: Mapping[str, str] | None = None,
        photo_description: str = "",
        inspiration: Sequence[openers_mod.OpenerExample] = (),
        sender: openers_mod.SenderPersona,
        ranking_reason: str = "",
    ) -> None:
        """Remove cached ranking and opener entries for a sent profile."""
        self.cache.delete_ranking(
            ranking_key(profile, self.model, screenshots)
        )
        selected_prompt = (
            prompt if prompt is not None else profile.selected_prompt
        )
        if selected_prompt is None:
            return
        self.cache.delete_opener(
            opener_key(
                profile,
                selected_prompt,
                model=self.model,
                photo_description=photo_description,
                ranking_reason=ranking_reason,
                sender=sender,
                inspiration=inspiration,
            )
        )


class CachedCompatibilityEvaluator:
    """Decorator that caches validated model compatibility verdicts."""

    def __init__(
        self,
        inner: Any,
        cache: ModelResultCache,
        *,
        model: str | None = None,
        soft: Sequence[str] = (),
    ) -> None:
        self.inner = inner
        self.cache = cache
        if model is None:
            model = getattr(
                inner, "model", compatibility_mod.DEFAULT_MODEL
            )
        self.model = model
        if not soft:
            soft = tuple(getattr(inner, "soft", ()))
        self.soft = tuple(soft)

    def evaluate(
        self, profile: profile_mod.Profile, *, sender: Any
    ) -> compatibility_mod.CompatibilityResult:
        hard = compatibility_mod.evaluate_hard_rule(profile)
        if hard is not None:
            return hard
        key = compatibility_key(
            profile, self.model, sender=sender, soft=self.soft
        )
        cached = self.cache.load_compatibility(key)
        if cached is not None:
            return cached
        result = self.inner.evaluate(profile, sender=sender)
        if result.source == compatibility_mod.SOURCE_MODEL:
            self.cache.store_compatibility(key, result)
        return result

    def forget(self, profile: profile_mod.Profile, *, sender: Any) -> bool:
        return self.cache.delete_compatibility(
            compatibility_key(
                profile, self.model, sender=sender, soft=self.soft
            )
        )
