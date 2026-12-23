from __future__ import annotations

import unittest

from hinge_auto import dnd, ui
from tests.fixtures import FakeDriver


class DndGuardTests(unittest.TestCase):
    def test_enables_total_silence_and_restores_previous_filter(self):
        for previous in (0, 1, 3):
            with self.subTest(previous=previous):
                driver = FakeDriver(zen_mode=previous)
                with dnd.DndGuard(driver):
                    self.assertEqual(driver.zen_mode, dnd.TOTAL_SILENCE_ZEN_MODE)
                self.assertEqual(driver.zen_mode, previous)
                self.assertEqual(driver.zen_mode_history, [previous, 2, previous])
                self.assertEqual(driver.zen_mode_reads, 1)

    def test_already_total_silence_is_left_unchanged(self):
        driver = FakeDriver(zen_mode=dnd.TOTAL_SILENCE_ZEN_MODE)
        guard = dnd.DndGuard(driver)
        with guard:
            self.assertEqual(driver.zen_mode, 2)
        self.assertFalse(guard.changed)
        self.assertEqual(driver.zen_mode, 2)
        self.assertEqual(driver.zen_mode_history, [2])
        self.assertEqual(driver.zen_mode_reads, 1)

    def test_restores_previous_filter_after_body_exception(self):
        driver = FakeDriver(zen_mode=0)
        with self.assertRaises(RuntimeError):
            with dnd.DndGuard(driver):
                self.assertEqual(driver.zen_mode, 2)
                raise RuntimeError("run failed")
        self.assertEqual(driver.zen_mode, 0)
        self.assertEqual(driver.zen_mode_history, [0, 2, 0])

    def test_read_failure_reports_clear_error_without_changing_state(self):
        driver = FakeDriver(zen_mode=0)
        driver.fail_get_zen_mode = ui.AdbError("adb shell failed")
        with self.assertRaises(ui.AdbError) as ctx:
            with dnd.DndGuard(driver):
                self.fail("body must not run")  # pragma: no cover
        message = str(ctx.exception)
        self.assertIn("Do Not Disturb", message)
        self.assertIn("adb shell failed", message)
        self.assertEqual(driver.zen_mode_history, [0])

    def test_set_failure_reports_clear_error_without_restore_attempt(self):
        driver = FakeDriver(zen_mode=1)
        driver.fail_set_zen_mode = ui.AdbError("permission denied")
        with self.assertRaises(ui.AdbError) as ctx:
            with dnd.DndGuard(driver):
                self.fail("body must not run")  # pragma: no cover
        message = str(ctx.exception)
        self.assertIn("enable phone Do Not Disturb", message)
        self.assertIn("permission denied", message)
        self.assertEqual(driver.zen_mode, 1)
        self.assertEqual(driver.zen_mode_history, [1])

    def test_restore_failure_reports_clear_error(self):
        driver = FakeDriver(zen_mode=0)
        guard = dnd.DndGuard(driver)
        with self.assertRaises(ui.AdbError) as ctx:
            with guard:
                driver.fail_set_zen_mode = ui.AdbError("restore denied")
        message = str(ctx.exception)
        self.assertIn("failed to restore phone Do Not Disturb state", message)
        self.assertIn("zen_mode 0", message)
        self.assertIn("restore denied", message)
        self.assertEqual(driver.zen_mode, 2)
        self.assertEqual(driver.zen_mode_history, [0, 2])


if __name__ == "__main__":
    unittest.main()
