"""adb UI layer: uiautomator XML dumps, node model, label taps, input, shots."""

from __future__ import annotations

import base64
import html
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence


class AdbError(RuntimeError):
    """An adb or Android UI automation command failed."""


class DeviceError(RuntimeError):
    """The target Android device could not be resolved unambiguously."""


@dataclass(frozen=True)
class Node:
    """One accessibility node with text and/or content-desc and its bounds."""

    text: str = ""
    desc: str = ""
    center: tuple[int, int] = (0, 0)
    bounds: tuple[int, int, int, int] = (0, 0, 0, 0)
    scrollable: bool = False
    clickable: bool = False

    @property
    def label(self) -> str:
        return self.text or self.desc

    def labels(self) -> tuple[str, ...]:
        return tuple(value for value in (self.text, self.desc) if value)


NODE_TAG_RE = re.compile(r"<node\b[^>]*>")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
BOUNDS_RE = re.compile(
    r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]"
)


def parse_dump(xml: str) -> list[Node]:
    """Parse a `uiautomator dump` XML document into visible labelled nodes.

    Nodes with neither text nor content-desc are dropped, as are nodes with
    missing or malformed bounds. HTML entities are unescaped. The centre is
    the integer midpoint of the bounds rectangle.
    """
    nodes: list[Node] = []
    for tag in NODE_TAG_RE.findall(xml):
        attrs = dict(ATTR_RE.findall(tag))
        text = html.unescape(attrs.get("text", ""))
        desc = html.unescape(attrs.get("content-desc", ""))
        scrollable = attrs.get("scrollable", "").strip().casefold() == "true"
        clickable = attrs.get("clickable", "").strip().casefold() == "true"
        if not text and not desc and not scrollable:
            continue
        bounds_match = BOUNDS_RE.search(attrs.get("bounds", ""))
        if bounds_match is None:
            continue
        x1, y1, x2, y2 = (int(value) for value in bounds_match.groups())
        nodes.append(
            Node(
                text=text,
                desc=desc,
                center=((x1 + x2) // 2, (y1 + y2) // 2),
                bounds=(x1, y1, x2, y2),
                scrollable=scrollable,
                clickable=clickable,
            )
        )
    return nodes


def find_adb(env: dict[str, str] | None = None) -> str:
    """Resolve the adb executable from ADB, PATH, or common SDK locations."""
    env = os.environ if env is None else env
    candidates: list[str | None] = [
        env.get("ADB"),
        shutil.which("adb"),
        str(Path.home() / "Android/Sdk/platform-tools/adb"),
        str(Path.home() / "Applications/platform-tools/adb"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise AdbError("adb not found: install Android platform-tools or set ADB")


def list_online_devices(
    adb_bin: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess] | None = None,
) -> list[str]:
    """Return serials of devices in the `device` (online) state."""
    binary = adb_bin or find_adb()
    run = runner or subprocess.run
    try:
        result = run([binary, "devices"], capture_output=True, text=True)
    except OSError as exc:
        raise AdbError(f"cannot run adb: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise AdbError(f"adb devices failed: {detail}")
    devices: list[str] = []
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def resolve_serial(
    env: dict[str, str] | None = None,
    adb_bin: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess] | None = None,
) -> str:
    """Resolve the target serial from ANDROID_SERIAL or a single online device."""
    env = os.environ if env is None else env
    env_serial = (env.get("ANDROID_SERIAL") or "").strip()
    if env_serial:
        return env_serial
    devices = list_online_devices(adb_bin=adb_bin, runner=runner)
    if not devices:
        raise DeviceError("no online Android device; connect a phone or set ANDROID_SERIAL")
    if len(devices) > 1:
        raise DeviceError(
            f"multiple devices ({', '.join(devices)}): set ANDROID_SERIAL to choose one"
        )
    return devices[0]


PACKAGE_RE = re.compile(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/")

# Installed on the target phone. All text is sent through ADBKeyboard. The
# driver keeps this invisible IME active until restore_ime() is called so the
# normal soft keyboard cannot cover Hinge controls or be dismissed with a
# navigation-risk Back key.
ADB_KEYBOARD_IME = "com.android.adbkeyboard/.AdbIME"
ADB_INPUT_B64_ACTION = "ADB_INPUT_B64"
IME_SWITCH_DELAY_SEC = 0.8
IME_SWITCH_TIMEOUT_SEC = 3.0
IME_SWITCH_POLL_SEC = 0.2
INPUT_FOCUS_DELAY_SEC = 0.4
TEXT_COMMIT_DELAY_SEC = 0.3
DUMP_MAX_ATTEMPTS = 3
DUMP_RETRY_DELAY_SEC = 0.5

# Android interruption filter values reported by `settings get global
# zen_mode` mapped to `cmd notification set_dnd` arguments.
ZEN_MODE_DND_ARGS = {
    0: "off",
    1: "priority",
    2: "none",
    3: "alarms",
}


def parse_zen_mode(output: str) -> int:
    """Parse `settings get global zen_mode` output into a supported mode."""
    value = output.strip()
    if value in ("", "null"):
        return 0
    try:
        mode = int(value)
    except ValueError as exc:
        raise AdbError(f"invalid zen_mode value: {value!r}") from exc
    if mode not in ZEN_MODE_DND_ARGS:
        raise AdbError(f"unsupported zen_mode value: {mode}")
    return mode


SCREEN_SIZE_RE = re.compile(r"(Physical|Override) size:\s*(\d+)x(\d+)")


def parse_screen_size(wm_size_output: str) -> tuple[int, int] | None:
    """Parse `wm size` output, preferring an override size over physical."""
    physical: tuple[int, int] | None = None
    override: tuple[int, int] | None = None
    for match in SCREEN_SIZE_RE.finditer(wm_size_output):
        kind, width, height = match.groups()
        value = (int(width), int(height))
        if value[0] <= 0 or value[1] <= 0:
            continue
        if kind == "Override":
            override = value
        else:
            physical = value
    return override or physical


def parse_foreground_package(dumpsys_output: str) -> str | None:
    """Extract the foreground package from dumpsys activity/window output."""
    for line in dumpsys_output.splitlines():
        if any(
            key in line
            for key in ("topResumedActivity", "mResumedActivity", "mCurrentFocus")
        ):
            match = PACKAGE_RE.search(line)
            if match:
                return match.group(1)
    return None


class AdbDriver:
    """Side-effecting driver over one adb-connected Android device."""

    def __init__(
        self,
        serial: str,
        adb_bin: str | None = None,
        runner: Callable[..., subprocess.CompletedProcess] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.serial = serial
        self.adb_bin = adb_bin or find_adb()
        self._run = runner or subprocess.run
        self._sleep = sleep
        self._last_tap: Node | None = None
        self._pending_restore_ime: str | None = None

    def _exec(
        self, args: Sequence[str], *, binary: bool = False
    ) -> str | bytes:
        try:
            result = self._run(list(args), capture_output=True, text=not binary)
        except OSError as exc:
            raise AdbError(f"cannot run adb: {exc}") from exc
        if result.returncode != 0:
            stderr = result.stderr or b""
            if isinstance(stderr, bytes):
                stderr = stderr.decode(errors="replace")
            stdout = result.stdout or b""
            if isinstance(stdout, bytes):
                stdout = stdout.decode(errors="replace")
            detail = (stderr or stdout or "").strip()
            raise AdbError(f"adb {' '.join(args[3:])} failed: {detail}")
        return result.stdout

    def shell(self, *args: str) -> str:
        if not args:
            raise AdbError("shell requires a command")
        command = " ".join(shlex.quote(str(arg)) for arg in args)
        return self._exec(
            [self.adb_bin, "-s", self.serial, "shell", command]
        )  # type: ignore[return-value]

    def exec_out(self, *args: str, binary: bool = False) -> str | bytes:
        if not args:
            raise AdbError("exec_out requires a command")
        return self._exec(
            [self.adb_bin, "-s", self.serial, "exec-out", *[str(a) for a in args]],
            binary=binary,
        )

    def dump(self) -> list[Node]:
        output = ""
        for attempt in range(DUMP_MAX_ATTEMPTS):
            try:
                output = self.shell(
                    "uiautomator", "dump", "/sdcard/ui.xml"
                )
            except AdbError:
                if attempt + 1 < DUMP_MAX_ATTEMPTS:
                    self._sleep(DUMP_RETRY_DELAY_SEC)
                    continue
                raise
            if "UI hierchary dumped to:" in output:
                break
            if output.strip():
                # Preserve fail-closed behaviour for explicit uiautomator errors
                # such as a null root node; only empty output is retried as a
                # transient busy-device condition.
                raise AdbError(f"uiautomator dump failed: {output.strip()}")
            if attempt + 1 < DUMP_MAX_ATTEMPTS:
                self._sleep(DUMP_RETRY_DELAY_SEC)
                continue
            raise AdbError("uiautomator dump failed: no output")
        xml = self.exec_out("cat", "/sdcard/ui.xml")
        nodes = parse_dump(
            xml if isinstance(xml, str) else xml.decode("utf-8", errors="replace")
        )
        # A tap from a previous screen must not be used to re-focus a field on
        # a later screen (for example the guided login flow types without
        # tapping its already-focused input field).
        if self._last_tap is not None and self._last_tap.label:
            if not any(
                self._last_tap.label in node.labels() for node in nodes
            ):
                self._last_tap = None
        return nodes

    def foreground_package(self) -> str:
        output = self.shell("dumpsys", "activity", "activities")
        package = parse_foreground_package(output)
        if package:
            return package
        output = self.shell("dumpsys", "window", "windows")
        return parse_foreground_package(output) or ""

    def screen_size(self) -> tuple[int, int]:
        output = self.shell("wm", "size")
        size = parse_screen_size(output)
        if size is None:
            raise AdbError(f"cannot parse screen size from wm size: {output!r}")
        return size

    def get_zen_mode(self) -> int:
        output = self.shell("settings", "get", "global", "zen_mode")
        return parse_zen_mode(output)

    def set_zen_mode(self, mode: int) -> None:
        if isinstance(mode, bool) or mode not in ZEN_MODE_DND_ARGS:
            raise AdbError(f"unsupported zen_mode value: {mode!r}")
        self.shell("cmd", "notification", "set_dnd", ZEN_MODE_DND_ARGS[mode])

    def tap(self, node: Node) -> None:
        """Tap a node; matches the driver protocol consumed by the runner."""
        self.tap_node(node)

    def swipe(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        duration_ms: int = 300,
    ) -> None:
        """Perform a vertical scroll/swipe gesture without tapping any control."""
        if duration_ms < 0:
            raise ValueError("swipe duration must be >= 0")
        self.shell(
            "input",
            "swipe",
            str(int(start[0])),
            str(int(start[1])),
            str(int(end[0])),
            str(int(end[1])),
            str(int(duration_ms)),
        )

    def tap_node(self, node: Node) -> None:
        self.shell("input", "tap", str(int(node.center[0])), str(int(node.center[1])))
        self._last_tap = node

    def find_label(self, label: str, exact: bool = False) -> Node | None:
        for node in self.dump():
            for value in node.labels():
                if (value == label) if exact else (label in value):
                    return node
        return None

    def tap_label(self, label: str, exact: bool = False) -> Node:
        node = self.find_label(label, exact=exact)
        if node is None:
            raise AdbError(f"label not found: {label!r}")
        self.tap_node(node)
        return node

    def type_text(self, text: str) -> None:
        normalized = text.replace("\n", " ")
        self._type_via_adb_keyboard(normalized)

    def _type_via_adb_keyboard(self, text: str) -> None:
        last_tap = self._last_tap
        current = self._current_ime()
        if not current:
            raise AdbError(
                "cannot determine current IME for text input; "
                f"requires {ADB_KEYBOARD_IME}"
            )
        switched = current != ADB_KEYBOARD_IME
        if switched and self._pending_restore_ime is None:
            self._pending_restore_ime = current
        try:
            if switched:
                self.shell("ime", "enable", ADB_KEYBOARD_IME)
                self.shell("ime", "set", ADB_KEYBOARD_IME)
                self._wait_for_ime(ADB_KEYBOARD_IME)
                self._sleep(IME_SWITCH_DELAY_SEC)
                # Switching IME can drop the input connection and move the
                # field as the soft keyboard hides. Tap the last field again at
                # its current position before broadcasting when one was tapped
                # on this screen; auto-focused login fields need no refocus.
                if last_tap is not None and last_tap.label:
                    self._refocus_tap(last_tap)
                    self._sleep(INPUT_FOCUS_DELAY_SEC)
            payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
            self.shell(
                "am", "broadcast", "-a", ADB_INPUT_B64_ACTION, "--es", "msg", payload
            )
            self._sleep(TEXT_COMMIT_DELAY_SEC)
        except Exception:
            self._restore_ime_best_effort()
            raise

    def _restore_ime_best_effort(self) -> None:
        try:
            self.restore_ime()
        except Exception:
            pass

    def restore_ime(self) -> bool:
        """Restore the IME active before the first ADBKeyboard text input."""
        previous = self._pending_restore_ime
        if not previous:
            return False
        self._pending_restore_ime = None
        self.shell("ime", "set", previous)
        self._wait_for_ime(previous)
        return True

    def _refocus_tap(self, last_tap: Node) -> None:
        label = last_tap.label
        for node in self.dump():
            if label in node.labels():
                self.tap_node(node)
                return
        raise AdbError(f"input field not found after IME switch: {label!r}")

    def _wait_for_ime(self, expected: str) -> None:
        attempts = max(1, int(round(IME_SWITCH_TIMEOUT_SEC / IME_SWITCH_POLL_SEC)))
        current = ""
        for attempt in range(attempts):
            current = self._current_ime()
            if current == expected:
                return
            if attempt + 1 < attempts:
                self._sleep(IME_SWITCH_POLL_SEC)
        raise AdbError(
            f"IME switch failed: expected {expected!r}, got {current or 'unknown'!r}"
        )

    def _current_ime(self) -> str:
        output = self.shell("settings", "get", "secure", "default_input_method")
        value = output.strip()
        return "" if value in ("", "null") else value

    def keyevent(self, code: str | int) -> None:
        self.shell("input", "keyevent", str(code))

    def screenshot(self, path: str | os.PathLike[str]) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = self.exec_out("screencap", "-p", binary=True)
        if isinstance(data, bytes) and not data:
            raise AdbError("screencap returned no image data")
        target.write_bytes(data if isinstance(data, bytes) else data.encode())
        return target


def main(argv: list[str] | None = None) -> int:
    """Read-only smoke helper: `python3 -m hinge_auto.ui texts`."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv != ["texts"]:
        print("usage: python3 -m hinge_auto.ui texts", file=sys.stderr)
        return 2
    try:
        serial = resolve_serial()
        driver = AdbDriver(serial)
        for node in driver.dump():
            label = node.text or ""
            if node.desc:
                label = f"{label} [desc: {node.desc}]".strip()
            print(f"{label!r}: {node.center}")
    except (AdbError, DeviceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
