"""Local desktop benchmark using only isolated, generated test media."""

import argparse
import io
import os
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from studio.layouts import PRESETS
from studio.library import Store
from studio.local import LocalFolder
from studio.window import Window


def wait_for(predicate):
    deadline = time.monotonic() + 45
    while not predicate():
        loop = QEventLoop()
        QTimer.singleShot(5, loop.quit)
        loop.exec()
        if time.monotonic() > deadline:
            raise TimeoutError("工作台操作超时")


def exercise(folder, count, moves):
    root = folder / "样本"
    album = root / "风景"
    album.mkdir(parents=True)
    payload = io.BytesIO()
    Image.new("RGB", (100, 100), "yellow").save(payload, "JPEG")
    raw = payload.getvalue()

    def sample(i):
        return raw + i.to_bytes(4, "little")

    for i in range(count):
        (root / f"{i:06}.jpg").write_bytes(sample(i))
    w = Window(True, folder)
    w.timer.stop()
    w.home()
    w.show()
    Store(folder / "library.sqlite", LocalFolder(root).device).save({"albums": ["风景"]})
    try:
        start = time.monotonic()
        w.open_folder(root)
        wait_for(lambda: w.ready)
        opened = time.monotonic()
        assert len(w.queue) == count
        for i in range(moves):
            wait_for(lambda: w.ready and len(w.moves) < 20)
            if i % 5 == 0:
                w.apply_layout(list(PRESETS.values())[(i // 5) % 6])
            w.assign("风景")
        wait_for(lambda: not w.moves)
        moved = time.monotonic()
        assert len(w.queue) == count - moves and len(list(album.iterdir())) == moves
        for _ in range(moves):
            w.revert()
            wait_for(lambda: not w.busy)
        restored = time.monotonic()
        assert not list(album.iterdir()) and len(w.queue) == count and not w.lib.history
        for i in range(count):
            if (root / f"{i:06}.jpg").read_bytes() != sample(i):
                raise RuntimeError(f"样本 {i} 还原失败")
        print(
            f"{count} 项首屏 {opened - start:.3f}s，分类 {moves} 项 {moved - opened:.3f}s，撤销 {moves} 项 {restored - moved:.3f}s，全部原件逐字节核对通过"
        )
    finally:
        w.close()
        for pool in w.jobs.workers.values():
            pool.shutdown(wait=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--moves", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.moves <= args.count:
        parser.error("需要 1 ≤ moves ≤ count")
    app = QApplication([])
    with tempfile.TemporaryDirectory() as temp:
        exercise(Path(temp), args.count, args.moves)
