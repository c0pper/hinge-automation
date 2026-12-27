from __future__ import annotations

import struct
from pathlib import Path
import unittest

from hinge_auto import runner, states
from hinge_auto.ui import Node
from tests.fixtures import (
    FakeDriver,
    composer_nodes,
    limit_nodes,
    opener_examples,
    opener_examples_payload,
    photo_prompt_nodes,
    sample_screenshot_png,
    scroll_snapshot,
    send_confirmation_nodes,
    sender_persona,
    sender_persona_payload,
    text_prompt_nodes,
    trailing_video_snapshots,
    vitals_strip_page,
)


def make_config(**overrides) -> runner.Config:
    values = dict(
        qualification=runner.QualificationConfig(
            model="opencode-go/deepseek-v4.1-flash", timeout_sec=20.0
        ),
        openers=opener_examples(),
        sender=sender_persona(),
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
    """FakeDriver that advances through snapshots on upward swipes."""

    def __init__(self, snapshots, *, start_index=0, screen_size=(1080, 2400)):
        self.snapshots = [list(snapshot) for snapshot in snapshots]
        self.index = start_index
        super().__init__(
            self.snapshots[self.index],
            on_swipe=self._swipe,
            screen_size=screen_size,
        )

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


STRIP_PAGES = [
    [("Age", "28"), ("Gender", "Woman"), ("Sexuality", "Straight")],
    [("Height", "170 cm"), ("Location", "Napoli"), ("Pets", "Dog, Cat")],
    [("Zodiac Sign", "Virgo"), ("Drinking", "Yes"), ("Smoking", "Sometimes")],
    [("Marijuana", "Sometimes")],
]


class HorizontalVitalsDriver(FakeDriver):
    """FakeDriver with a horizontally scrollable vitals strip."""

    def __init__(self, *, initial_page=0, overlay_after=None):
        self.initial_page = initial_page
        self.page = initial_page
        self.overlay_after = overlay_after
        self.horizontal_swipes = 0
        super().__init__(self.snapshot(), on_swipe=self._handle_swipe)

    def snapshot(self):
        return scroll_snapshot(
            [
                *text_prompt_nodes("Sulla mia pelle", "Sono curiosa.", y=650),
                *vitals_strip_page(STRIP_PAGES[self.page]),
            ],
            name="Sofia",
        )

    def _handle_swipe(self, driver, start, end, duration_ms):
        if abs(start[1] - end[1]) > 5:
            return
        self.horizontal_swipes += 1
        if (
            self.overlay_after is not None
            and self.horizontal_swipes == self.overlay_after
        ):
            driver.nodes = limit_nodes()
            return
        if end[0] < start[0] and self.page < len(STRIP_PAGES) - 1:
            self.page += 1
        elif end[0] > start[0] and self.page > 0:
            self.page -= 1
        driver.nodes = self.snapshot()


class HorizontalVitalsExtractionTests(unittest.TestCase):
    def assert_all_vitals(self, result):
        vitals = {vital.label: vital.value for vital in result.profile.vitals}
        self.assertEqual(
            vitals,
            {
                "Age": "28",
                "Gender": "Woman",
                "Sexuality": "Straight",
                "Height": "170 cm",
                "Location": "Napoli",
                "Pets": "Dog, Cat",
                "Zodiac Sign": "Virgo",
                "Drinking": "Yes",
                "Smoking": "Sometimes",
                "Marijuana": "Sometimes",
            },
        )
        for expected in ("Location", "Napoli", "Pets", "Marijuana", "Zodiac Sign"):
            self.assertIn(expected, result.profile.visible_text)

    def test_extracts_hidden_strip_pages_and_ends_at_left_edge(self):
        for initial_page in (0, len(STRIP_PAGES) - 1):
            with self.subTest(initial_page=initial_page):
                driver = HorizontalVitalsDriver(initial_page=initial_page)
                result = runner.extract_full_profile(
                    driver, make_config(max_scrolls=5)
                )
                self.assertTrue(result.complete)
                self.assertFalse(result.profile.incomplete)
                self.assertEqual(result.screen_state, states.DISCOVER_PROFILE)
                self.assert_all_vitals(result)
                self.assertEqual(driver.input_calls, 0)
                self.assertEqual(driver.taps, [])
                self.assertEqual(driver.page, 0)
                self.assertEqual(result.scrolls, driver.scroll_calls)
                horizontal = [
                    (start, end)
                    for start, end, _ in driver.swipes
                    if start[1] == end[1]
                ]
                self.assertTrue(horizontal)
                for start, end in horizontal:
                    self.assertEqual(start[1], 1578)
                    self.assertTrue(60 <= start[0] <= 1020)
                    self.assertTrue(60 <= end[0] <= 1020)

    def test_horizontal_scroll_budget_marks_extraction_incomplete(self):
        driver = HorizontalVitalsDriver()
        result = runner.extract_full_profile(
            driver,
            make_config(max_scrolls=5, max_horizontal_scrolls=2),
        )
        self.assertFalse(result.complete)
        self.assertTrue(result.profile.incomplete)
        self.assertEqual(result.screen_state, states.DISCOVER_PROFILE)
        self.assertLessEqual(driver.horizontal_swipes, 2)
        self.assertEqual(driver.input_calls, 0)

    def test_overlay_during_horizontal_swipe_aborts_without_action_input(self):
        driver = HorizontalVitalsDriver(overlay_after=1)
        result = runner.extract_full_profile(
            driver, make_config(max_scrolls=5)
        )
        self.assertEqual(result.screen_state, states.LIMIT_PROMPT)
        self.assertFalse(result.complete)
        self.assertTrue(result.profile.incomplete)
        self.assertEqual(result.scrolls, 1)
        self.assertEqual(driver.scroll_calls, 1)
        self.assertEqual(driver.input_calls, 0)
        self.assertEqual(driver.taps, [])


class TopResetTests(unittest.TestCase):
    def snapshots(self):
        top = scroll_snapshot(
            [*text_prompt_nodes("La cucina", "Sono curiosa e cucino.", y=700)],
            name="Sofia",
        )
        middle = scroll_snapshot(
            [
                *text_prompt_nodes("La cucina", "Sono curiosa e cucino.", y=200),
                *text_prompt_nodes("Secondo", "Sono secondo.", y=800),
            ],
            name="Sofia",
        )
        bottom = scroll_snapshot([], name="Sofia", include_name=False)
        return [top, middle, bottom]

    def test_scroll_gestures_scale_to_half_resolution_screen(self):
        snapshots = [
            scroll_snapshot(text_prompt_nodes("Primo", "Sono uno.", y=500), name="Sofia"),
            scroll_snapshot(
                [*text_prompt_nodes("Primo", "Sono uno.", y=200),
                 *text_prompt_nodes("Secondo", "Sono due.", y=500)],
                name="Sofia",
            ),
        ]
        driver = SequenceDriver(snapshots, screen_size=(540, 1200))
        result = runner.extract_full_profile(driver, make_config(max_scrolls=3))
        self.assertEqual(result.screen_state, states.DISCOVER_PROFILE)
        self.assertTrue(driver.swipes)
        # A downward-content swipe starts at 70.8% height and ends at 29.2%.
        first_start, first_end, duration = driver.swipes[0]
        self.assertEqual(first_start, (270, 850))
        self.assertEqual(first_end, (270, 350))
        self.assertEqual(duration, runner.SCROLL_DURATION_MS)

    def test_quick_top_scroll_scales_to_half_resolution_screen(self):
        snapshots = [
            scroll_snapshot(text_prompt_nodes("Primo", "Sono uno.", y=500), name="Sofia"),
            scroll_snapshot(text_prompt_nodes("Primo", "Sono uno.", y=200), name="Sofia"),
        ]
        driver = SequenceDriver(snapshots, start_index=1, screen_size=(540, 1200))
        result = runner.scroll_to_top(driver, make_config(max_scrolls=2))
        self.assertTrue(result.reached_top)
        self.assertTrue(driver.swipes)
        start, end, duration = driver.swipes[0]
        self.assertEqual(start, (270, 350))
        self.assertEqual(end, (270, 850))
        self.assertEqual(duration, runner.SCROLL_TOP_QUICK_DURATION_MS)

    def test_quick_top_does_not_stop_when_same_labels_shift_position(self):
        snapshots = [
            scroll_snapshot(text_prompt_nodes("Argomento", "Risposta", y=300), name="Sofia"),
            scroll_snapshot(text_prompt_nodes("Argomento", "Risposta", y=600), name="Sofia"),
            scroll_snapshot(text_prompt_nodes("Argomento", "Risposta", y=900), name="Sofia"),
        ]
        driver = SequenceDriver(snapshots, start_index=2)
        result = runner.scroll_to_top(driver, make_config(max_scrolls=5))
        self.assertTrue(result.reached_top)
        self.assertEqual(result.scrolls, 3)
        self.assertEqual(result.nodes, snapshots[0])

    def test_quick_top_reset_constants_are_fast_safe_downward_swipes(self):
        start = runner.SCROLL_TOP_QUICK_START
        end = runner.SCROLL_TOP_QUICK_END
        self.assertLess(
            runner.SCROLL_TOP_QUICK_DURATION_MS, runner.SCROLL_DURATION_MS
        )
        self.assertGreater(runner.SCROLL_TOP_QUICK_DURATION_MS, 0)
        self.assertEqual(start[0], end[0])
        self.assertEqual(start[0], runner.SCROLL_START[0])
        self.assertGreaterEqual(start[1], 700)
        self.assertLessEqual(end[1], 1700)
        self.assertGreaterEqual(end[1] - start[1], 900)

    def test_scroll_to_top_reaches_stable_top_from_bottom(self):
        snapshots = self.snapshots()
        driver = SequenceDriver(snapshots, start_index=2)
        result = runner.scroll_to_top(
            driver,
            make_config(settle_delay_sec=0.0),
        )
        self.assertTrue(result.reached_top)
        self.assertEqual(result.screen_state, states.DISCOVER_PROFILE)
        self.assertEqual(result.scrolls, 3)
        self.assertEqual(result.nodes, snapshots[0])
        self.assertEqual(driver.scroll_calls, 3)
        self.assertTrue(
            all(start[1] < end[1] for start, end, _ in driver.swipes)
        )
        self.assertTrue(
            all(
                duration_ms == runner.SCROLL_TOP_QUICK_DURATION_MS
                for _, _, duration_ms in driver.swipes
            )
        )
        self.assertEqual(driver.input_calls, 0)

    def test_quick_fling_top_reset_uses_fewer_gestures_and_dumps(self):
        class QuickFlingDriver(SequenceDriver):
            def _swipe(self, driver, start, end, duration_ms):
                if start[1] > end[1]:
                    self.index = min(self.index + 1, len(self.snapshots) - 1)
                elif duration_ms == runner.SCROLL_TOP_QUICK_DURATION_MS:
                    self.index = max(self.index - 2, 0)
                else:
                    self.index = max(self.index - 1, 0)
                self.nodes = list(self.snapshots[self.index])

        snapshots = self.snapshots()
        quick_driver = QuickFlingDriver(snapshots, start_index=2)
        quick_result = runner.scroll_to_top(
            quick_driver,
            make_config(settle_delay_sec=0.0),
            nodes=snapshots[2],
        )
        incremental_driver = SequenceDriver(snapshots, start_index=2)
        incremental_result = runner.scroll_to_top(
            incremental_driver,
            make_config(settle_delay_sec=0.0),
            nodes=snapshots[2],
        )

        self.assertTrue(quick_result.reached_top)
        self.assertEqual(quick_result.nodes, snapshots[0])
        self.assertEqual(quick_result.scrolls, 2)
        self.assertEqual(quick_driver.dump_calls, 2)
        self.assertLess(quick_result.scrolls, incremental_result.scrolls)
        self.assertLess(quick_driver.dump_calls, incremental_driver.dump_calls)
        self.assertEqual(quick_driver.input_calls, 0)

    def test_scroll_to_top_confirms_when_already_at_top(self):
        snapshots = self.snapshots()
        driver = SequenceDriver(snapshots, start_index=0)
        result = runner.scroll_to_top(
            driver, make_config(settle_delay_sec=0.0)
        )
        self.assertTrue(result.reached_top)
        self.assertEqual(result.nodes, snapshots[0])
        self.assertEqual(result.scrolls, 1)
        self.assertEqual(driver.scroll_calls, 1)
        self.assertEqual(
            driver.swipes[0][2], runner.SCROLL_TOP_QUICK_DURATION_MS
        )
        self.assertEqual(driver.input_calls, 0)

    def test_extract_with_ensure_top_recovers_top_prompts_from_bottom(self):
        driver = SequenceDriver(self.snapshots(), start_index=2)
        result = runner.extract_full_profile(
            driver,
            make_config(max_scrolls=5),
            ensure_top=True,
        )
        self.assertTrue(result.complete)
        self.assertTrue(result.top_reached)
        self.assertEqual(
            [prompt.topic for prompt in result.profile.prompts],
            ["La cucina", "Secondo"],
        )
        self.assertIn("Sono curiosa e cucino.", result.profile.visible_text)
        self.assertEqual(driver.input_calls, 0)

    def test_overlay_during_top_reset_aborts_without_action_input(self):
        driver = SequenceDriver(self.snapshots(), start_index=2)

        def on_swipe(driver, start, end, duration_ms):
            driver.nodes = limit_nodes()

        driver.on_swipe = on_swipe
        result = runner.extract_full_profile(
            driver,
            make_config(),
            ensure_top=True,
        )
        self.assertEqual(result.screen_state, states.LIMIT_PROMPT)
        self.assertFalse(result.complete)
        self.assertEqual(result.scrolls, 1)
        self.assertEqual(driver.scroll_calls, 1)
        self.assertEqual(
            driver.swipes[0][2], runner.SCROLL_TOP_QUICK_DURATION_MS
        )
        self.assertEqual(driver.input_calls, 0)

    def test_top_reset_that_never_stabilizes_reports_failure(self):
        class EndlessDriver(FakeDriver):
            def __init__(self):
                super().__init__(
                    scroll_snapshot(
                        text_prompt_nodes("Iniziale", "Sono qui.", y=700),
                        name="Sofia",
                    ),
                    on_swipe=self._swipe,
                )
                self.count = 0

            def _swipe(self, driver, start, end, duration_ms):
                self.count += 1
                driver.nodes = scroll_snapshot(
                    text_prompt_nodes(
                        f"Topic {self.count}", "Sono qui.", y=700
                    ),
                    name="Sofia",
                )

        driver = EndlessDriver()
        result = runner.extract_full_profile(
            driver,
            make_config(max_scrolls=2),
            ensure_top=True,
        )
        self.assertFalse(result.top_reached)
        self.assertFalse(result.complete)
        self.assertEqual(
            {duration_ms for _, _, duration_ms in driver.swipes},
            {runner.SCROLL_TOP_QUICK_DURATION_MS},
        )
        self.assertEqual(driver.input_calls, 0)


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


class ProfilePhotoScreenshotDriver(FakeDriver):
    def __init__(
        self,
        nodes,
        *,
        png_bytes: bytes | None = None,
        error: Exception | None = None,
    ) -> None:
        super().__init__(nodes)
        self.png_bytes = (
            sample_screenshot_png() if png_bytes is None else png_bytes
        )
        self.error = error

    def screenshot(self, path) -> str:
        target = Path(path)
        self.screenshots.append(str(target))
        if self.error is not None:
            raise self.error
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.png_bytes)
        return str(target)


class ProfilePhotoExtractionTests(unittest.TestCase):
    def photo_snapshot(self):
        return scroll_snapshot(
            [
                Node(
                    desc="Sofia's photo",
                    bounds=(2, 2, 14, 14),
                    center=(8, 8),
                )
            ],
            name="Sofia",
        )

    def test_profile_photo_capture_is_opt_in(self):
        driver = ProfilePhotoScreenshotDriver(self.photo_snapshot())
        result = runner.extract_full_profile(
            driver, make_config(max_scrolls=1), capture_photos=True
        )
        self.assertIsNone(result.profile_photo_png)
        self.assertEqual(driver.screenshots, [])

    def test_profile_photo_is_captured_once_after_top_confirmation(self):
        driver = ProfilePhotoScreenshotDriver(self.photo_snapshot())
        result = runner.extract_full_profile(
            driver,
            make_config(max_scrolls=2),
            capture_profile_photo=True,
        )
        self.assertIsNotNone(result.profile_photo_png)
        self.assertTrue(result.profile_photo_png.startswith(b"\x89PNG"))
        self.assertEqual(
            struct.unpack(">II", result.profile_photo_png[16:24]),
            (256, 256),
        )
        self.assertEqual(len(driver.screenshots), 1)
        self.assertFalse(Path(driver.screenshots[0]).exists())
        self.assertFalse(Path(driver.screenshots[0]).parent.exists())
        self.assertEqual(driver.input_calls, 0)

    def test_thumbnail_does_not_change_scroll_actions(self):
        enabled_driver = ProfilePhotoScreenshotDriver(self.photo_snapshot())
        disabled_driver = ProfilePhotoScreenshotDriver(self.photo_snapshot())
        runner.extract_full_profile(
            enabled_driver,
            make_config(max_scrolls=2),
            capture_profile_photo=True,
        )
        runner.extract_full_profile(
            disabled_driver, make_config(max_scrolls=2)
        )
        self.assertEqual(enabled_driver.swipes, disabled_driver.swipes)
        self.assertEqual(enabled_driver.taps, disabled_driver.taps)
        self.assertEqual(enabled_driver.keys, disabled_driver.keys)
        self.assertEqual(enabled_driver.typed, disabled_driver.typed)

    def test_photo_card_found_in_later_snapshot(self):
        first = scroll_snapshot(
            text_prompt_nodes("Primo", "Sono qui.", y=700), name="Sofia"
        )
        second = scroll_snapshot(
            [
                *text_prompt_nodes("Primo", "Sono qui.", y=700),
                Node(
                    desc="Sofia's photo",
                    bounds=(2, 2, 14, 14),
                    center=(8, 8),
                ),
            ],
            name="Sofia",
        )
        driver = ProfilePhotoScreenshotDriver(first)
        driver.on_swipe = lambda drv, start, end, duration: setattr(
            drv, "nodes", second if start[1] > end[1] else first
        )
        result = runner.extract_full_profile(
            driver,
            make_config(max_scrolls=2),
            capture_profile_photo=True,
        )
        self.assertIsNotNone(result.profile_photo_png)
        self.assertEqual(len(driver.screenshots), 1)
        self.assertEqual(driver.input_calls, 0)

    def test_no_photo_card_captures_nothing(self):
        driver = ProfilePhotoScreenshotDriver(
            scroll_snapshot(
                text_prompt_nodes("Primo", "Sono qui.", y=700),
                name="Sofia",
            )
        )
        result = runner.extract_full_profile(
            driver,
            make_config(max_scrolls=1),
            capture_profile_photo=True,
        )
        self.assertIsNone(result.profile_photo_png)
        self.assertEqual(driver.screenshots, [])
        self.assertEqual(driver.input_calls, 0)

    def test_screenshot_or_png_failure_is_swallowed(self):
        for label, kwargs in (
            ("screenshot raises", {"error": OSError("adb failed")}),
            ("invalid png", {"png_bytes": b"\x89PNG-dummy"}),
        ):
            with self.subTest(label=label):
                driver = ProfilePhotoScreenshotDriver(
                    self.photo_snapshot(), **kwargs
                )
                result = runner.extract_full_profile(
                    driver,
                    make_config(max_scrolls=1),
                    capture_profile_photo=True,
                )
                self.assertIsNone(result.profile_photo_png)
                self.assertEqual(result.profile.name, "Sofia")
                self.assertEqual(len(driver.screenshots), 1)
                self.assertFalse(Path(driver.screenshots[0]).exists())
                self.assertEqual(driver.input_calls, 0)


class ConfigMaxScrollsTests(unittest.TestCase):
    def base_config(self):
        return {
            "qualification": {
                "model": "opencode-go/deepseek-v4.1-flash",
                "timeout_sec": 20.0,
            },
            "compatibility": {
                "model": "opencode-go/deepseek-v4.1-flash",
                "timeout_sec": 20.0,
                "soft": [],
            },
            "sender": sender_persona_payload(),
            "openers": opener_examples_payload(),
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

    def test_default_max_horizontal_scrolls(self):
        config = runner.config_from_dict(self.base_config())
        self.assertEqual(config.max_horizontal_scrolls, 16)

    def test_override_max_horizontal_scrolls(self):
        data = self.base_config()
        data["max_horizontal_scrolls"] = 4
        config = runner.config_from_dict(data)
        self.assertEqual(config.max_horizontal_scrolls, 4)

    def test_invalid_max_horizontal_scrolls_rejected(self):
        for bad in (-1, 1.5, "3", True):
            with self.subTest(bad=bad):
                data = self.base_config()
                data["max_horizontal_scrolls"] = bad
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
