from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from hinge_auto import debug_trace, states
from hinge_auto.ui import Node
from tests.fixtures import FakeDriver

TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class WritingFakeDriver(FakeDriver):
    def screenshot(self, path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(TINY_PNG)
        self.screenshots.append(str(target))
        return str(target)


def like_nodes() -> list[Node]:
    return [
        Node(
            desc="Prompt: Chosen Answer: something",
            center=(540, 1933),
            bounds=(60, 1682, 1020, 2184),
        ),
        Node(
            desc="Like prompt",
            center=(918, 2099),
            bounds=(846, 2027, 990, 2171),
            clickable=True,
        ),
        Node(
            desc="Skip Sofia",
            center=(132, 2052),
            bounds=(60, 1980, 204, 2124),
            clickable=True,
        ),
    ]


class DebugRecorderTests(unittest.TestCase):
    def test_capture_writes_screenshot_nodes_annotation_and_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            driver = WritingFakeDriver()
            recorder = debug_trace.DebugRecorder(tmp, timestamp="fixed")
            nodes = like_nodes()
            event = recorder.capture(
                driver,
                "before-tap",
                nodes=nodes,
                metadata={"state": states.DISCOVER_PROFILE},
                highlights=[
                    {
                        "node": nodes[1],
                        "color": "#ff3b30",
                        "label": "TAP Like prompt",
                    }
                ],
            )
            self.assertIsNotNone(event)
            self.assertEqual(recorder.directory, Path(tmp) / "debug" / "fixed")

            screenshot = Path(event["screenshot"])
            self.assertTrue(screenshot.exists())
            self.assertEqual(screenshot.name, "001-before-tap.png")

            nodes_file = Path(event["nodes_file"])
            saved_nodes = json.loads(nodes_file.read_text(encoding="utf-8"))
            self.assertEqual(saved_nodes[1]["desc"], "Like prompt")
            self.assertEqual(saved_nodes[1]["bounds"], [846, 2027, 990, 2171])

            annotation = Path(event["annotation"])
            self.assertTrue(annotation.exists())
            self.assertIn("TAP Like prompt", annotation.read_text(encoding="utf-8"))

            lines = recorder.events_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            logged = json.loads(lines[0])
            self.assertEqual(logged["event"], "before-tap")
            self.assertEqual(logged["metadata"]["state"], states.DISCOVER_PROFILE)

    def test_debug_driver_records_before_after_tap_and_like_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            inner = WritingFakeDriver(like_nodes())
            recorder = debug_trace.DebugRecorder(tmp, timestamp="fixed")
            driver = debug_trace.DebugDriver(
                inner, recorder, limit_markers=["out of likes"]
            )
            nodes = driver.dump()
            target = next(node for node in nodes if node.desc == "Like prompt")
            driver.tap(target)
            driver.dump()

            events = [
                json.loads(line)
                for line in recorder.events_path.read_text(
                    encoding="utf-8"
                ).splitlines()
            ]
            names = [event["event"] for event in events]
            self.assertTrue(any(name.startswith("before-tap") for name in names))
            self.assertTrue(any(name.startswith("after-tap") for name in names))

            before = next(
                event for event in events if event["event"].startswith("before-tap")
            )
            self.assertEqual(before["metadata"]["state"], states.DISCOVER_PROFILE)
            self.assertEqual(before["metadata"]["tap"]["desc"], "Like prompt")
            self.assertEqual(before["metadata"]["tapped_like_index"], 0)
            self.assertEqual(
                [item["desc"] for item in before["metadata"]["like_controls"]],
                ["Like prompt"],
            )
            self.assertTrue(Path(before["screenshot"]).exists())
            self.assertTrue(Path(before["nodes_file"]).exists())

            after = next(
                event for event in events if event["event"].startswith("after-tap")
            )
            self.assertTrue(Path(after["screenshot"]).exists())
            self.assertEqual(after["metadata"]["target"]["desc"], "Like prompt")

    def test_swipe_is_logged_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            inner = WritingFakeDriver(like_nodes())
            recorder = debug_trace.DebugRecorder(tmp, timestamp="fixed")
            driver = debug_trace.DebugDriver(inner, recorder)
            driver.dump()
            driver.swipe((540, 1700), (540, 700), 300)

            events = [
                json.loads(line)
                for line in recorder.events_path.read_text(
                    encoding="utf-8"
                ).splitlines()
            ]
            self.assertEqual(events[-1]["event"], "swipe")
            self.assertIsNone(events[-1]["screenshot"])
            self.assertEqual(events[-1]["metadata"]["duration_ms"], 300)
            self.assertEqual(inner.swipes, [((540, 1700), (540, 700), 300)])


if __name__ == "__main__":
    unittest.main()
