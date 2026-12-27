"""About opens without network access or changes to the workspace."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSysInfo, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QPushButton

from studio.about import AboutDialog, TipPreview
from studio.options import Options
from studio.updates import REPO, VERSION
from studio.window import Window


def find_button(widget, name):
    return next(button for button in widget.findChildren(QPushButton) if button.text() == name)


class AboutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with patch.object(Window, "poll"):
            self.w = Window(directory=Path(temp.name))
        self.w.timer.stop()
        self.w.resize(740, 480)
        self.w.show()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.w.close()
        for pool in self.w.jobs.workers.values():
            pool.shutdown(wait=True)
        self.w.deleteLater()
        self.app.processEvents()

    def test_author_project_and_feedback_destinations(self):
        dialog = AboutDialog(self.w)
        dialog.show()
        labels = [label.text() for label in dialog.findChildren(QLabel)]
        self.assertIn("v" + VERSION, labels)
        self.assertTrue(any(QSysInfo.currentCpuArchitecture() in text for text in labels))
        self.assertLess(dialog.width(), self.w.width())
        self.assertLess(dialog.height(), self.w.height())
        with patch("studio.about.QDesktopServices.openUrl", return_value=True) as launch:
            launch.assert_not_called()
            for title, path in [("JellyDang", "JellyDang"), (REPO, REPO), ("反馈问题", REPO + "/issues")]:
                find_button(dialog, title).click()
                self.assertEqual(launch.call_args.args[0].toString(), "https://github.com/" + path)
        dialog.reject()

    def test_license_matches_repository_and_opens_offline(self):
        dialog = AboutDialog(self.w)
        dialog.show()
        seen = []

        def read_license():
            view = self.app.activeModalWidget()
            if view:
                body = view.findChild(QPlainTextEdit)
                if body:
                    seen.append((body.isReadOnly(), body.toPlainText()))
                view.reject()

        with patch("studio.about.QDesktopServices.openUrl") as browser:
            QTimer.singleShot(20, read_license)
            find_button(dialog, "使用协议").click()
            browser.assert_not_called()
        original = Path(__file__).resolve().parents[1] / "LICENSE"
        self.assertEqual(seen, [(True, original.read_text(encoding="utf-8"))])
        self.assertTrue(dialog.isVisible())
        dialog.reject()

    def test_home_close_does_not_check_for_updates(self):
        with patch.object(self.w.updater, "show_updates") as check:
            QTimer.singleShot(10, lambda: self.app.activeModalWidget().reject())
            find_button(self.w.waiting, "关于").click()
            check.assert_not_called()
            self.assertIs(self.w.pages.currentWidget(), self.w.waiting)

    def test_settings_check_uses_existing_updater_and_preserves_edits(self):
        settings = Options(self.w)
        settings.show()
        settings.volume.setValue(22)
        with patch.object(self.w.updater, "show_updates") as check:
            QTimer.singleShot(10, lambda: find_button(self.app.activeModalWidget(), "检查更新").click())
            find_button(settings, "关于").click()
            check.assert_called_once_with()
        self.assertTrue(settings.isVisible())
        self.assertEqual(settings.volume.value(), 22)
        settings.reject()

    def test_tip_scrolls_and_enlarges_without_opening_a_link(self):
        dialog = AboutDialog(self.w)
        dialog.show()
        self.app.processEvents()
        self.assertFalse(dialog.tip_image.isNull())
        scroll = dialog.scroll.verticalScrollBar()
        self.assertGreater(scroll.maximum(), 0)
        footer = find_button(dialog, "检查更新")
        position = footer.mapTo(dialog, footer.rect().center())
        scroll.setValue(scroll.maximum())
        self.assertEqual(footer.mapTo(dialog, footer.rect().center()), position)
        self.assertTrue(dialog.tip_button.visibleRegion().contains(dialog.tip_button.rect().center()))
        previews = []

        def inspect_preview():
            preview = self.app.activeModalWidget()
            if preview:
                previews.append(preview)
                preview.reject()

        with patch("studio.about.QDesktopServices.openUrl") as launch:
            QTimer.singleShot(20, inspect_preview)
            dialog.tip_button.click()
            launch.assert_not_called()
        self.assertIsInstance(previews[0], TipPreview)
        picture = next(w for w in previews[0].findChildren(QLabel) if w.accessibleName() == "微信收款码")
        self.assertGreater(picture.pixmap().width(), dialog.tip_button.iconSize().width())
        self.assertTrue(dialog.isVisible())
        self.assertEqual(scroll.value(), scroll.maximum())
        dialog.reject()

    def test_missing_tip_image_keeps_about_usable(self):
        with patch("studio.about.TIP_IMAGE", self.w.data / "missing.jpg"):
            dialog = AboutDialog(self.w)
        dialog.show()
        self.assertTrue(dialog.tip_image.isNull())
        self.assertFalse(hasattr(dialog, "tip_button"))
        self.assertTrue(find_button(dialog, "检查更新").isEnabled())
        dialog.reject()
