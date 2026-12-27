"""Use isolated folders and real file operations, never personal media or ADB."""

import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QMimeData, QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QListWidget, QMessageBox

from studio.library import DEMO, Store
from studio.local import LocalFolder, album_name, rename_exclusive
from studio.preview import decode
from studio.window import Window


class FolderBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name).resolve()
        self.root = self.data / "素材 库"
        self.root.mkdir()
        self.db = self.data / "library.sqlite"
        self.photo = self.root / "旅行 '01' 📷.JPG"
        shutil.copyfile(DEMO / "01.jpg", self.photo)

    def load(self):
        return LocalFolder(self.root).load(self.db)


class LocalFiles(FolderBase):
    def test_scan_exact_subfolders_and_empty_album(self):
        for name in ["下载/风景", "空图集", ".hidden", "图库.photoslibrary"]:
            (self.root / name).mkdir(parents=True)
        for name in [
            "下载/02.webp",
            "下载/风景/03.MOV",
            ".hidden/04.jpg",
            "图库.photoslibrary/05.jpg",
            "text.txt",
        ]:
            (self.root / name).write_bytes(b"file")
        (self.root / "empty.jpg").touch()
        lib = self.load()
        self.assertEqual(lib.folders(), {"下载", "下载/风景", "空图集"})
        lib.store.save({"albums": ["下载/风景", "空图集", "已删除"]})
        groups, queue = self.load().groups()
        self.assertEqual(set(groups), {"下载/风景", "空图集"})
        self.assertTrue(groups["下载/风景"][0].video)
        self.assertEqual({m.path for m in queue}, {self.photo.name, "下载/02.webp"})
        self.assertTrue(self.photo.is_file())
        with self.assertRaises(ValueError):
            LocalFolder(self.root / "图库.photoslibrary")

    def test_cancel_and_incremental_refresh(self):
        cancel = Event()
        for i in range(210):
            (self.root / f"{i}.jpg").write_bytes(b"x")
        src = LocalFolder(self.root)
        self.assertIsNone(src.load(self.db, cancel, lambda *_: cancel.set()))
        self.assertFalse(self.db.exists())
        lib = self.load()
        first = next(m for m in lib.items.values() if m.name == self.photo.name)
        (self.root / "9.jpg").unlink()
        (self.root / "6.jpg").write_bytes(b"changed")
        (self.root / "added.mp4").write_bytes(b"video")
        fresh = LocalFolder(self.root).load(self.db, previous=lib.items)
        self.assertIs(fresh.items[first.key], first)
        paths = {m.name: m.size for m in fresh.items.values()}
        self.assertNotIn("9.jpg", paths)
        self.assertIn("added.mp4", paths)
        self.assertEqual(paths["6.jpg"], 7)

    def test_creation_and_independent_libraries(self):
        lib = self.load()
        folder = lib.create(" 动物 ")
        self.assertTrue((self.root / folder).is_dir())
        self.assertEqual(folder, "动物")
        lib.store.save({"albums": [folder]})
        self.assertEqual(self.load().albums, [folder])
        self.assertFalse(LocalFolder(self.root / folder).load(self.db).albums)
        for bad in ["a/b", "..", "foo.", "LPT1", "con.jpg", "a:b", ".cache", "x.app", "x\\y", ""]:
            with self.assertRaises(ValueError):
                album_name(bad)
        with self.assertRaises(ValueError):
            lib.create("动物")

    def test_reopen_undo_and_preserve_original(self):
        original = self.photo.read_bytes()
        lib = self.load()
        item = lib.groups()[1][0]
        self.assertFalse(decode(lib.source, item, False).isNull())
        album = lib.create("旅行")
        lib.albums.append(album)
        lib.commit(item, lib.perform(item, album))
        self.assertFalse(self.photo.exists())
        dest = self.root / album / item.name
        self.assertEqual(original, dest.read_bytes())
        fresh = self.load()
        moved = fresh.history[-1][2]
        self.photo.write_bytes(b"another")
        with self.assertRaises(ValueError):
            fresh.perform(moved, "", True)
        self.assertEqual(self.photo.read_bytes(), b"another")
        self.photo.unlink()
        fresh.commit(moved, fresh.perform(moved, "", True), True)
        self.assertEqual(self.photo.read_bytes(), original)
        self.assertFalse(dest.exists())
        self.assertFalse(self.load().history)

    def test_no_overwrite_even_if_target_appears_after_check(self):
        lib = self.load()
        album = lib.create("旅行")
        item = lib.groups()[1][0]
        target = replace(item, folder=album)
        src, dst = lib.source.check(item, target)
        dst.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            rename_exclusive(src, dst, lib.source.dirs[""], lib.source.dirs[album])
        self.assertEqual(dst.read_bytes(), b"keep")
        self.assertTrue(self.photo.exists())

    def test_modified_and_replaced_sources(self):
        lib = self.load()
        item = lib.groups()[1][0]
        album = lib.create("冬天")
        lib.albums.append(album)
        self.photo.write_bytes(b"new")
        with self.assertRaises(ValueError):
            lib.perform(item, album)
        self.assertFalse(lib.store.operations("moving"))
        self.assertFalse((self.root / album / item.name).exists())

    @unittest.skipIf(os.name == "nt", "Creating symbolic links may require privileges on Windows")
    def test_links_never_escape_root(self):
        outside = self.data / "outside"
        outside.mkdir()
        (outside / "no.jpg").write_bytes(b"external")
        (self.root / "link").symlink_to(outside)
        (self.root / "link.jpg").symlink_to(outside / "no.jpg")
        lib = self.load()
        self.assertEqual(len(lib.items), 1)
        self.assertFalse(lib.folders())
        album = lib.create("测试")
        lib.albums.append(album)
        (self.root / album).rmdir()
        (self.root / album).symlink_to(outside)
        with self.assertRaises(ValueError):
            lib.perform(lib.groups()[1][0], album)
        self.assertTrue(self.photo.exists())
        self.assertFalse((outside / self.photo.name).exists())

    def test_reconcile_interrupted_move(self):
        lib = self.load()
        src = lib.groups()[1][0]
        dest = replace(src, folder=lib.create("相册"))
        lib.store.begin(src, dest)
        lib.source.move(src, dest)
        fresh = self.load()
        self.assertFalse(fresh.pending)
        self.assertEqual(len(fresh.history), 1)


class LocalWindow(FolderBase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        with patch.object(Window, "poll"):
            self.w = Window(directory=self.data)
        self.w.timer.stop()
        self.w.alert = Mock()
        self.w.show()
        self.addCleanup(self.cleanup)

    def wait(self, condition):
        for _ in range(400):
            if condition():
                return
            loop = QEventLoop()
            QTimer.singleShot(12, loop.quit)
            loop.exec()
        self.fail(str((self.w.alert.call_args, self.w.status.text(), self.w.connection.text())))

    def cleanup(self):
        w = self.w
        self.wait(lambda: not w.busy and not w.moves)
        w.close()
        for pool in w.jobs.workers.values():
            pool.shutdown(wait=True)
        w.deleteLater()
        QTest.qWait(5)

    def test_picker_create_move_reopen_and_undo(self):
        w = self.w
        with patch("studio.sources.QFileDialog.getExistingDirectory", return_value=str(self.root)):
            w.choose_btn.click()
        self.wait(lambda: not w.busy and w.ready)
        self.assertTrue(w.reveal_btn.isVisible())
        self.assertEqual(w.recent_paths(), [str(self.root)])
        with patch("studio.window.QInputDialog.getText", return_value=("风景", True)):
            w.add_album.click()
        self.wait(lambda: not w.busy and w.ready)
        w.assign("风景")
        self.assertIsNone(w.key)
        self.assertFalse(w.home_btn.isEnabled())
        self.wait(lambda: not w.moves)
        self.assertEqual(w.count, 1)
        w.home_btn.click()
        self.assertIsNone(w.lib)
        w.open_folder(w.recent_paths()[0])
        self.wait(lambda: not w.busy)
        self.assertTrue(w.undo.isEnabled())
        w.undo.click()
        self.wait(lambda: not w.busy and w.ready)
        self.assertTrue(self.photo.exists())
        self.assertEqual(w.totals, (1, 1, 0))
        w.alert.assert_not_called()

    def test_drop_select_nested_album_and_refresh(self):
        w = self.w
        (self.root / "素材" / "风景").mkdir(parents=True)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.root))])
        args = (
            QPoint(15, 15),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        enter = QDragEnterEvent(*args)
        w.dragEnterEvent(enter)
        self.assertTrue(enter.isAccepted())

        def choose():
            dlg = self.app.activeModalWidget()
            if not isinstance(dlg, QDialog):
                QTimer.singleShot(10, w, choose)
                return
            choices = dlg.findChild(QListWidget)
            for i in range(choices.count()):
                if choices.item(i).text() == "素材/风景":
                    choices.item(i).setCheckState(Qt.CheckState.Checked)
            dlg.accept()

        QTimer.singleShot(10, w, choose)
        w.dropEvent(QDropEvent(*args))
        self.wait(lambda: w.lib and w.configured and w.ready)
        self.assertEqual(w.lib.albums, ["素材/风景"])
        self.assertTrue(self.photo.exists())
        first = w.key
        w.filter(1)
        shutil.copyfile(DEMO / "09.jpg", self.root / "新照片.jpg")
        w.reload()
        self.wait(lambda: not w.busy and w.ready)
        self.assertEqual((w.mode, w.key, len(w.queue)), (1, first, 2))
        self.assertEqual(len(w.recent_paths()), 1)
        with patch("studio.window.detect") as detect:
            w.poll()
            detect.assert_not_called()

    def test_batch_and_video(self):
        w = self.w
        (self.root / "A").mkdir()
        shutil.copyfile(DEMO / "sunset.mp4", self.root / "测试.mp4")
        store = Store(self.db, LocalFolder(self.root).device)
        store.save({"albums": ["A"], "mode": 2})
        w.open_folder(self.root)
        self.wait(lambda: w.ready and w.player.position() > 0)
        self.assertEqual(w.totals, (2, 1, 1))
        w.filter(0)
        w.all_items()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            w.assign("A")
        self.wait(lambda: not w.busy)
        self.assertEqual(len(list((self.root / "A").iterdir())), 2)
        w.reload()
        self.wait(lambda: not w.busy)
        w.revert()
        self.wait(lambda: not w.busy)
        self.assertTrue(self.photo.exists())
        self.assertTrue((self.root / "测试.mp4").exists())
        w.alert.assert_not_called()

    def test_cancel_scan_and_missing_recent(self):
        w = self.w
        w.open_folder(self.root)
        w.cancel_scan.click()
        self.wait(lambda: not w.busy)
        self.assertIsNone(w.lib)
        self.assertEqual(w.recent_paths(), [])
        w.open_folder(self.root / "no-folder")
        self.wait(lambda: not w.busy)
        self.assertIn("无法打开", w.connection.text())
        self.assertTrue(w.choose_btn.isEnabled())

    def test_animated_gif_and_corrupt_image(self):
        from PIL import Image

        a = Image.new("RGB", (20, 20), "red")
        b = Image.new("RGB", (20, 20), "blue")
        a.save(self.root / "动图.gif", save_all=True, append_images=[b], duration=100, loop=0)
        (self.root / "损坏.jpg").write_bytes(b"not an image")
        w = self.w
        w.open_folder(self.root)
        self.wait(lambda: not w.busy)
        keys = {m.name: m.key for m in w.queue}
        w.select(keys["动图.gif"])
        self.wait(lambda: w.gif and w.gif.currentFrameNumber() == 1)
        self.assertTrue(w.ready)
        w.select(keys["损坏.jpg"])
        self.wait(lambda: "无法预览" in w.photo.message)
        self.assertFalse(w.ready)
        self.assertIsNone(w.gif)
        w.select(keys[self.photo.name])
        self.wait(lambda: w.ready)

    def test_recent_menu_and_clear(self):
        from PySide6.QtWidgets import QMenu

        w = self.w
        w.open_folder(self.root)
        self.wait(lambda: w.ready)
        w.home()

        def choose(last):
            menu = w.findChild(QMenu)
            if menu:
                menu.setActiveAction(menu.actions()[last])
                QTest.keyClick(menu, Qt.Key.Key_Return)

        for index in (0, -1):
            QTimer.singleShot(25, w, lambda i=index: choose(i))
            QTimer.singleShot(500, w, lambda: [m.close() for m in w.findChildren(QMenu)])
            w.recent_btn.click()
            if index == 0:
                self.wait(lambda: w.ready)
                self.assertEqual(w.lib.source.root, self.root)
                w.home()
        self.assertEqual(w.recent_paths(), [])
        self.assertFalse(w.recent_btn.isEnabled())
        self.assertTrue(self.photo.exists())

    def test_continuous_assignment_and_reveal(self):
        w = self.w
        (self.root / "A").mkdir()
        for i in range(3):
            shutil.copyfile(DEMO / "02.jpg", self.root / f"{i}.jpg")
        Store(self.db, LocalFolder(self.root).device).save({"albums": ["A"]})
        w.open_folder(self.root)
        self.wait(lambda: w.ready and (w.queue[1].key, False) in w.cache)
        with (
            patch("studio.sources.sys.platform", "darwin"),
            patch("studio.sources.QProcess.startDetached", return_value=(True, 1)) as launch,
        ):
            w.reveal_btn.click()
            launch.assert_called_once_with("/usr/bin/open", ["-R", str(self.root / w.queue[0].name)])
        first, second = w.queue[:2]
        w.assign("A")
        self.assertEqual(w.key, second.key)
        w.assign("A")
        self.wait(lambda: not w.moves)
        self.assertEqual(w.count, 2)
        self.assertEqual({p.name for p in (self.root / "A").iterdir()}, {first.name, second.name})
        w.alert.assert_not_called()
