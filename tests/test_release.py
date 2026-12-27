"""Regression checks for recovery, read coalescing, local licensing and frame extraction."""

import json
import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QComboBox, QPlainTextEdit

from scripts import release
from studio.about import AboutDialog
from studio.cache import Thumbnails
from studio.library import DEMO, Library, Store, demo_library
from studio.preview import FrameGrabber, VideoBuffer


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.store = Store(self.folder / "test.sqlite", "device")
        self.item = demo_library().items["p0"]

    def test_corrupt_preferences_need_fresh_album_selection(self):
        for raw in ("{", "[]", '{"albums":"camera","mode":4,"pinned":[false]}'):
            self.store.query("INSERT OR REPLACE INTO prefs VALUES (?,?)", "device", raw)
            self.assertEqual(self.store.prefs(), {})

    def test_ambiguous_recovery_protects_affected_files_only(self):
        moved = replace(self.item, folder="Pictures/target")
        other = replace(self.item, key="p9", name="another.jpg")
        self.store.begin(self.item, moved)
        lib = Library([self.item, replace(moved, key="p7"), other], [moved.folder], store=self.store)
        self.assertEqual(lib.pending, [self.item.name])
        with self.assertRaisesRegex(ValueError, "未核实"):
            lib.preflight([(self.item, "other")])
        lib.preflight([(other, moved.folder)])
        self.assertEqual(len(self.store.operations("moving")), 1)
        refreshed = Library([moved, other], [moved.folder], store=self.store)
        self.assertFalse(refreshed.pending)
        self.assertEqual(len(refreshed.history), 1)

    def test_missing_journal_row_stops_undo_before_write(self):
        src = Mock()
        moved = replace(self.item, folder="target")
        lib = Library([moved], ["target"], src, self.store)
        lib.history = [(1234, self.item, moved, None)]
        with self.assertRaisesRegex(ValueError, "移动记录"):
            lib.perform(moved, self.item.folder, undo=True)
        src.move.assert_not_called()

    def test_short_read_is_not_cached(self):
        src = Mock()
        item = replace(self.item, size=5)
        src.read.side_effect = [b"xx", b"12345"]
        buf = VideoBuffer(src)
        self.assertEqual(buf.read(item, 2, 0), b"")
        with self.assertRaises(OSError):
            buf.read(item, 0, 3)
        self.assertEqual(buf.read(item, 0, 3), b"123")
        self.assertEqual(src.read.call_count, 2)

    def test_touch_batch_cannot_resurrect_cleared_cache(self):
        cache = Thumbnails(self.folder, 2)
        image = QImage(32, 32, QImage.Format.Format_RGB32)
        image.fill(0)
        cache.put("a", image, cache.epoch)
        for _ in range(50):
            self.assertIsNotNone(cache.get("a"))
        self.assertEqual(len(cache.touched), 1)
        cache.configure(2, clear=True)
        self.assertFalse(cache.touched)
        self.assertIsNone(cache.get("a"))

    def test_many_cache_evictions_are_bounded(self):
        cache = Thumbnails(self.folder, 2)
        with sqlite3.connect(cache.path) as db:
            db.executemany(
                "INSERT INTO thumbs VALUES (?,?,?)", ((str(i), i, b"x" * 2048) for i in range(1200))
            )
        other = Thumbnails(self.folder, 1)
        self.assertLessEqual(other.usage, 1024**2)
        self.assertGreater(other.usage, 0)
        self.assertEqual(other.usage, Thumbnails(self.folder, 1).usage)

    def test_bad_source_download_stops_packaging(self):
        with patch.object(release, "DOCS", self.folder):
            spec = {"a.tar.gz": {"sha256": "0" * 64, "url": "https://example.org/a.tar.gz"}}
            (self.folder / "sources.json").write_text(json.dumps(spec))
            (self.folder / "a.tar.gz").write_bytes(b"truncated")
            with self.assertRaisesRegex(ValueError, "源码校验失败"):
                release.source_archive(self.folder, self.folder / "test.zip", False)


class MediaAndLicenseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_cancel_pending_frame_and_decode_again(self):
        grabber = FrameGrabber()
        self.addCleanup(grabber.close)
        item = demo_library().items["v1"]
        self.assertTrue((DEMO / item.name).is_file())
        seen = []
        for _ in range(3):
            grabber.start(None, item, seen.append)
            grabber.finish()
            grabber.stop()
        loop = QEventLoop()

        def done(image):
            seen.append(image)
            loop.quit()

        grabber.start(None, item, done)
        QTimer.singleShot(5000, loop, loop.quit)
        loop.exec()
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].width(), 480)

    def test_invalid_video_times_out_or_returns_failure(self):
        grabber = FrameGrabber()
        self.addCleanup(grabber.close)
        data = b"not a video"
        item = replace(demo_library().items["v1"], size=len(data))
        source = Mock()
        source.read.side_effect = lambda m, offset, size: data[offset : offset + size]
        loop = QEventLoop()
        result = []

        def done(image):
            result.append(image)
            loop.quit()

        grabber.start(source, item, done)
        grabber.deadline.start(250)
        QTimer.singleShot(1500, loop, loop.quit)
        loop.exec()
        self.assertEqual(result, [None])

    def test_offline_license_picker(self):
        from PySide6.QtWidgets import QWidget

        host = QWidget()
        about = AboutDialog(host)
        read = {}

        def inspect():
            dlg = self.app.activeModalWidget()
            box = dlg.findChild(QComboBox)
            for i in range(box.count()):
                box.setCurrentIndex(i)
                read[box.currentText()] = dlg.findChild(QPlainTextEdit).toPlainText()
            dlg.reject()

        with patch("studio.about.QDesktopServices.openUrl") as launch:
            QTimer.singleShot(20, inspect)
            about.show_license()
            launch.assert_not_called()
        self.assertIn("GNU LESSER GENERAL PUBLIC LICENSE", read["LGPLv3"])
        self.assertIn("libheif", read["第三方组件与版权声明"])
        self.assertIn("ffmpeg-7.1.5.tar.xz", json.loads(read["第三方源码地址与 SHA-256"]))
        self.assertTrue(all("无法读取本地文件" not in t for t in read.values()))
