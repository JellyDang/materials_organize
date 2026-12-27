import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QLockFile, QStandardPaths, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from studio.layouts import PRESETS
from studio.library import DEMO
from studio.updates import VERSION, GitHub, UpdateError
from studio.widgets import FONT
from studio.window import Window


def self_test(app, window):
    """Exercise demo decoding, moving, playback and undo in a packaged app."""
    step = 0
    root = window.data / "本地素材自检"
    root.mkdir()
    file = root / "原图.jpg"
    shutil.copyfile(DEMO / "01.jpg", file)
    target = root / "新图集" / file.name

    def check():
        nonlocal step
        if window.busy or window.moves or (step not in (4, 6, 7) and not window.ready):
            return
        if step == 0 and window.key == "p0":
            window.apply_layout(PRESETS["多列网格"])
            window.assign(window.lib.albums[0])
        elif step == 1 and window.key == "v1" and window.player.position() > 0:
            window.apply_layout(PRESETS["底部胶片"])
            window.revert()
        elif step == 2 and window.key == "p0" and not window.lib.history:
            window.home()
            window.open_folder(root)
        elif step == 3 and window.lib.local:
            if window.spec != PRESETS["经典三栏"]:
                app.exit(4)
                return
            album = window.lib.create("新图集")
            window.lib.albums.append(album)
            window.save()
            window.rebuild()
            window.assign(album)
        elif step == 4 and target.is_file() and not file.exists():
            other = window.lib.create("重新分类")
            window.lib.albums.append(other)
            window.lib.bind(other, "K")
            window.sort("name", False)
            window.set_sources(window.lib.albums)
        elif step == 5 and window.source_albums:
            window.activate_album("K")
        elif step == 6 and (root / "重新分类" / file.name).is_file() and not window.queue:
            window.revert()
        elif step == 7 and target.is_file() and len(window.queue) == 1:
            window.set_sources()
            window.revert()
        elif step == 8 and not window.lib.history and not target.exists():
            app.exit(0 if file.read_bytes() == (DEMO / "01.jpg").read_bytes() else 3)
        else:
            return
        step += 1

    timer = QTimer(window)
    timer.timeout.connect(check)
    timer.start(100)
    QTimer.singleShot(30000, lambda: app.exit(2))


def main():
    if "--check-updates" in sys.argv:
        try:
            result = GitHub().check()
        except (UpdateError, OSError) as error:
            print(str(error) if isinstance(error, UpdateError) else "网络请求中断，请稍后再试。")
            return 1
        print(f"当前 v{VERSION}，" + (f"发现 v{result.version}" if result else "暂无更高版本。"))
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName("MaterialsOrganize")
    app.setApplicationVersion(VERSION)
    app.setApplicationDisplayName("素材整理助手")
    app.setFont(QFont(FONT))
    testing = "--self-test" in sys.argv
    if testing:
        if "--expect-version" in sys.argv and sys.argv[-1] != VERSION:
            return 5
        from scripts import bridge, check_device

        try:
            adb = bridge.bundled(check_device.ROOT, self_test=True)
            if adb and f"Version {bridge.VERSION}-" not in check_device.probe.Adb(adb).run("version", timeout=8):
                return 6
        except (OSError, check_device.probe.ProbeError):
            return 6
        with tempfile.TemporaryDirectory() as directory:
            return run(app, Path(directory), testing=True)
    root = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    return run(app, root)


def run(app, root, testing=False):
    root.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(root / "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if not testing:
            QMessageBox.information(None, "素材整理助手", "无法取得运行锁，请确认素材整理助手是否已经打开。")
        return 1
    try:
        return run_window(app, root, testing)
    finally:
        lock.unlock()


def run_window(app, root, testing):
    window = Window(testing or "--demo" in sys.argv, root)
    window.show()
    if testing:
        self_test(app, window)
    elif "--demo" not in sys.argv:
        QTimer.singleShot(3500, window, window.updater.automatic)
    result = app.exec()
    if testing:
        window.close()
        for pool in window.jobs.workers.values():
            pool.shutdown(wait=True)
    return result


if __name__ == "__main__":
    sys.exit(main())
