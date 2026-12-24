"""Timestamped terminal progress logging and driver action counters."""

from __future__ import annotations

import sys
import time
from datetime import datetime
from typing import Any, Callable, Sequence

from hinge_auto import ui


class ProgressLog:
    """Emit timestamped, elapsed-time prefixed progress lines to stderr."""

    def __init__(
        self,
        emit: Callable[[str], None] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._emit = emit if emit is not None else self._default_emit
        self._clock = clock
        self._started = clock()

    @staticmethod
    def _default_emit(line: str) -> None:
        print(line, file=sys.stderr)

    @property
    def elapsed(self) -> float:
        return self._clock() - self._started

    def log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self._emit(f"[{stamp} +{self.elapsed:6.1f}s] {message}")


class CountingDriver:
    """Delegate to a driver while counting UI actions for run summaries."""

    def __init__(self, driver: Any) -> None:
        self._driver = driver
        self.dumps = 0
        self.taps = 0
        self.swipes = 0
        self.typed = 0
        self.keys = 0

    def dump(self) -> list[ui.Node]:
        self.dumps += 1
        return self._driver.dump()

    def tap(self, node: ui.Node) -> None:
        self.taps += 1
        self._driver.tap(node)

    def swipe(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        duration_ms: int = 300,
    ) -> None:
        self.swipes += 1
        self._driver.swipe(start, end, duration_ms)

    def type_text(self, text: str) -> None:
        self.typed += 1
        self._driver.type_text(text)

    def keyevent(self, code: str | int) -> None:
        self.keys += 1
        self._driver.keyevent(code)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._driver, name)

    def format_counts(self) -> str:
        return (
            f"dumps={self.dumps}, taps={self.taps}, swipes={self.swipes}, "
            f"typed={self.typed}, keys={self.keys}"
        )


def format_vitals(vitals: Sequence[Any]) -> str:
    return "; ".join(f"{vital.label}: {vital.value}" for vital in vitals) or "(none)"


def format_prompts(prompts: Sequence[Any]) -> str:
    parts: list[str] = []
    for prompt in prompts:
        if prompt.kind == "option" and prompt.options:
            parts.append(f"[option] {prompt.topic} ({'; '.join(prompt.options)})")
        elif prompt.kind == "text" and prompt.answer:
            parts.append(f"[text] {prompt.topic} — {prompt.answer}")
        else:
            parts.append(f"[{prompt.kind}] {prompt.topic}")
    return "; ".join(parts) or "(none)"
