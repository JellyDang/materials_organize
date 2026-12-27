"""Exercise the live-device code path without ADB or a phone."""

import os
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.layouts import PRESETS
from studio.library import DEMO, Library, Store, demo_library
from studio.preview import VideoBuffer
from studio.window import Window


class SlowPhone:
    sdk, skipped, label = 37, 0, "模拟手机"
    adb = Mock(serial="fake")

    def __init__(self):
        self.info = {"model": self.label, "coloros": "17", "android": "17"}
        self.release = threading.Event()
        self.calls = []
        self.fail = None
        self.files = {}

    def check(self, item, target):
        if item != self.files[item.key]:
            raise ValueError("素材已变更")

    def move(self, item, target):
        self.calls.append((item.key, target.folder))
        if not self.release.wait(timeout=8):
            raise TimeoutError("模拟设备超时")
        if self.fail == item.key:
            raise OSError("模拟断线")
        self.files[item.key] = target
        return target

    def read(self, item, offset, size):
        return (DEMO / item.name).read_bytes()[offset : offset + size]


class FastSortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.src = src = SlowPhone()
        demo = demo_library()
        items = [demo.items[k] for k in ("p0", "p2", "p3", "p4")]
        src.files = {m.key: m for m in items}
        store = Store(root / "test.db", "fake")
        self.a, self.b = demo.albums[:2]
        store.save({"albums": [self.a, self.b]})
        self.w = w = Window(True, root)
        w.timer.stop()
        w.show()
        w.alert = Mock()
        self.addCleanup(self.cleanup)
        w.start(Library(items, [self.a, self.b], src, store))
        self.wait(lambda: w.ready and ("p2", False) in w.cache)

    def wait(self, test):
        for _ in range(350):
            if test():
                return
            loop = QEventLoop()
            QTimer.singleShot(12, loop.quit)
            loop.exec()
        self.fail(f"timeout {self.w.status.text()} {self.w.alert.call_args}")

    def cleanup(self):
        self.src.release.set()
        self.wait(lambda: not self.w.moves and not self.w.busy)
        self.w.close()
        for pool in self.w.jobs.workers.values():
            pool.shutdown(wait=True)
        self.w.deleteLater()
        QTest.qWait(5)

    def test_reclassify_keeps_pending_and_completed_moves_separate(self):
        w=self.w
        item=replace(self.src.files["p0"],folder=self.a)
        self.src.files[item.key]=item
        w.start(Library(list(self.src.files.values()),[self.a,self.b],self.src,w.lib.store))
        w.set_sources([self.a,self.b])
        self.wait(lambda:w.ready)
        w.assign(self.b)
        self.wait(lambda:bool(self.src.calls))
        self.assertFalse(w.queue)
        self.assertEqual(w.groups[self.a],[item])
        w.set_sources()
        self.assertTrue(w.source_albums)
        self.src.release.set()
        self.wait(lambda:not w.moves)
        self.assertFalse(w.groups[self.a])
        self.assertEqual(len(w.groups[self.b]),1)
        w.rebuild()
        self.assertFalse(w.queue)
        w.revert()
        self.wait(lambda:not w.busy)
        self.assertEqual(w.queue,[item])
        self.assertEqual(self.src.calls,[("p0",self.b),("p0",self.a)])

    def test_single_undo_preserves_reversed_order_without_model_reset(self):
        w = self.w
        self.src.release.set()
        w.filter(1)
        w.sort()
        original = list(w.queue)
        w.select(original[1].key)
        self.wait(lambda: w.ready)
        w.assign(self.a)
        self.wait(lambda: not w.moves)
        with patch.object(w.rail.rows, "reset", wraps=w.rail.rows.reset) as reset:
            w.revert()
            self.wait(lambda: not w.busy)
            reset.assert_not_called()
        self.assertEqual(w.queue, original)
        self.assertEqual(w.groups, w.lib.groups()[0])
        self.assertEqual(w.key, original[1].key)
        self.assertEqual(w.totals, (4, 4, 0))

    def test_switch_layouts_with_pending_phone_writes(self):
        w = self.w
        w.assign(self.a)
        w.apply_layout(PRESETS["底部胶片"])
        self.wait(lambda: w.ready)
        w.assign(self.b)
        w.apply_layout(PRESETS["多列网格"])
        self.assertEqual(w.key, "p3")
        self.assertEqual(len(w.moves), 2)
        self.src.release.set()
        self.wait(lambda: not w.moves)
        self.assertEqual(self.src.calls, [("p0", self.a), ("p2", self.b)])
        self.assertEqual(w.spec, PRESETS["多列网格"])
        self.assertEqual(len(w.lib.history), 2)

    def test_video_then_photo_while_first_move_waits(self):
        w = self.w
        video = demo_library().items["v1"]
        self.src.files[video.key] = video
        w.start(Library([video, self.src.files["p2"]], [self.a, self.b], self.src, w.lib.store))
        self.wait(lambda: w.ready and w.key == "v1")
        w.assign(self.a)
        self.assertEqual(w.key, "p2")
        self.assertIsNone(w.stream.http.active)
        self.wait(lambda: w.ready)
        w.assign(self.b)
        self.assertEqual(len(w.moves), 2)
        self.src.release.set()
        self.wait(lambda: not w.moves)
        self.assertEqual(self.src.calls, [("v1", self.a), ("p2", self.b)])

    def test_two_moves_before_device_returns(self):
        w = self.w
        w.assign(self.a)
        self.assertEqual(w.key, "p2")
        self.assertTrue(w.ready)
        self.assertFalse(w.busy)
        w.assign(self.b)
        self.assertEqual(w.key, "p3")
        self.wait(lambda: len(self.src.calls) == 1)
        self.assertEqual(self.src.calls, [("p0", self.a)])
        self.assertFalse(w.lib.history)
        self.assertEqual(w.count, 0)
        self.assertIn("同步中 2", w.progress.text())
        self.assertFalse(w.close())
        self.assertFalse(w.refresh_btn.isEnabled())
        w.disconnect()
        w.filter(1)
        w.sort()
        self.assertEqual([m.key for m in w.queue], ["p4", "p3"])
        self.src.release.set()
        self.wait(lambda: not w.moves)
        self.assertEqual(w.key, "p4")
        self.assertEqual(w.count, 2)
        self.assertEqual(self.src.calls, [("p0", self.a), ("p2", self.b)])
        self.assertEqual(w.lib.groups()[0], w.groups)
        self.assertEqual(w.totals, (2, 2, 0))
        self.assertTrue(w.refresh_btn.isEnabled())
        self.assertNotIn("同步中", w.progress.text())
        w.revert()
        self.wait(lambda: not w.busy)
        self.assertEqual((w.key, w.count), ("p2", 1))

    def test_undo_waiting_and_in_flight(self):
        w = self.w
        w.assign(self.a)
        w.assign(self.b)
        w.undo.click()
        self.assertEqual((len(w.moves), w.key), (1, "p2"))
        w.undo.click()
        self.assertTrue(w.undo_requested)
        w.assign(self.a)
        self.src.release.set()
        self.wait(lambda: not w.moves and not w.busy)
        self.assertEqual(self.src.calls, [("p0", self.a), ("p0", "DCIM/Camera")])
        self.assertFalse(w.lib.history)
        self.assertEqual((w.key, w.count, len(w.queue)), ("p0", 0, 4))

    def test_disconnect_keeps_confirmed_and_restores_unsent(self):
        w = self.w
        self.src.fail = "p2"
        w.assign(self.a)
        w.assign(self.b)
        self.wait(lambda: w.ready)
        w.assign(self.a)
        w.filter(2)
        self.src.release.set()
        self.wait(lambda: not w.moves)
        self.assertEqual(len(self.src.calls), 2)
        self.assertEqual(w.count, 1)
        self.assertEqual([m.key for m in w.queue], ["p2", "p3", "p4"])
        self.assertEqual(w.key, "p2")
        self.assertTrue(w.blocked)
        self.assertFalse(w.undo.isEnabled())
        self.assertIn("模拟断线", w.alert.call_args.args[0])
        self.assertEqual(len(w.lib.store.operations("moving")), 1)
        self.assertEqual(len(w.lib.store.operations("done")), 1)

    def test_empty_queue_does_not_claim_completion(self):
        w = self.w
        for _ in range(4):
            self.wait(lambda: w.ready)
            w.assign(self.a)
        self.assertIsNone(w.key)
        self.assertIn("同步", w.photo.message)
        self.src.release.set()
        self.wait(lambda: not w.moves)
        self.assertIn("完毕", w.photo.message)
        self.assertEqual(w.count, 4)
        self.assertEqual(w.lib.groups()[0], w.groups)

    def test_conflict_after_another_move(self):
        w = self.w
        other = replace(w.lib.items["p2"], name=w.lib.items["p0"].name, folder="Download")
        self.src.files["p2"] = w.lib.items["p2"] = other
        w.rebuild()
        w.assign(self.a)
        w.assign(self.a)
        self.src.release.set()
        self.wait(lambda: not w.moves)
        self.assertEqual(self.src.calls, [("p0", self.a)])
        self.assertFalse(w.blocked)
        self.assertIn("同名", w.alert.call_args.args[0])
        self.assertEqual(w.key, "p2")


class PhotoBufferTests(unittest.TestCase):
    def test_thumbnail_and_full_image_share_reads(self):
        source = Mock()
        item = replace(demo_library().items["p0"], size=5 * 1024**2)
        data = bytes(range(256)) * (item.size // 256)
        source.read.side_effect = lambda m, start, length: data[start : start + length]
        buf = VideoBuffer(source)
        self.assertEqual(buf.read(item, 0, 500), data[:500])
        for start in range(0, item.size, 524288):
            self.assertEqual(buf.read(item, start, 524288), data[start : start + 524288])
        self.assertEqual(source.read.call_count, 2)
        self.assertFalse(buf.blocks)
