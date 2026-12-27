"""Exercise reclassification with Qt input and disposable files only."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QListWidget

from studio.library import DEMO, Library, Media, Store, demo_library
from studio.local import LocalFolder
from studio.window import Window


class LibraryTests(unittest.TestCase):
    def test_fixed_keys_reserve_slots(self):
        lib = demo_library()
        a, b, c = lib.albums[:3]
        lib.bind(c, "1")
        lib.bind(b, "")
        self.assertEqual(lib.album_keys()[a], "2")
        self.assertEqual(lib.album_keys()[b], "")
        lib.pin(a)
        lib.reorder(b, a, False)
        self.assertEqual(lib.album_keys()[c], "1")
        for key in ("S", "F", "1", "AB"):
            with self.assertRaises(ValueError):
                lib.bind(a, key)
        lib.bind(c, None)
        self.assertEqual(lib.album_keys()[a], "1")

    def test_original_album_requires_explicit_source(self):
        lib = demo_library()
        item = lib.items["p11"]
        a, b = lib.albums[:2]
        for folder, sources in ((b, ()), (b, (b,)), (a, (a,))):
            with self.assertRaises(ValueError):
                lib.perform(item, folder, sources=sources)
        self.assertEqual(lib.perform(item, b, sources=(a,))[1].folder, b)

    def test_ordering(self):
        lib = Library(
            [Media("v1", "A2", "a10.mov", 10, 5, 1, 500), Media("p1", "A11", "a2.jpg", 20, 2, 3)], []
        )
        for field, first in zip(
            ("name", "format", "size", "folder", "duration", "taken", "modified"),
            ("v1", "v1", "p1", "p1", "v1", "p1", "v1"),
        ):
            lib.sort_items(field)
            self.assertEqual(lib.order[0], first, field)
            self.assertEqual(lib.rank[first], 0)


class ClassifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.w = w = Window(True, self.base)
        w.timer.stop()
        w.show()
        w.alert = Mock()
        self.addCleanup(self.cleanup)
        self.a, self.b, self.c = w.lib.albums[:3]
        self.wait(lambda: w.ready)

    def cleanup(self):
        self.w.close()
        for pool in self.w.jobs.workers.values():
            pool.shutdown(wait=True)
        self.w.deleteLater()
        QTest.qWait(5)

    def wait(self, check):
        for _ in range(350):
            if check():
                return
            QTest.qWait(12)
        self.fail(f"timeout {self.w.status.text()} {self.w.alert.call_args}")

    def test_multi_source_no_repeat_and_undo(self):
        w = self.w
        w.filter(1)
        w.select("p3")
        w.set_sources([self.a, self.b])
        self.wait(lambda: w.ready)
        self.assertEqual(len(w.queue), 2)
        w.assign(self.a)
        self.assertFalse(w.lib.history)
        w.assign(self.b)
        self.wait(lambda: not w.busy)
        w.sort("name", False)
        self.assertEqual([m.key for m in w.queue], ["p12"])
        w.revert()
        self.wait(lambda: not w.busy)
        self.assertEqual(len(w.queue), 2)
        w.escape()
        self.assertEqual((w.key, w.mode), ("p3", 1))

    def test_source_dialog_and_readonly_browse(self):
        w = self.w
        w.browse(self.a)
        w.assign(self.b)
        self.assertFalse(w.lib.history)
        w.choose_sources()
        self.assertEqual(w.source_albums, {self.b})

        def choose():
            dlg = self.app.activeModalWidget()
            dlg.findChild(QListWidget).item(0).setCheckState(Qt.CheckState.Checked)
            dlg.findChild(QCheckBox).setChecked(True)
            dlg.accept()

        QTimer.singleShot(25, choose)
        w.choose_sources()
        self.assertEqual(w.source_albums, {self.a, self.b})
        self.assertEqual(len(w.queue), 13)
        self.assertFalse(w.lib.history)
        w.multi(True)
        w.rail.marked.update(("p0", "p11"))
        w.assign(self.a)
        self.assertFalse(w.lib.history)

    def test_custom_key_and_search(self):
        w = self.w

        def bind():
            dlg = self.app.activeModalWidget()
            combo = dlg.findChild(QComboBox)
            combo.setCurrentIndex(combo.findData("K"))
            dlg.accept()

        QTimer.singleShot(25, bind)
        w.bind_key(self.b)
        w.activateWindow()
        w.search.setFocus()
        self.wait(w.search.hasFocus)
        QTest.keyClick(w.search, Qt.Key.Key_K)
        self.assertFalse(w.lib.history)
        w.search.clear()
        w.search.clearFocus()
        w.lib.pin(self.c)
        w.albums()
        QTest.keyClick(w, Qt.Key.Key_K)
        self.wait(lambda: not w.busy)
        self.assertEqual(w.lib.items["p0"].folder, self.b)

    def drag(self, preview=False, cancel=False, row=0):
        w = self.w
        view = w.photo if preview else w.rail.viewport()
        start = view.rect().center() if preview else w.rail.visualRect(w.rail.rows.index(row)).center()
        end = w.alist.viewport().mapToGlobal(w.alist.visualRect(w.alist.rows.index(0)).center())
        pos = view.mapFromGlobal(end)
        button = Qt.MouseButton.LeftButton
        QTest.mousePress(view, button, pos=start)
        ev = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(pos),
            QPointF(end),
            Qt.MouseButton.NoButton,
            button,
            Qt.KeyboardModifier.NoModifier,
        )
        self.app.sendEvent(view, ev)
        self.assertEqual(w.alist.drop_target, self.a)
        if cancel:
            w.escape()
        QTest.mouseRelease(view, button, pos=pos)
        self.wait(lambda: not w.busy)
        self.assertIsNone(w.alist.drop_target)

    def test_drag_cancel_then_preview(self):
        self.drag(cancel=True)
        self.assertFalse(self.w.lib.history)
        self.drag(preview=True)
        self.assertEqual(self.w.lib.items["p0"].folder, self.a)

    def test_drag_unready_thumbnail_never_moves_previous_photo(self):
        w = self.w
        w.filter(1)
        self.wait(lambda: w.ready)
        w.cache.pop(("p2", False), None)
        QTimer.singleShot(5, lambda: self.app.activeModalWidget().reject())
        self.drag(row=1)
        self.assertFalse(w.lib.history)
        self.assertEqual(w.key, "p2")
        self.wait(lambda: w.ready)
        w.select("p0")
        w.cache.pop(("p2", False), None)
        self.drag(row=1)
        self.assertEqual(w.lib.items["p2"].folder, self.a)
        self.assertEqual(w.lib.items["p0"].folder, "DCIM/Camera")

    def test_folder_sort_after_move(self):
        w = self.w
        w.sort("folder", False)
        w.set_sources([self.a], True)
        w.select("p0")
        self.wait(lambda: w.ready)
        w.assign(self.a)
        self.wait(lambda: not w.busy)
        w.browse(self.a)
        self.assertEqual([m.name for m in w.queue], ["00.jpg", "01.jpg"])

    def test_drag_thumbnail_batch(self):
        w = self.w
        w.multi(True)
        w.rail.marked.update(("p0", "p2"))
        self.drag()
        self.assertEqual(len(w.lib.last_action()), 2)
        self.assertEqual(w.lib.items["p2"].folder, self.a)
        w.revert()
        self.wait(lambda: not w.busy)
        self.assertEqual(len(w.queue), 11)

    def test_local_chain_restart_and_undo(self):
        w = self.w
        root = self.base / "素材"
        for folder in "ABC":
            (root / folder).mkdir(parents=True)
        file = root / "A" / "照片 1.jpg"
        shutil.copyfile(DEMO / "01.jpg", file)
        db = self.base / "test.db"
        Store(db, LocalFolder(root).device).save({"albums": list("ABC")})
        w.start(LocalFolder(root).load(db))
        w.lib.bind("C", "K")
        w.sort("name", False)
        for src, dst in (("A", "B"), ("B", "C")):
            w.set_sources([src])
            self.wait(lambda: w.ready)
            w.assign(dst)
            self.wait(lambda: not w.moves and not w.busy)
            self.assertTrue((root / dst / file.name).exists())
            self.assertFalse(w.groups[src])
        w.save()
        w.start(LocalFolder(root).load(db))
        self.assertFalse(w.source_albums)
        self.assertEqual((w.lib.sort_field, w.desc, w.by_key["K"]), ("name", False, "C"))
        self.assertEqual(len(w.lib.history), 2)
        for dst in "BA":
            w.revert()
            self.wait(lambda: not w.busy)
            self.assertEqual((root / dst / file.name).read_bytes(), (DEMO / "01.jpg").read_bytes())
        self.assertEqual(list(root.rglob("*.jpg")), [file])
