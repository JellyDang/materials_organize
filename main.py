import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QLockFile, QStandardPaths, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from studio.widgets import FONT
from studio.window import Window


def self_test(app, window):
    """Exercise demo decoding, moving, playback and undo in a packaged app."""
    step = 0

    def check():
        nonlocal step
        if window.busy or not window.ready:
            return
        if step == 0 and window.key == "p0":
            window.assign(window.lib.albums[0])
        elif step == 1 and window.key == "v1" and window.player.position() > 0:
            window.revert()
        elif step == 2 and window.key == "p0" and not window.lib.history:
            app.exit(0)
        else:
            return
        step += 1

    timer = QTimer(window)
    timer.timeout.connect(check)
    timer.start(100)
    QTimer.singleShot(30000, lambda: app.exit(2))


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MaterialsOrganize")
    app.setApplicationDisplayName("素材整理助手")
    app.setFont(QFont(FONT))
    testing = "--self-test" in sys.argv
    if testing:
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
            QMessageBox.information(
                None, "素材整理助手", "无法取得运行锁，请确认素材整理助手是否已经打开。"
            )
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
    result = app.exec()
    if testing:
        window.close()
        for pool in window.jobs.workers.values():
            pool.shutdown(wait=True)
    return result


if __name__ == "__main__":
    sys.exit(main())
