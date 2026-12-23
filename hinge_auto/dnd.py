"""Temporary Do Not Disturb guard around device automation runs."""

from __future__ import annotations

from typing import Any

from hinge_auto import ui

TOTAL_SILENCE_ZEN_MODE = 2


class DndGuard:
    """Save, enable total-silence DND, and restore the prior zen mode."""

    def __init__(self, driver: Any) -> None:
        self.driver = driver
        self.previous_mode: int | None = None
        self.changed = False

    def enable(self) -> None:
        try:
            previous = self.driver.get_zen_mode()
        except Exception as exc:
            raise ui.AdbError(
                f"cannot read phone Do Not Disturb state: {exc}"
            ) from exc
        self.previous_mode = previous
        if previous == TOTAL_SILENCE_ZEN_MODE:
            self.changed = False
            return
        try:
            self.driver.set_zen_mode(TOTAL_SILENCE_ZEN_MODE)
        except Exception as exc:
            raise ui.AdbError(
                f"cannot enable phone Do Not Disturb total silence: {exc}"
            ) from exc
        self.changed = True

    def restore(self) -> None:
        if not self.changed or self.previous_mode is None:
            return
        try:
            self.driver.set_zen_mode(self.previous_mode)
        except Exception as exc:
            raise ui.AdbError(
                "failed to restore phone Do Not Disturb state "
                f"(zen_mode {self.previous_mode}): {exc}"
            ) from exc
        self.changed = False

    def __enter__(self) -> "DndGuard":
        self.enable()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.restore()
        return False
