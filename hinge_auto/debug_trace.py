"""Optional --debug diagnostics: extra screenshots, node snapshots, event log.

Debug capture is best effort and must never change run behavior. Every capture
writes a PNG screenshot plus a JSON snapshot of the current UI nodes and an
entry in the run's JSONL debug event log. Screenshots are accompanied by an
annotated SVG overlay when the PNG dimensions can be read.
"""

from __future__ import annotations

import html
import json
import re
import struct
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from hinge_auto import profile as profile_mod
from hinge_auto import states
from hinge_auto.ui import Node

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def node_to_dict(node: Node) -> dict[str, Any]:
    """Serialize one accessibility node for debug JSON artifacts."""
    return {
        "text": node.text,
        "desc": node.desc,
        "labels": list(node.labels()),
        "center": list(node.center),
        "bounds": list(node.bounds),
        "clickable": bool(node.clickable),
        "scrollable": bool(node.scrollable),
    }


def _slug(value: str, limit: int = 48) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", value.strip().casefold()).strip("-")
    return cleaned[:limit] or "event"


def _node_slug(node: Node) -> str:
    return _slug(node.label or "node", limit=32)


def _png_size(path: Path) -> tuple[int, int] | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) < 24 or data[:8] != _PNG_SIGNATURE:
        return None
    if data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    if not width or not height:
        return None
    return int(width), int(height)


class DebugRecorder:
    """Best-effort writer for one debug session under artifacts_dir/debug."""

    def __init__(
        self,
        artifacts_dir: str | Path,
        *,
        timestamp: str | None = None,
        warn: Callable[[str], None] | None = None,
    ) -> None:
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.directory = Path(artifacts_dir) / "debug" / timestamp
        self.events_path = self.directory / "events.jsonl"
        self._seq = 0
        self._disabled = False
        self._warned = False
        self._warn = warn

    def _warn_once(self, message: str) -> None:
        if self._warned:
            return
        self._warned = True
        if self._warn is not None:
            self._warn(message)
        else:
            print(message, file=sys.stderr)

    def _ensure_directory(self) -> bool:
        if self._disabled:
            return False
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._disabled = True
            self._warn_once(
                f"warning: debug capture disabled ({self.directory}): {exc}"
            )
            return False
        return True

    def _append_event(self, event: Mapping[str, Any]) -> None:
        if self._disabled or not self._ensure_directory():
            return
        try:
            with open(self.events_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(dict(event), ensure_ascii=False) + "\n")
        except Exception as exc:
            self._disabled = True
            self._warn_once(
                f"warning: debug capture disabled ({self.events_path}): {exc}"
            )

    def _remaining_seq(self) -> int:
        self._seq += 1
        return self._seq

    def record(
        self, event: str, metadata: Mapping[str, Any] | None = None
    ) -> None:
        """Append a metadata-only event to events.jsonl."""
        if self._disabled:
            return
        seq = self._remaining_seq()
        self._append_event(
            {
                "seq": seq,
                "time": datetime.now().isoformat(timespec="milliseconds"),
                "event": event,
                "screenshot": None,
                "nodes_file": None,
                "annotation": None,
                "metadata": dict(metadata or {}),
            }
        )

    def capture(
        self,
        driver: Any,
        event: str,
        *,
        nodes: Sequence[Node] | None = None,
        metadata: Mapping[str, Any] | None = None,
        highlights: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any] | None:
        """Save one screenshot + node snapshot + event, all best effort."""
        if self._disabled or not self._ensure_directory():
            return None
        seq = self._remaining_seq()
        stem = f"{seq:03d}-{_slug(event)}"
        screenshot_path = self.directory / f"{stem}.png"
        screenshot_name: str | None = None
        screenshot_error: str | None = None
        try:
            driver.screenshot(screenshot_path)
            screenshot_name = str(screenshot_path)
        except Exception as exc:
            screenshot_error = str(exc)

        nodes_name: str | None = None
        if nodes:
            nodes_path = self.directory / f"{stem}.nodes.json"
            try:
                nodes_path.write_text(
                    json.dumps(
                        [node_to_dict(node) for node in nodes],
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                nodes_name = str(nodes_path)
            except OSError as exc:
                self._warn_once(
                    f"warning: could not save debug nodes ({nodes_path}): {exc}"
                )

        annotation_name: str | None = None
        if highlights and screenshot_error is None:
            annotation_name = self._write_annotation(
                screenshot_path, stem, highlights
            )

        payload_metadata = dict(metadata or {})
        if screenshot_error is not None:
            payload_metadata["screenshot_error"] = screenshot_error
        event_payload: dict[str, Any] = {
            "seq": seq,
            "time": datetime.now().isoformat(timespec="milliseconds"),
            "event": event,
            "screenshot": screenshot_name,
            "nodes_file": nodes_name,
            "annotation": annotation_name,
            "metadata": payload_metadata,
        }
        self._append_event(event_payload)
        return event_payload

    def _write_annotation(
        self,
        screenshot_path: Path,
        stem: str,
        highlights: Sequence[Mapping[str, Any]],
    ) -> str | None:
        size = _png_size(screenshot_path)
        if size is None:
            return None
        width, height = size
        font_size = max(14, min(28, width // 45))
        parts = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" '
                f'width="{width}" height="{height}" '
                f'viewBox="0 0 {width} {height}">'
            ),
            (
                f'<image href="{html.escape(screenshot_path.name)}" '
                f'x="0" y="0" width="{width}" height="{height}"/>'
            ),
        ]
        for item in highlights:
            node = item.get("node")
            if not isinstance(node, Node):
                continue
            color = html.escape(str(item.get("color", "#ff3b30")))
            label = html.escape(str(item.get("label", node.label or "node")))
            x1, y1, x2, y2 = node.bounds
            if x2 <= x1 or y2 <= y1:
                cx, cy = node.center
                x1, y1, x2, y2 = cx - 24, cy - 24, cx + 24, cy + 24
            parts.append(
                f'<rect x="{x1}" y="{y1}" width="{max(1, x2 - x1)}" '
                f'height="{max(1, y2 - y1)}" fill="{color}" fill-opacity="0.12" '
                f'stroke="{color}" stroke-width="4"/>'
            )
            text_y = max(font_size + 2, y1 - 6)
            parts.append(
                f'<text x="{x1 + 4}" y="{text_y}" fill="{color}" '
                f'font-family="sans-serif" font-size="{font_size}" '
                f'font-weight="bold" stroke="#ffffff" stroke-width="2" '
                f'paint-order="stroke">{label}</text>'
            )
        parts.append("</svg>")
        svg_path = self.directory / f"{stem}.svg"
        try:
            svg_path.write_text("\n".join(parts), encoding="utf-8")
        except OSError:
            return None
        return str(svg_path)


class DebugDriver:
    """Driver wrapper that captures screenshots and node snapshots per action."""

    def __init__(
        self,
        driver: Any,
        recorder: DebugRecorder,
        *,
        limit_markers: Sequence[str] = (),
    ) -> None:
        self._driver = driver
        self.recorder = recorder
        self._limit_markers = tuple(limit_markers)
        self._last_nodes: list[Node] = []
        self._pending_after: tuple[str, Node | None] | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._driver, name)

    def _state(self, nodes: Sequence[Node]) -> str:
        try:
            return states.classify_screen(nodes, self._limit_markers)
        except Exception:
            return states.UNKNOWN_SCREEN

    def _like_nodes(self, nodes: Sequence[Node]) -> list[Node]:
        return [
            node
            for node in nodes
            if any(
                pattern.search(value.strip())
                for value in node.labels()
                for pattern in profile_mod.LIKE_PATTERNS
            )
        ]

    @staticmethod
    def _same_node(first: Node, second: Node) -> bool:
        return first is second or (
            first.center == second.center and first.labels() == second.labels()
        )

    def capture(
        self,
        event: str,
        *,
        nodes: Sequence[Node] | None = None,
        metadata: Mapping[str, Any] | None = None,
        highlights: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any] | None:
        current = list(self._last_nodes) if nodes is None else list(nodes)
        return self.recorder.capture(
            self._driver,
            event,
            nodes=current,
            metadata=metadata,
            highlights=highlights,
        )

    def dump(self) -> list[Node]:
        nodes = list(self._driver.dump())
        self._last_nodes = nodes
        pending = self._pending_after
        self._pending_after = None
        if pending is not None:
            action, target = pending
            metadata: dict[str, Any] = {"state": self._state(nodes)}
            if target is not None:
                metadata["target"] = node_to_dict(target)
            self.capture(f"after-{action}", nodes=nodes, metadata=metadata)
        return nodes

    def tap(self, node: Node) -> None:
        nodes = list(self._last_nodes)
        like_nodes = self._like_nodes(nodes)
        tapped_index = next(
            (
                index
                for index, candidate in enumerate(like_nodes)
                if self._same_node(candidate, node)
            ),
            None,
        )
        metadata = {
            "state": self._state(nodes),
            "tap": node_to_dict(node),
            "like_controls": [node_to_dict(candidate) for candidate in like_nodes],
            "tapped_like_index": tapped_index,
        }
        highlights: list[dict[str, Any]] = []
        for index, candidate in enumerate(like_nodes):
            if self._same_node(candidate, node):
                continue
            highlights.append(
                {
                    "node": candidate,
                    "color": "#ff9500",
                    "label": f"other Like[{index}] {candidate.label}",
                }
            )
        highlights.append(
            {
                "node": node,
                "color": "#ff3b30",
                "label": f"TAP {node.label or 'node'}",
            }
        )
        self.capture(
            f"before-tap-{_node_slug(node)}",
            nodes=nodes,
            metadata=metadata,
            highlights=highlights,
        )
        self._driver.tap(node)
        self._pending_after = (f"tap-{_node_slug(node)}", node)

    def swipe(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        duration_ms: int = 300,
    ) -> None:
        self.recorder.record(
            "swipe",
            {
                "start": list(start),
                "end": list(end),
                "duration_ms": duration_ms,
                "state": self._state(self._last_nodes),
            },
        )
        self._driver.swipe(start, end, duration_ms)

    def type_text(self, text: str) -> None:
        self.capture(
            "before-type",
            nodes=self._last_nodes,
            metadata={
                "state": self._state(self._last_nodes),
                "text_length": len(text),
                "text": text,
            },
        )
        self._driver.type_text(text)
        self._pending_after = ("type", None)

    def keyevent(self, code: str | int) -> None:
        self.capture(
            f"before-keyevent-{code}",
            nodes=self._last_nodes,
            metadata={"state": self._state(self._last_nodes), "code": str(code)},
        )
        self._driver.keyevent(code)
        self._pending_after = (f"keyevent-{code}", None)

    def hide_soft_keyboard(self) -> bool:
        handler = getattr(self._driver, "hide_soft_keyboard", None)
        if not callable(handler):
            raise AttributeError("hide_soft_keyboard")
        self.capture(
            "before-hide-soft-keyboard",
            nodes=self._last_nodes,
            metadata={"state": self._state(self._last_nodes)},
        )
        hidden = handler()
        self.recorder.record(
            "hide-soft-keyboard-result",
            {
                "hidden": bool(hidden),
                "state": self._state(self._last_nodes),
            },
        )
        self._pending_after = ("hide-soft-keyboard", None)
        return hidden

    def screenshot(self, path: str) -> Any:
        result = self._driver.screenshot(path)
        self.recorder.record("screenshot", {"path": str(path)})
        return result
