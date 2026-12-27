import os
import shlex
import tempfile
import unittest
import urllib.request
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from scripts.device_probe import ProbeError
from studio.library import DEMO, Library, Store, album_path, demo_library
from studio.phone import ROOT, Phone, parse_rows
from studio.preview import Reader, Stream, byte_range, decode
from studio.window import Window


class FakeADB:
    """Keep a MediaStore row and filesystem mirror in memory."""

    serial = "Test123"
    folder = "DCIM/Camera"
    writes = 0
    interrupt = False
    refusal = False

    def shell(self, cmd, **kw):
        if cmd.startswith("for k in "):
            return "ro.product.model=PNA110\nro.build.version.sdk=37\nro.build.version.oplusrom=V17.0"
        if cmd.startswith("content query"):
            if "video/media" in cmd:
                return "No result found."
            return (
                "Row: 0 _id=101, _size=2048, date_modified=1671826300, datetaken=1671826200000, "
                f"_data={ROOT}{self.folder}/测试 '1'.jpg\n"
            )
        if cmd.startswith("if [ -f") and "\ncontent query" in cmd:
            status, query = cmd.split("\n", 1)
            return self.shell(status) + "\n" + self.shell(query)
        if cmd.startswith("if [ -f"):
            return "2048" if ROOT + self.folder + "/测试 '1'.jpg" in shlex.split(cmd) else "conflict"
        if cmd.startswith("content update"):
            args = shlex.split(cmd)
            assert args[3] == "content://media/external_primary/images/media/101"
            assert args[6:8] == ["--where", "_size=2048 AND date_modified=1671826300"]
            self.writes += 1
            if not self.refusal:
                self.folder = args[5].split(":", 2)[-1].rstrip("/")
            if self.interrupt:
                raise ProbeError("设备离线")
            return ""
        if cmd.startswith("if mkdir"):
            return "created"
        raise AssertionError(cmd)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "local.db"
        self.adb = FakeADB()
        self.phone = Phone(self.adb)
        self.lib = self.phone.load(self.db)
        self.album = self.lib.create("旅行 家的 '记忆'")
        self.lib.albums.append(self.album)
        self.item = self.lib.items["p101"]

    def test_round_trip(self):
        result = self.lib.perform(self.item, self.album)
        self.lib.commit(self.item, result)
        self.assertEqual(self.adb.folder, self.album)
        self.assertFalse(self.lib.groups()[1])
        fresh = self.phone.load(self.db)
        before = fresh.items["p101"]
        result = fresh.perform(before, "", True)
        fresh.commit(before, result, True)
        self.assertEqual(self.adb.folder, "DCIM/Camera")
        self.assertEqual(self.adb.writes, 2)
        self.assertFalse(self.phone.load(self.db).history)

    def test_three_device_round_trips(self):
        real_shell = self.adb.shell
        calls = []

        def track(command, **kwargs):
            calls.append(command)
            # FakeADB decomposes the compound read locally.
            with patch.object(self.adb, "shell", real_shell):
                return real_shell(command, **kwargs)

        with patch.object(self.adb, "shell", side_effect=track):
            self.lib.perform(self.item, self.album)
        self.assertEqual(len(calls), 3)
        self.assertIn("\ncontent query", calls[0])
        self.assertTrue(calls[1].startswith("content update"))
        self.assertIn("\ncontent query", calls[2])
        self.assertEqual(self.adb.writes, 1)

    def test_bad_combined_status_cannot_trigger_write(self):
        with patch.object(self.adb, "shell", return_value="conflict\nNo result found.") as shell:
            with self.assertRaisesRegex(ValueError, "同名"):
                self.lib.perform(self.item, self.album)
            shell.assert_called_once()
        self.assertFalse(self.lib.store.operations("moving"))

    def test_refused(self):
        self.adb.refusal = True
        with patch("studio.phone.time.sleep"), self.assertRaises(ValueError):
            self.lib.perform(self.item, self.album)
        self.assertEqual(self.lib.groups()[1], [self.item])
        self.assertFalse(self.phone.load(self.db).history)
        self.assertEqual(self.adb.writes, 1)

    def test_disconnect_after_move(self):
        self.adb.interrupt = True
        with self.assertRaises(ProbeError):
            self.lib.perform(self.item, self.album)
        fresh = self.phone.load(self.db)
        self.assertEqual(len(fresh.history), 1)
        with self.assertRaises(ProbeError):
            fresh.perform(fresh.items["p101"], "", True)
        self.assertFalse(self.phone.load(self.db).history)
        self.assertEqual(self.adb.writes, 2)

    def test_conflict_and_changed(self):
        self.lib.items["p2"] = replace(self.item, folder=self.album, key="p2")
        with self.assertRaisesRegex(ValueError, "同名"):
            self.lib.perform(self.item, self.album)
        del self.lib.items["p2"]
        self.adb.folder = "Pictures/Changed"
        with self.assertRaises(ValueError):
            self.lib.perform(self.item, self.album)
        self.assertEqual(self.adb.writes, 0)

    def test_no_legacy_writes(self):
        self.phone.sdk = 28
        with self.assertRaisesRegex(ValueError, "仅支持浏览"):
            self.lib.perform(self.item, self.album)
        self.assertEqual(self.adb.writes, 0)

    def test_paths(self):
        for name in ["abc/def", "..", "a:b", "\t..", " .hidden", "", "a\nb", r"..\bla"]:
            with self.assertRaises(ValueError):
                album_path(name)
        self.assertEqual(album_path("  家人  "), "Pictures/家人")
        with self.assertRaises(ProbeError):
            parse_rows("truncated", False, True)
        rows, count = parse_rows(
            "Row: 0 _id=11, _size=2, date_modified=3, duration=6780, _data=/sdcard/DCIM/a, 1.mp4",
            True,
            False,
        )
        self.assertEqual((rows[0].duration, rows[0].name, count), (6780, "a, 1.mp4", 0))

    def test_devices_isolated(self):
        self.lib.store.save({"albums": [self.album]})
        self.assertEqual(self.phone.load(self.db).albums, [self.album])
        self.assertEqual(Store(self.db, "other").prefs(), {})

    def test_large(self):
        lib = Library([replace(self.item, key=f"p{i}", name=f"{i}.jpg", taken=i) for i in range(30000)], [])
        self.assertEqual(lib.groups()[1][0].key, "p29999")


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_http_ranges(self):
        self.assertEqual(byte_range("bytes=-3", 10), (7, 10))
        with self.assertRaises(ValueError):
            byte_range("bytes=80-90", 10)
        m = demo_library().items["v1"]
        data = (DEMO / m.name).read_bytes()
        src = Mock()
        src.read.side_effect = lambda _m, offset, n: data[offset : offset + n]
        self.assertTrue(decode(src, m, True).width())
        stream = Stream()
        self.addCleanup(stream.close)
        url = stream.play(src, m)
        req = urllib.request.Request(url, headers={"Range": "bytes=50-109"})
        with urllib.request.urlopen(req, timeout=3) as r:
            self.assertEqual(r.status, 206)
            self.assertEqual(r.read(), data[50:110])
        stream.stop()
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(req, timeout=3)
        f = Reader(src, m)
        f.seek(-10, 2)
        self.assertEqual(f.read(), data[-10:])


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.w = Window(True, Path(scratch.name))
        self.w.timer.stop()
        self.w.show()
        for pool in self.w.jobs.workers.values():
            self.addCleanup(pool.shutdown, wait=True)
        self.addCleanup(self.w.close)
        self.wait(lambda: self.w.ready)

    def wait(self, fn):
        for i in range(300):
            loop = QEventLoop()
            QTimer.singleShot(20, loop.quit)
            loop.exec()
            if fn():
                return
        self.fail("UI timed out")

    def test_filters_undo_and_advance(self):
        w = self.w
        w.tabs[1].click()
        self.assertEqual(len(w.queue), 9)
        first, second = w.queue[:2]
        w.assign(w.lib.albums[1])
        self.wait(lambda: w.ready and not w.busy)
        self.assertEqual(w.key, second.key)
        self.assertEqual(w.totals, (10, 8, 2))
        w.undo.click()
        self.wait(lambda: w.ready and not w.busy)
        self.assertEqual(w.key, first.key)
        self.assertEqual(w.totals, (11, 9, 2))
        w.sort()
        self.assertEqual(w.key, "p10")

    def test_real_click_and_video(self):
        w = self.w
        w.resize(768, 540)
        QTest.qWait(100)
        point = w.alist.visualRect(w.alist.rows.index(0)).center()
        QTest.mouseClick(w.alist.viewport(), Qt.MouseButton.LeftButton, pos=point)
        self.wait(lambda: w.key == "v1" and w.ready)
        self.assertGreater(w.player.position(), 0)
        w.play_pause()
        self.assertFalse(w.player.isPlaying())
        w.tabs[2].click()
        w.step(1)
        self.wait(lambda: w.key == "v5" and w.ready)
        w.assign(w.lib.albums[2])
        self.wait(lambda: w.key == "v1" and w.ready)
        w.assign(w.lib.albums[1])
        self.wait(lambda: w.key is None and not w.busy)
        self.assertEqual(w.totals, (8, 8, 0))
        w.revert()
        self.wait(lambda: w.key == "v1" and w.ready)

    def test_create_search(self):
        with patch("studio.window.QInputDialog.getText", return_value=("海岛", True)):
            self.w.create()
        self.wait(lambda: not self.w.busy)
        self.w.search.setText("海岛")
        self.assertEqual(self.w.alist.rows.rowCount(), 1)
        self.assertEqual(self.w.alist.rows.values[0][0], "Pictures/海岛")
        self.w.disconnect()
        self.assertEqual(self.w.pages.currentWidget(), self.w.waiting)
        self.assertFalse(self.w.cache)

    def test_usb_video_transport_and_seek(self):
        w = self.w
        src = Mock()
        data = (DEMO / "sunset.mp4").read_bytes()
        src.read.side_effect = lambda _m, offset, n: data[offset : offset + n]
        w.lib.source = src
        w.select("v1")
        self.wait(lambda: w.ready and w.player.duration() > 7500)
        w.player.setPosition(4500)
        self.wait(lambda: w.player.position() > 4500)
        self.assertTrue(src.read.called)
        w.lib.source = None

    def test_right_rail_selection_and_keys(self):
        w = self.w
        idx = w.rail.rows.index(2)
        w.rail.scrollTo(idx)
        QTest.qWait(120)
        QTest.mouseClick(w.rail.viewport(), Qt.MouseButton.LeftButton, pos=w.rail.visualRect(idx).center())
        self.wait(lambda: w.key == "p2" and w.ready)
        QTest.keyClick(w, Qt.Key.Key_2)
        self.wait(lambda: w.key == "p3" and w.ready)
        self.assertEqual(w.lib.items["p2"].folder, w.lib.albums[1])
