from __future__ import annotations

from pathlib import Path
import unittest

from hinge_auto import runner, states
from tests.fixtures import (
    FakeDriver,
    composer_nodes,
    limit_nodes,
    photo_prompt_nodes,
    scroll_snapshot,
    send_confirmation_nodes,
    text_prompt_nodes,
    trailing_video_snapshots,
)


def make_config(**overrides) -> runner.Config:
    values = dict(
        signals={"italian_words": ["sono", "ciao"]},
        openers=["Ciao {name}!"],
        max_likes=5,
        settle_delay_sec=0.0,
        timeout_sec=0.0,
        poll_interval_sec=0.0,
        limit_markers=["out of likes"],
        artifacts_dir="artifacts",
        max_scrolls=8,
    )
    values.update(overrides)
    return runner.Config(**values)


class SequenceDriver(FakeDriver):
    """FakeDriver that advances through snapshots on each upward swipe."""

    def __init__(self, snapshots):
        self.snapshots = [list(snapshot) for snapshot in snapshots]
        self.index = 0
        super().__init__(self.snapshots[0], on_swipe=self._swipe)

    def _swipe(self, driver, start, end, duration_ms):
        if start[1] > end[1]:
            self.index = min(self.index + 1, len(self.snapshots) - 1)
        else:
            self.index = max(self.index - 1, 0)
        self.nodes = list(self.snapshots[self.index])


class ExtractionLoopTests(unittest.TestCase):
    def test_trailing_video_changing_elapsed_stops_after_two_empty_scrolls(self):
        snapshots = trailing_video_snapshots(
            base_content=text_prompt_nodes(
                "La mia domenica", "Sono a casa.", y=700
            ),
            elapsed_values=("1 second", "2 seconds", "3 seconds", "4 seconds"),
        )
        driver = SequenceDriver(snapshots)
        result = runner.extract_full_profile(driver, make_config(max_scrolls=10))

        self.assertTrue(result.complete)
        self.assertFalse(result.profile.incomplete)
        self.assertEqual(result.screen_state, states.DISCOVER_PROFILE)
        self.assertEqual(result.scrolls, 2)
        self.assertEqual(driver.scroll_calls, 2)
        self.assertEqual(driver.input_calls, 0)
        self.assertNotIn("Watch this", result.profile.visible_text)
        self.assertEqual(
            [prompt.topic for prompt in result.profile.prompts],
            ["La mia domenica"],
        )

    def test_scroll_cap_marks_extraction_incomplete(self):
        snapshots = []
        topics = [f"Topic {index}" for index in range(6)]
        for index in range(len(topics)):
            content = []
            y = 600
            for topic in topics[: index + 1]:
                content.extend(
                    text_prompt_nodes(topic, f"Sono {topic}.", y=y)
                )
                y += 200
            snapshots.append(scroll_snapshot(content, name="Sofia"))

        driver = SequenceDriver(snapshots)
        config = make_config(max_scrolls=3)
        result = runner.extract_full_profile(driver, config)

        self.assertFalse(result.complete)
        self.assertTrue(result.profile.incomplete)
        self.assertEqual(result.scrolls, 3)
        self.assertEqual(driver.scroll_calls, 3)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(result.screen_state, states.DISCOVER_PROFILE)

    def test_overlay_during_scroll_aborts_without_any_action_input(self):
        overlays = (
            (limit_nodes(), states.LIMIT_PROMPT),
            (composer_nodes(), states.LIKE_COMPOSER),
            (send_confirmation_nodes(), states.SEND_CONFIRMATION),
        )
        for overlay_nodes, expected_state in overlays:
            with self.subTest(expected_state=expected_state):
                initial = scroll_snapshot(
                    text_prompt_nodes("Argomento", "Sono qui.", y=700),
                    name="Sofia",
                )
                driver = SequenceDriver([initial, overlay_nodes])
                result = runner.extract_full_profile(
                    driver, make_config(max_scrolls=5)
                )
                self.assertEqual(result.screen_state, expected_state)
                self.assertFalse(result.complete)
                self.assertTrue(result.profile.incomplete)
                self.assertEqual(result.scrolls, 1)
                self.assertEqual(driver.scroll_calls, 1)
                self.assertEqual(driver.taps, [])
                self.assertEqual(driver.typed, [])
                self.assertEqual(driver.keys, [])

    def test_full_profile_extraction_never_taps_actions(self):
        initial = scroll_snapshot(
            text_prompt_nodes("Primo", "Sono uno.", y=700), name="Sofia"
        )
        second = scroll_snapshot(
            [
                *text_prompt_nodes("Primo", "Sono uno.", y=200),
                *text_prompt_nodes("Secondo", "Sono due.", y=800),
            ],
            name="Sofia",
        )
        driver = SequenceDriver([initial, second])
        result = runner.extract_full_profile(driver, make_config(max_scrolls=5))
        self.assertTrue(result.complete)
        self.assertEqual(
            [prompt.topic for prompt in result.profile.prompts],
            ["Primo", "Secondo"],
        )
        self.assertEqual(driver.input_calls, 0)
        self.assertGreater(driver.scroll_calls, 0)


class WritingScreenshotDriver(FakeDriver):
    def screenshot(self, path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG-dummy")
        self.screenshots.append(str(target))
        return str(target)


class PhotoCaptureTests(unittest.TestCase):
    def photo_snapshot(self):
        return scroll_snapshot(
            [
                *text_prompt_nodes("Primo", "Sono qui.", y=700),
                *photo_prompt_nodes("La mia foto", name="Sofia", y=1100),
            ],
            name="Sofia",
        )

    def test_photo_prompt_screenshot_capture_and_association(self):
        driver = FakeDriver(self.photo_snapshot())
        result = runner.extract_full_profile(
            driver, make_config(max_scrolls=2), capture_photos=True
        )
        photo_prompts = [
            prompt for prompt in result.profile.prompts if prompt.kind == "photo"
        ]
        self.assertEqual(len(photo_prompts), 1)
        photo = photo_prompts[0]
        self.assertTrue(photo.screenshot_path)
        self.assertIn(photo.screenshot_path, driver.screenshots)
        self.assertEqual(
            Path(photo.screenshot_path).parent, Path(result.capture_dir)
        )
        self.assertTrue(Path(result.capture_dir).is_dir())
        self.assertEqual(
            result.photo_screenshots["la mia foto"], photo.screenshot_path
        )
        # Stored in a temporary directory, not in the repository tree.
        repo_root = Path(__file__).resolve().parents[1]
        self.assertNotIn(repo_root, Path(result.capture_dir).resolve().parents)
        runner.cleanup_photo_captures(result.capture_dir)

    def test_no_photo_prompt_creates_no_capture_directory(self):
        driver = FakeDriver(
            scroll_snapshot(
                text_prompt_nodes("Primo", "Sono qui.", y=700), name="Sofia"
            )
        )
        result = runner.extract_full_profile(
            driver, make_config(max_scrolls=2), capture_photos=True
        )
        self.assertIsNone(result.capture_dir)
        self.assertEqual(result.photo_screenshots, {})
        self.assertEqual(driver.screenshots, [])

    def test_heading_only_snapshot_is_upgraded_when_photo_card_appears(self):
        heading_only = scroll_snapshot(
            photo_prompt_nodes("La mia foto", name="Sofia", y=900, include_photo=False),
            name="Sofia",
        )
        with_photo = scroll_snapshot(
            photo_prompt_nodes("La mia foto", name="Sofia", y=900, include_photo=True),
            name="Sofia",
        )
        driver = SequenceDriver([heading_only, with_photo])
        result = runner.extract_full_profile(
            driver, make_config(max_scrolls=3), capture_photos=True
        )
        photo = next(
            prompt for prompt in result.profile.prompts if prompt.kind == "photo"
        )
        self.assertTrue(photo.screenshot_path.endswith("photo-prompt-2.png"))
        self.assertEqual(
            result.photo_screenshots["la mia foto"], photo.screenshot_path
        )
        runner.cleanup_photo_captures(result.capture_dir)

    def test_cleanup_removes_captured_artifacts_without_persisting_files(self):
        driver = WritingScreenshotDriver(self.photo_snapshot())
        result = runner.extract_full_profile(
            driver, make_config(max_scrolls=2), capture_photos=True
        )
        photo = next(
            prompt for prompt in result.profile.prompts if prompt.kind == "photo"
        )
        captured_path = Path(photo.screenshot_path)
        self.assertTrue(captured_path.exists())
        runner.cleanup_photo_captures(result.capture_dir)
        self.assertFalse(captured_path.exists())
        self.assertFalse(Path(result.capture_dir).exists())


class ConfigMaxScrollsTests(unittest.TestCase):
    def base_config(self):
        return {
            "signals": {"italian_words": ["sono"]},
            "openers": ["Ciao {name}!"],
            "max_likes": 1,
        }

    def test_default_max_scrolls(self):
        config = runner.config_from_dict(self.base_config())
        self.assertEqual(config.max_scrolls, 8)

    def test_override_max_scrolls(self):
        data = self.base_config()
        data["max_scrolls"] = 3
        config = runner.config_from_dict(data)
        self.assertEqual(config.max_scrolls, 3)

    def test_invalid_max_scrolls_rejected(self):
        for bad in (-1, 1.5, "3", True):
            with self.subTest(bad=bad):
                data = self.base_config()
                data["max_scrolls"] = bad
                with self.assertRaises(runner.ConfigError):
                    runner.config_from_dict(data)

    def test_ranker_defaults(self):
        config = runner.config_from_dict(self.base_config())
        self.assertEqual(config.ranker_model, "opencode-go/deepseek-v4.1-flash")
        self.assertEqual(config.ranker_timeout_sec, 60.0)

    def test_ranker_overrides(self):
        data = self.base_config()
        data["ranker_model"] = "opencode-go/other-model"
        data["ranker_timeout_sec"] = 12.5
        config = runner.config_from_dict(data)
        self.assertEqual(config.ranker_model, "opencode-go/other-model")
        self.assertEqual(config.ranker_timeout_sec, 12.5)

    def test_invalid_ranker_fields_rejected(self):
        for key, bad_values in (
            ("ranker_model", ("", "   ", 3, None)),
            ("ranker_timeout_sec", (0, -1, "5", True)),
        ):
            for bad in bad_values:
                with self.subTest(key=key, bad=bad):
                    data = self.base_config()
                    data[key] = bad
                    with self.assertRaises(runner.ConfigError):
                        runner.config_from_dict(data)


if __name__ == "__main__":
    unittest.main()
