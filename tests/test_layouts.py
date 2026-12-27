"""Exercise the actual Qt workspace with isolated preferences and the bundled examples."""

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from studio.layout_dialogs import Appearance, LayoutManager
from studio.layouts import CLASSIC, EDGES, PRESETS, Layout, LayoutBook
from studio.options import Preferences
from studio.window import Window
from studio.workspace import Grip


def wait(ms=25):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class LayoutSettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefs = Preferences(Path(tmp.name))

    def test_classic_migration_and_corrupt_values(self):
        self.prefs.left = 240
        self.assertEqual(LayoutBook(self.prefs).current("local"), Layout(aw=240))
        self.prefs.left = 0
        for invalid in ("bad", "null", '{"last":{"local":{"columns":40,"albums":"right"}}}'):
            self.prefs.settings.setValue("layouts/v1", invalid)
            self.assertEqual(LayoutBook(self.prefs).current("local"), Layout())
        self.assertEqual(Layout.read({"cover": -5, "locked": "false", "ratio": []}), Layout())

    def test_each_source_restores_independently(self):
        book = LayoutBook(self.prefs)
        book.save("phone", PRESETS["底部胶片"])
        book.save("local", PRESETS["多列网格"])
        updated = LayoutBook(self.prefs)
        self.assertEqual(updated.current("phone"), PRESETS["底部胶片"])
        self.assertEqual(updated.current("local"), PRESETS["多列网格"])
        self.assertEqual(updated.current("demo"), Layout())

    def test_save_rename_clone_default_delete(self):
        book = LayoutBook(self.prefs)
        custom = Layout(album_style="large", columns=4, locked=True)
        book.put("收藏", custom)
        for invalid in ("收藏", CLASSIC, " ", "a" * 29):
            with self.assertRaises(ValueError):
                book.put(invalid, custom)
        book.default = "收藏"
        book.restore = False
        book.put("照片", custom, "收藏")
        book.put("副本", book.get("照片"))
        other = LayoutBook(self.prefs)
        self.assertEqual(other.current("phone"), custom)
        self.assertEqual(other.default, "照片")
        other.remove("照片")
        self.assertEqual(other.default, CLASSIC)
        self.assertEqual(other.get("副本"), custom)

    def test_docking_never_overlaps(self):
        for a in EDGES:
            for m in EDGES:
                if a == m:
                    continue
                original = Layout(albums=a, media=m)
                for key in ("albums", "media", "preview"):
                    for edge in EDGES:
                        new = original.dock(key, edge)
                        self.assertNotEqual(new.albums, new.media)
                        if key != "preview":
                            self.assertEqual(getattr(new, key), edge)


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = w = Window(True, Path(tmp.name))
        w.timer.stop()
        w.show()
        self.addCleanup(self.cleanup)
        for _ in range(100):
            wait(15)
            if w.ready:
                break
        self.assertTrue(w.ready)

    def cleanup(self):
        self.w.close()
        for pool in self.w.jobs.workers.values():
            pool.shutdown(wait=True)
        self.w.deleteLater()
        wait(5)

    def test_default_and_responsive_templates(self):
        w = self.w
        self.assertEqual(w.spec, Layout())
        self.assertEqual([w.split.widget(i) for i in range(3)], [w.left, w.middle, w.right])
        self.assertEqual(len(PRESETS), 7)
        for size in ((740, 480), (768, 1024), (1024, 640), (1366, 768), (1920, 1080)):
            w.resize(*size)
            for name, spec in PRESETS.items():
                if spec.immersive:
                    continue
                with self.subTest(name=name, size=size):
                    w.apply_layout(spec)
                    wait()
                    self.assertEqual(w.width(), size[0])
                    self.assertGreaterEqual(w.middle.width(), 384)
                    self.assertGreater(w.stage.height(), 65)
                    self.assertEqual(w.right.isVisible(), spec.show_media)
                    if spec.columns == 3:
                        rects = [w.rail.visualRect(w.rail.rows.index(i)) for i in range(3)]
                        n = 2 if size[0] < 800 else 3
                        self.assertEqual(sum(r.y() == 0 for r in rects), n, rects)
                    if spec.media == "bottom":
                        self.assertTrue(w.rail.strip)
                        self.assertEqual(w.right.width(), w.middle.width())
                    if spec.albums == "bottom":
                        self.assertTrue(w.alist.strip)
                        self.assertEqual(w.left.width(), w.width())

    def test_edit_drag_cancel_lock_and_commit(self):
        w = self.w
        w.resize(740, 480)
        w.edit_layout()
        wait()
        self.assertFalse(w.alist.isEnabled())
        w.assign(w.lib.albums[0])
        self.assertEqual(w.key, "p0")
        grip = w.grips["media"].findChild(Grip)
        target = w.outer_split.mapToGlobal(QPoint(350, w.outer_split.height() - 8))
        QTest.mousePress(grip, Qt.MouseButton.LeftButton)
        QTest.mouseMove(grip, grip.mapFromGlobal(target))
        self.assertTrue(w.drop_hint.isVisible())
        QTest.mouseRelease(grip, Qt.MouseButton.LeftButton, pos=grip.mapFromGlobal(target))
        self.assertEqual(w.spec.media, "bottom")
        w.toggle_panel("albums")
        self.assertFalse(w.left.isVisible())
        w.escape()
        self.assertEqual(w.spec, Layout())
        self.assertTrue(w.left.isVisible())
        w.edit_layout()
        w.apply_layout(Layout(albums="top", media="bottom"))
        wait()
        self.assertGreater(w.stage.height(), 80)
        w.finish_edit(True)
        wait()
        self.assertGreater(w.stage.height(), 60)
        self.assertEqual(w.book.current("demo"), w.spec)
        w.apply_layout(replace(w.spec, locked=True))
        w.edit_layout()
        self.assertFalse(w.editing)
        self.assertFalse(w.split.handle(1).isEnabled())

    def test_views_keep_marks_queue_and_preview(self):
        w = self.w
        w.pick(2, Qt.KeyboardModifier.ControlModifier)
        w.photo.zoom(2)
        queue, cache, marks, key = w.queue, w.cache, set(w.rail.marked), w.key
        with patch.object(w, "stop_video") as stop:
            for spec in list(PRESETS.values())[:-1]:
                w.apply_layout(spec)
                wait()
                self.assertIs(w.queue, queue)
                self.assertIs(w.cache, cache)
                self.assertEqual(w.key, key)
                self.assertEqual(w.rail.marked, marks)
                self.assertEqual(w.photo.factor, 2)
            stop.assert_not_called()
        self.assertTrue(w.batch_hint.isVisible())

    def test_immersive_idle_and_playback(self):
        w = self.w
        w.select("v1")
        w.apply_layout(PRESETS["底部胶片"])
        url = w.player.source()
        self.assertFalse(url.isEmpty())
        with patch.object(w, "stop_video") as stop:
            w.immersive()
            wait()
            self.assertTrue(w.isFullScreen())
            self.assertFalse(w.header.isVisible())
            for _ in range(16):
                w.watch_pointer()
            self.assertFalse(w.left.isVisible())
            w.last_mouse = None
            w.watch_pointer()
            self.assertTrue(w.left.isVisible())
            w.escape()
            wait()
            self.assertFalse(w.isFullScreen())
            self.assertEqual(w.spec, PRESETS["底部胶片"])
            self.assertEqual(w.player.source(), url)
            stop.assert_not_called()

    def test_preview_changes_are_transactional(self):
        w = self.w
        dialog = Appearance(w)
        dialog.fields["columns"].setCurrentIndex(4)
        dialog.fields["info"].setCurrentIndex(2)
        self.assertTrue(w.name.isHidden())
        self.assertEqual(w.spec.columns, 4)
        self.assertEqual(w.book.current("demo"), Layout())
        dialog.reject()
        self.assertEqual(w.spec, Layout())
        dialog = Appearance(w)
        dialog.fields["filename"].setChecked(True)
        dialog.fields["thumb"].setValue(220)
        dialog.accept()
        self.assertEqual(w.book.current("demo"), Layout(filename=True, thumb=220))
        w.book.put("精选", w.spec)
        manager = LayoutManager(w)
        manager.make_default()
        self.assertFalse(w.book.restore)
        self.assertEqual(w.book.default, "精选")
        manager.reject()

    def test_browse_and_custom_cover(self):
        w = self.w
        album = w.lib.albums[0]
        w.browse(album)
        w.apply_layout(PRESETS["底部图集"])
        wait()
        self.assertTrue(w.back_btn.isVisible())
        self.assertFalse(w.manage_btn.isVisible())

        def choose():
            menu = w.findChild(QMenu)
            menu.setActiveAction(menu.actions()[2])
            QTest.keyClick(menu, Qt.Key.Key_Return)

        QTimer.singleShot(25, choose)
        QTimer.singleShot(500, w, lambda: [m.close() for m in w.findChildren(QMenu)])
        w.album_menu(album, QPoint())
        self.assertEqual(w.alist.covers[album].key, w.key)
        w.back_btn.click()
        self.assertIsNone(w.browsing)
        self.assertTrue(w.manage_btn.isVisible())
        w.apply_layout(Layout())
        self.assertFalse(w.back_btn.isVisible())
