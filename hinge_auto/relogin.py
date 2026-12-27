"""Interactive guided Hinge phone re-login over an adb-connected emulator.

The helper drives only the known Hinge login screens, prompts the operator for
the Italian phone number and verification codes through the terminal, never
writes those values to logs/files, and stops with an artifact screenshot on an
unexpected screen, timeout, or cancelled prompt.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable, Sequence

from hinge_auto import login_detect, ui

ALREADY_LOGGED_IN = "already_logged_in"
LOGGED_IN = "logged_in"

GMS_HINT_MARKERS = (
    "google play services",
    "google play",
    "google account",
    "use your google",
    "phone number hint",
    "add a phone number to your google",
)


class ReloginError(RuntimeError):
    """Guided login stopped safely; message never contains sensitive input."""

    screenshot_path: str | None = None


def find_gms_cancel_node(nodes: Sequence[ui.Node]) -> ui.Node | None:
    """Return a Cancel control only when a Google phone-number hint is visible."""
    cancel = login_detect.find_label_node(nodes, "Cancel")
    if cancel is None:
        return None
    labels = [
        login_detect.normalize_label(label)
        for label in login_detect.iter_labels(nodes)
    ]
    if any(
        marker in label for label in labels for marker in GMS_HINT_MARKERS
    ):
        return cancel
    return None


def _tap_node(driver: Any, node: ui.Node, context: str) -> None:
    try:
        driver.tap(node)
    except (ui.AdbError, OSError):
        raise ReloginError(f"{context}: failed to tap control") from None


def _tap_label(
    driver: Any, nodes: Sequence[ui.Node], label: str, context: str
) -> None:
    node = login_detect.find_label_node(nodes, label)
    if node is None:
        raise ReloginError(f"{context}: expected control '{label}' not found")
    _tap_node(driver, node, context)


def _require_label(
    nodes: Sequence[ui.Node], label: str, context: str
) -> ui.Node:
    node = login_detect.find_label_node(nodes, label)
    if node is None:
        raise ReloginError(f"{context}: expected control '{label}' not found")
    return node


def _prompt_value(
    prompt: Callable[[str], str], text: str, what: str
) -> str:
    try:
        value = prompt(text)
    except (EOFError, KeyboardInterrupt):
        raise ReloginError(f"{what} prompt cancelled; no input accepted") from None
    if value is None:
        raise ReloginError(f"{what} prompt cancelled; no input accepted")
    return str(value)


def _type_value(driver: Any, value: str, context: str) -> None:
    try:
        driver.type_text(value)
    except (ui.AdbError, OSError):
        raise ReloginError(f"{context}: failed to type value") from None


def _fresh_nodes(driver: Any, context: str) -> list[ui.Node]:
    """Dump again after typing because hiding the soft keyboard shifts layout."""
    try:
        return list(driver.dump())
    except (ui.AdbError, OSError):
        raise ReloginError(f"{context}: failed to read the UI dump") from None


def _default_screenshot_path() -> Path:
    log_dir = os.environ.get("HINGE_LOG_DIR")
    base = (
        Path(log_dir)
        if log_dir
        else Path(__file__).resolve().parent.parent / "artifacts" / "timer"
    )
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return base / f"login-helper-failed-{stamp}.png"


def _handle_stage(
    stage: str,
    driver: Any,
    nodes: Sequence[ui.Node],
    *,
    prompt_input: Callable[[str], str],
    prompt_secret: Callable[[str], str],
    emit: Callable[[str], None],
) -> None:
    if stage == "welcome":
        emit("Opening Hinge sign-in options")
        _tap_label(driver, nodes, "Sign in", "Welcome screen")
        return

    if stage == "sign_in_options":
        emit("Selecting phone-number sign-in")
        _tap_label(
            driver, nodes, "Sign in with Phone Number", "Sign-in options"
        )
        return

    if stage == "phone_entry":
        if not login_detect.has_italy_country_code(nodes):
            raise ReloginError(
                "Country selector is not Italy (+39); select Italy (+39) "
                "before running the login helper"
            )
        continue_node = _require_label(
            nodes, "Continue", "Phone number screen"
        )
        emit("Entering Italian phone number (+39)")
        phone_text = _prompt_value(
            prompt_input,
            "Italian phone number (digits only): ",
            "Phone number",
        ).strip()
        if not phone_text or not phone_text.isdigit():
            raise ReloginError("Phone number must contain digits only")
        _type_value(driver, phone_text, "Phone number")
        continue_node = _require_label(
            _fresh_nodes(driver, "Phone number screen"),
            "Continue",
            "Phone number screen",
        )
        _tap_node(driver, continue_node, "Phone number screen")
        return

    if stage == "sms_code":
        verify_node = _require_label(nodes, "Verify", "SMS code screen")
        emit("Entering SMS verification code (hidden input)")
        code = _prompt_value(
            prompt_secret, "SMS verification code: ", "SMS verification code"
        ).strip()
        if not code or any(character.isspace() for character in code):
            raise ReloginError("SMS verification code must be non-empty")
        _type_value(driver, code, "SMS verification code")
        verify_node = _require_label(
            _fresh_nodes(driver, "SMS code screen"),
            "Verify",
            "SMS code screen",
        )
        _tap_node(driver, verify_node, "SMS code screen")
        return

    if stage == "new_device_notice":
        emit("Requesting email verification code")
        _tap_label(
            driver, nodes, "Enter email code", "New-device notice screen"
        )
        return

    if stage == "email_code":
        next_node = _require_label(nodes, "Next", "Email code screen")
        emit("Entering email verification code (hidden input)")
        code = _prompt_value(
            prompt_secret,
            "Email verification code: ",
            "Email verification code",
        ).strip()
        if not code or any(character.isspace() for character in code):
            raise ReloginError("Email verification code must be non-empty")
        _type_value(driver, code, "Email verification code")
        next_node = _require_label(
            _fresh_nodes(driver, "Email code screen"),
            "Next",
            "Email code screen",
        )
        _tap_node(driver, next_node, "Email code screen")
        return

    if stage == "privacy_consent":
        accept_node = _require_label(
            nodes, "I accept", "Privacy consent screen"
        )
        emit("Waiting for privacy consent confirmation")
        answer = _prompt_value(
            prompt_input,
            "Type yes to accept Hinge's privacy consent and tap 'I accept': ",
            "Privacy consent",
        ).strip().casefold()
        if answer not in ("yes", "y"):
            raise ReloginError(
                "Privacy consent was not confirmed; no consent tap issued"
            )
        _tap_node(driver, accept_node, "Privacy consent screen")
        return

    raise ReloginError("Unexpected login stage encountered")


def _run_state_machine(
    driver: Any,
    *,
    prompt_input: Callable[[str], str],
    prompt_secret: Callable[[str], str],
    sleep: Callable[[float], None],
    clock: Callable[[], float],
    poll_interval: float,
    stage_timeout: float,
    emit: Callable[[str], None],
) -> str:
    handled: set[str] = set()
    deadline: float | None = None
    while True:
        try:
            nodes = driver.dump()
        except (ui.AdbError, OSError):
            raise ReloginError("Failed to read the emulator UI dump") from None

        status = login_detect.classify_nodes(nodes)
        if status == login_detect.DISCOVER:
            if handled:
                emit("Login complete; Hinge Discover is ready.")
                return LOGGED_IN
            emit("Already logged in; Hinge Discover is already visible.")
            return ALREADY_LOGGED_IN

        cancel = find_gms_cancel_node(nodes)
        if cancel is not None:
            if deadline is not None and clock() >= deadline:
                raise ReloginError(
                    "Timed out dismissing the Google Play Services phone hint"
                )
            if deadline is None:
                deadline = clock() + stage_timeout
            emit("Dismissing Google Play Services phone-number hint")
            _tap_node(driver, cancel, "Google Play Services hint")
            sleep(poll_interval)
            continue

        if status.startswith(login_detect.LOGIN_REQUIRED_PREFIX):
            stage = status[len(login_detect.LOGIN_REQUIRED_PREFIX) :]
            if stage in handled:
                if deadline is not None and clock() >= deadline:
                    raise ReloginError(
                        f"Timed out waiting after the {stage} screen"
                    )
                sleep(poll_interval)
                continue
            _handle_stage(
                stage,
                driver,
                nodes,
                prompt_input=prompt_input,
                prompt_secret=prompt_secret,
                emit=emit,
            )
            handled.add(stage)
            deadline = clock() + stage_timeout
            sleep(poll_interval)
            continue

        # Unknown/transient screens (launch splash, activity transition, ANR)
        # are waited out without tapping; persistent unknown screens abort.
        if deadline is None:
            deadline = clock() + stage_timeout
        if clock() >= deadline:
            raise ReloginError(
                "Unexpected screen during guided login; no further controls tapped"
            )
        sleep(poll_interval)


def relogin(
    driver: Any,
    *,
    prompt_input: Callable[[str], str] = input,
    prompt_secret: Callable[[str], str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    poll_interval: float = 1.0,
    stage_timeout: float = 60.0,
    screenshot_path: str | os.PathLike[str] | None = None,
    emit: Callable[[str], None] = print,
) -> str:
    """Drive the guided login flow; return `logged_in`/`already_logged_in`."""
    secret_prompt = prompt_secret or getpass.getpass
    try:
        return _run_state_machine(
            driver,
            prompt_input=prompt_input,
            prompt_secret=secret_prompt,
            sleep=sleep,
            clock=clock,
            poll_interval=poll_interval,
            stage_timeout=stage_timeout,
            emit=emit,
        )
    except ReloginError as exc:
        path = (
            Path(screenshot_path)
            if screenshot_path is not None
            else _default_screenshot_path()
        )
        try:
            driver.screenshot(path)
            exc.screenshot_path = str(path)
        except Exception:
            exc.screenshot_path = None
        raise
    finally:
        restore = getattr(driver, "restore_ime", None)
        if callable(restore):
            try:
                restore()
            except Exception:
                pass


def main(
    argv: list[str] | None = None,
    *,
    driver_factory: Callable[[], Any] | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m hinge_auto.relogin",
        description=(
            "Interactively guide Hinge phone/SMS/email login on the "
            "Dockerized emulator; prompts for phone and codes on the terminal."
        ),
    )
    try:
        parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2
    try:
        driver = driver_factory() if driver_factory is not None else ui.AdbDriver(
            ui.resolve_serial()
        )
        relogin(driver, emit=print)
    except (ui.DeviceError, ui.AdbError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ReloginError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.screenshot_path:
            print(f"screenshot: {exc.screenshot_path}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("error: login helper interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
