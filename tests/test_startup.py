"""Regression tests for the single-instance guard used before showing the window."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication

import main


class StartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "data"
        self.lockfile = self.root / "app.lock"

    def test_normal_launch_shows_connection_page_and_can_reopen(self):
        seen = []

        def check_window():
            for window in self.app.topLevelWidgets():
                if isinstance(window, main.Window) and window.isVisible():
                    seen.append((window.pages.currentWidget() == window.waiting, self.lockfile.exists()))
                    window.close()
            self.app.exit(0)

        with patch("sys.argv", ["main.py"]), patch.object(main.Window, "poll"):
            for _ in range(2):
                QTimer.singleShot(50, check_window)
                self.assertEqual(main.run(self.app, self.root), 0)
                self.assertFalse(self.lockfile.exists())
        self.assertEqual(seen, [(True, True), (True, True)])

    def test_connection_title_when_opened_and_after_disconnect(self):
        with patch.object(main.Window, "poll"):
            window = main.Window(directory=self.root)
            self.addCleanup(window.close)
            self.assertEqual(window.title.text(), "连接你的手机")
            window.title.setText("正在读取手机相册")
            window.disconnect()
            self.assertEqual(window.title.text(), "连接你的手机")

    def test_self_test_and_normal_start_both_respect_existing_lock(self):
        self.root.mkdir()
        owner = QLockFile(str(self.lockfile))
        self.assertTrue(owner.tryLock(0))
        try:
            with patch.object(main.QMessageBox, "information") as message, patch.object(main, "Window") as window:
                self.assertEqual(main.run(self.app, self.root), 1)
                self.assertEqual(main.run(self.app, self.root, testing=True), 1)
                message.assert_called_once()
                window.assert_not_called()
        finally:
            owner.unlock()
