"""回归验证：检查更新时保持当前页面，浮层可关闭。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from checkin_assistant import APP_VERSION, runtime
from checkin_assistant.main_window import MainWindow
from checkin_assistant.store import Settings


class VersionPopoverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = Settings(data_dir=Path(directory.name), write_pointer=False)
        settings.set("check_update_on_start", False)
        runtime.init(settings)
        self.window = MainWindow(settings)
        self.addCleanup(self.window.scheduler.stop)
        self.addCleanup(self.window.hide)
        self.window.show()
        self.app.processEvents()

    def test_version_chip_opens_over_current_page_and_escape_closes(self):
        self.window.navigate_to("runs")
        manager = self.window.update_manager
        manager._on_check_done(True, {"version": APP_VERSION}, "")
        QTest.mouseClick(self.window.version_chip, Qt.MouseButton.LeftButton)
        popup = self.window.version_popover
        self.assertTrue(popup.isVisible())
        self.assertIs(self.window.stack.currentWidget(), self.window.runs_page)
        self.assertEqual(popup.badge.text(), "已是最新")

        QTest.keyClick(popup, Qt.Key.Key_Escape)
        self.assertFalse(popup.isVisible())
        self.assertIs(self.window.stack.currentWidget(), self.window.runs_page)

    def test_new_release_marks_chip_without_opening_popup(self):
        self.window.navigate_to("tasks")
        self.window.update_manager._on_check_done(True, {"version": "99.0.0"}, "")
        self.assertEqual(self.window.version_chip.property("update"), "true")
        self.assertFalse(self.window.version_popover.isVisible())
        self.assertIs(self.window.stack.currentWidget(), self.window.tasks_page)


    def test_rollback_loads_only_when_expanded_and_resets_on_reopen(self):
        manager = self.window.update_manager
        manager._on_check_done(True, {"version": APP_VERSION}, "")
        popup = self.window.version_popover
        with patch.object(manager, "load_history") as load:
            self.window.version_chip.click()
            self.assertFalse(popup.rollback_panel.isVisible())
            load.assert_not_called()
            popup.rollback_toggle.click()
            load.assert_called_once()
            manager._on_history_done([{"version": "1.4.0", "published_at": "2026-12-31"}], "")
            self.assertTrue(popup.rollback_panel.isVisible())
            self.assertEqual(popup.rollback_list.count(), 1)
            self.assertFalse(popup.rollback_button.isEnabled())
            popup.rollback_list.setCurrentRow(0)
            self.assertEqual(popup._selected_rollback(), "1.4.0")
            popup.hide()
            self.window.version_chip.click()
            self.assertFalse(popup.rollback_panel.isVisible())
            popup.hide()


if __name__ == "__main__":
    unittest.main()
