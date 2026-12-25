import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.cache import Thumbnails
from studio.library import Library, Store, demo_library
from studio.options import Options, Preferences
from studio.preview import VideoBuffer
from studio.window import Window


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.root = Path(temp.name)
        self.addCleanup(temp.cleanup)

    def test_cache_reopens_invalidates_and_clears(self):
        item = demo_library().items["p2"]
        first = Thumbnails(self.root, 1)
        key = first.key("a", item)
        im = QImage(96, 65, QImage.Format.Format_RGB32)
        im.fill(Qt.GlobalColor.red)
        first.put(key, im, first.epoch)
        second = Thumbnails(self.root, 1)
        self.assertGreater(second.usage, 0)
        self.assertEqual(second.get(key).size(), im.size())
        self.assertIsNone(second.get(second.key("b", item)))
        self.assertIsNone(second.get(second.key("a", replace(item, modified=5))))
        second.configure(0)
        self.assertIsNone(second.get(key))
        old = second.epoch
        second.configure(1, clear=True)
        second.put(key, im, old)
        self.assertIsNone(second.get(key))
        self.assertEqual(Thumbnails(self.root, 1).usage, 0)

    def test_cache_evicts_old_not_recent(self):
        cache = Thumbnails(self.root, 1)
        im = QImage(96, 65, QImage.Format.Format_RGB32)
        im.fill(Qt.GlobalColor.green)
        cache.put("first", im, 0)
        cache.limit = cache.usage * 2 + 8
        cache.put("second", im, 0)
        cache.get("first")
        cache.put("third", im, 0)
        self.assertIsNone(cache.get("second"))
        self.assertIsNotNone(cache.get("third"))
        self.assertLessEqual(cache.usage, cache.limit)

    def test_video_segment_reuse(self):
        data = bytes(range(256)) * 15
        src = Mock()
        src.read.side_effect = lambda m, o, n: data[o : o + n]
        m = replace(demo_library().items["v1"], size=len(data))
        buf = VideoBuffer(src, capacity=3)
        buf.block = 1024
        buf.warm(m)
        self.assertEqual(src.read.call_count, 2)
        self.assertEqual(buf.read(m, 75, 916), data[75:991])
        self.assertEqual(buf.read(m, 3500, 300), data[3500:3800])
        self.assertEqual(src.read.call_count, 2)
        self.assertEqual(buf.read(m, 999, 80), data[999:1079])
        self.assertEqual(src.read.call_count, 3)
        buf.read(m, 2500, 10)
        self.assertEqual(len(buf.blocks), 3)

    def test_batch_journal_after_restart(self):
        source = Mock()
        source.move.side_effect = lambda a, b: b
        store = Store(self.root / "journal", "test")
        items = list(demo_library().items.values())[:4]
        path = "Pictures/整理"
        lib = Library(items, [path], source, store)
        store.save({"albums": [path], "pinned": [path]})
        for i, m in enumerate(items):
            batch = "group" if i else None
            lib.commit(m, lib.perform(m, path, batch=batch), batch=batch)
        fresh = Library(list(lib.items.values()), [path], source, store)
        self.assertEqual(fresh.pinned, {path})
        self.assertEqual(len(fresh.last_action()), 3)
        for _, before, after, _ in fresh.last_action():
            fresh.commit(after, fresh.perform(after, before.folder, True), True)
        self.assertEqual(len(fresh.last_action()), 1)
        self.assertEqual(len(fresh.groups()[1]), 3)

    def test_conflict_before_first_write(self):
        first = demo_library().items["p0"]
        second = replace(first, key="p98", folder="Download", name=first.name.upper())
        source = Mock()
        lib = Library([first, second], ["Pictures/目标"], source)
        with self.assertRaisesRegex(ValueError, "同名"):
            lib.preflight([(first, lib.albums[0]), (second, lib.albums[0])])
        source.move.assert_not_called()


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.w = w = Window(True, self.root)
        w.timer.stop()
        w.show()
        w.alert = Mock()
        self.addCleanup(self.cleanup)
        self.until(lambda: w.ready)

    def cleanup(self):
        self.w.close()
        for pool in self.w.jobs.workers.values():
            pool.shutdown(wait=True)
        self.w.deleteLater()
        wait(5)

    def until(self, fn):
        for _ in range(250):
            if fn():
                return
            wait(20)
        self.fail(f"timeout {self.w.status.text()} {self.w.alert.call_args}")

    def click(self, i, mod=Qt.KeyboardModifier.NoModifier):
        rail = self.w.rail
        idx = rail.rows.index(i)
        rail.scrollTo(idx)
        QTest.mouseClick(rail.viewport(), Qt.MouseButton.LeftButton, mod, rail.visualRect(idx).center())

    def test_control_shift_batch_undo(self):
        w = self.w
        self.click(2, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(w.rail.marked, {"p0", "p2"})
        self.click(4, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(w.rail.marked, {"p2", "p3", "p4"})
        w.assign(w.lib.albums[0])
        self.until(lambda: not w.busy)
        self.assertEqual((w.totals, w.key), ((8, 6, 2), "v5"))
        self.assertEqual(len(w.lib.last_action()), 3)
        self.assertEqual(w.count, 3)
        w.undo.click()
        self.until(lambda: not w.busy)
        self.assertEqual((w.totals, w.key), ((11, 9, 2), "p2"))
        self.assertEqual(w.count, 0)

    def test_select_all_filter_reset(self):
        w = self.w
        w.tabs[1].click()
        w.multi_btn.click()
        self.click(1)
        self.assertEqual(len(w.rail.marked), 1)
        w.pick_all.click()
        self.assertEqual(len(w.rail.marked), 9)
        w.tabs[2].click()
        self.assertFalse(w.rail.multi)
        self.assertFalse(w.rail.marked)
        w.all_items()
        w.assign(w.lib.albums[1])
        self.until(lambda: not w.busy)
        self.assertEqual(w.totals, (9, 9, 0))
        self.assertIsNone(w.key)
        w.revert()
        self.until(lambda: not w.busy)
        self.assertEqual(w.key, "v1")

    def test_partial_failure_does_not_claim_remaining(self):
        w = self.w
        w.all_items()
        perform = w.lib.perform

        def fail_second(item, *a, **kw):
            if item.key == "v1":
                raise ValueError("拒绝访问")
            return perform(item, *a, **kw)

        with patch.object(w.lib, "perform", side_effect=fail_second):
            w.assign(w.lib.albums[1])
            self.until(lambda: not w.busy)
        self.assertEqual(len(w.queue), 10)
        self.assertEqual(w.key, "v1")
        self.assertEqual(len(w.lib.history), 1)
        self.assertIn("1 / 11", w.alert.call_args.args[0])
        w.revert()
        self.until(lambda: not w.busy)
        self.assertEqual(w.key, "p0")

    def test_stop_before_first(self):
        w = self.w
        w.all_items()
        w.assign(w.lib.albums[0])
        w.cancel_btn.click()
        self.until(lambda: not w.busy)
        self.assertFalse(w.lib.history)
        self.assertEqual(len(w.queue), 11)

    def test_browse_returns_to_original_without_writes(self):
        w = self.w
        w.filter(1)
        self.click(2)
        before = w.key
        w.browse(w.lib.albums[2])
        self.assertEqual(len(w.queue), 1)
        w.assign(w.lib.albums[0])
        self.assertEqual(w.browsing, w.lib.albums[0])
        self.assertFalse(w.lib.history)
        self.assertFalse(w.undo.isEnabled())
        w.back_btn.click()
        self.assertEqual((w.mode, w.key), (1, before))
        self.assertFalse(w.browsing)

    def test_pin_drag_no_move(self):
        w = self.w
        p0, p1, p2 = w.lib.albums[:3]
        w.lib.pin(p2)
        w.ordered(p2)
        self.assertEqual(w.lib.albums[0], p2)
        rail = w.alist
        start = rail.visualRect(rail.rows.index(2)).center()
        end = rail.visualRect(rail.rows.index(1)).topLeft()
        end.setY(end.y() + 6)
        end.setX(52)
        QTest.mousePress(rail.viewport(), Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(rail.viewport(), end, 20)
        QTest.mouseRelease(rail.viewport(), Qt.MouseButton.LeftButton, pos=end)
        self.assertEqual(w.lib.albums[:3], [p2, p1, p0])
        self.assertFalse(w.busy)
        self.assertFalse(w.lib.history)
        w.lib.pin(p2)
        self.assertFalse(w.lib.pinned)

    def test_settings_and_splitter(self):
        w = self.w
        w.resize(1366, 768)
        wait(50)
        w.split.setSizes([300, 800, 258])
        w.store_widths()
        prefs = w.split.sizes()
        w.volume.setValue(37)
        w.toggle_sound()
        self.assertTrue(w.audio.isMuted())
        w.volume.setValue(38)
        self.assertFalse(w.audio.isMuted())
        d = Options(w)
        d.checks["animation"].setChecked(False)
        d.checks["preload"].setChecked(False)
        d.checks["autoplay"].setChecked(False)
        d.accept()
        fresh = Preferences(self.root)
        self.assertEqual(fresh.volume, 38)
        self.assertFalse(fresh.animation)
        self.assertEqual((fresh.left, fresh.right), (prefs[0], prefs[2]))
        w.resize(740, 480)
        wait(50)
        self.assertGreaterEqual(w.middle.width(), 384)
        w.resize(1366, 768)
        wait(50)
        self.assertEqual(w.split.sizes(), prefs)
        w.select("v1")
        self.until(lambda: w.ready)
        self.assertFalse(w.player.isPlaying())

    def test_album_menu_and_animation_switch(self):
        from PySide6.QtWidgets import QLabel, QMenu

        w = self.w
        original = w.lib.albums[1]

        def show_menu(row, action):
            def choose():
                menu = w.findChild(QMenu)
                if menu:
                    menu.setActiveAction(menu.actions()[action])
                    QTest.keyClick(menu, Qt.Key.Key_Return)

            QTimer.singleShot(25, choose)
            QTimer.singleShot(500, w, lambda: [m.close() for m in w.findChildren(QMenu)])
            QTest.mouseClick(
                w.alist.viewport(),
                Qt.MouseButton.RightButton,
                pos=w.alist.visualRect(w.alist.rows.index(row)).center(),
            )
            wait(10)

        show_menu(1, 1)
        self.assertEqual(w.lib.albums[0], original)
        self.assertIn(original, w.lib.pinned)
        show_menu(0, 0)
        self.assertEqual(w.browsing, original)
        self.assertFalse(w.lib.history)
        w.escape()
        self.until(lambda: w.ready)
        w.assign(original)
        self.until(lambda: not w.busy)
        self.assertIsNotNone(w.findChild(QLabel, "movingThumbnail"))
        wait(330)
        self.assertIsNone(w.findChild(QLabel, "movingThumbnail"))
        w.opts.animation = False
        self.until(lambda: w.ready)
        w.assign(original)
        self.until(lambda: not w.busy)
        self.assertIsNone(w.findChild(QLabel, "movingThumbnail"))
