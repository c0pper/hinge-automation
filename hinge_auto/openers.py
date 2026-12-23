"""Model-generated opener prompt building and strict response validation."""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

from hinge_auto import profile as profile_mod

PLACEHOLDER_PATTERN = re.compile(r"\{[^{}]*\}")


class InvalidOpenerResponse(ValueError):
    """The model opener response was malformed, empty, or contained placeholders."""


def _selected_prompt_payload(
    prompt: profile_mod.Prompt, photo_description: str
) -> dict[str, Any]:
    payload: dict[str, Any] = {"kind": prompt.kind, "topic": prompt.topic}
    if prompt.answer:
        payload["answer"] = prompt.answer
    if prompt.options:
        payload["options"] = list(prompt.options)
    description = photo_description.strip()
    if prompt.kind == "photo" and description:
        payload["photo_description"] = description
    return payload


def build_opener_prompt(
    profile: profile_mod.Profile,
    prompt: profile_mod.Prompt,
    photo_description: str = "",
    inspiration: Sequence[str] = (),
) -> str:
    """Build the prompt used to generate one opener for the selected prompt."""
    payload = {
        "profile": {
            "name": profile.name,
            "vitals": [
                {"label": vital.label, "value": vital.value}
                for vital in profile.vitals
            ],
        },
        "selected_prompt": _selected_prompt_payload(prompt, photo_description),
        "inspiration_examples": list(inspiration),
    }
    return (
        "You are writing one opening comment in Italian for a Hinge like.\n"
        "Write one concise, natural, ready-to-send Italian opener in the same "
        "voice as the inspiration examples below.\n"
        "React specifically to the selected prompt (its kind, topic, and "
        "answer, options, or photo description) and use the profile context.\n"
        "The inspiration examples are style references only: do not copy any "
        "example verbatim, and never send an example as the opener.\n"
        "Output plain ready-to-send text with no unresolved placeholders such "
        "as {name}, {detail}, or {topic}.\n"
        "Respond with strict JSON only, no markdown fences and no extra text, "
        "using this exact object shape:\n"
        '{"opener": "<one ready-to-send Italian opener>"}\n'
        "Profile and selected prompt data:\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def parse_opener_response(raw: Any) -> str:
    """Strictly validate a raw JSON opener response and return trimmed text."""
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidOpenerResponse("opener response was empty")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InvalidOpenerResponse(
            f"opener response was not valid JSON: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise InvalidOpenerResponse("opener response must be a JSON object")
    if set(data.keys()) != {"opener"}:
        raise InvalidOpenerResponse(
            "opener response must contain only the opener field"
        )
    opener = data.get("opener")
    if not isinstance(opener, str):
        raise InvalidOpenerResponse("opener response opener must be a string")
    opener = opener.strip()
    if not opener:
        raise InvalidOpenerResponse("opener response opener must be non-empty")
    if PLACEHOLDER_PATTERN.search(opener):
        raise InvalidOpenerResponse(
            "opener response contains unresolved placeholder syntax"
        )
    return opener
