"""Bounded USB reads for thumbnails and seeking. No original media on disk."""

import io
import mimetypes
import re
import secrets
import threading
from collections import OrderedDict
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pi_heif
from PIL import Image, ImageOps
from PySide6.QtCore import (
    QCoreApplication,
    QEventLoop,
    QObject,
    Qt,
    QThread,
    QTimer,
    QUrl,
)
from PySide6.QtGui import QImage, QTransform
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

from scripts.device_probe import ProbeError

from .library import DEMO

pi_heif.register_heif_opener()


class Reader(io.RawIOBase):
    def __init__(self, phone, item):
        self.phone, self.item = phone, item
        self.cursor = self.start = 0
        self.block = b""

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.cursor

    def seek(self, offset, whence=0):
        pos = (0, self.cursor, self.item.size)[whence] + offset
        if pos < 0:
            raise OSError("无法定位媒体数据")
        self.cursor = pos
        return pos

    def read(self, size=-1):
        remaining = self.item.size - self.cursor
        if remaining <= 0:
            return b""
        n = remaining if size < 0 else min(remaining, size)
        if not self.start <= self.cursor <= self.start + len(self.block) - n:
            self.start = self.cursor
            self.block = self.phone.read(self.item, self.cursor, min(remaining, max(n, 512 * 1024)))
        i = self.cursor - self.start
        self.cursor += n
        return self.block[i : i + n]


def decode(phone, item, thumb):
    if item.video:
        return video_frame(phone, item)
    limit = (480, 360) if thumb else (4096, 4096)
    if phone and item.size > 128 * 1024**2:
        raise ValueError("图片超过 128 MB，已跳过预览。")
    source = Reader(phone, item) if phone else (DEMO / item.name).open("rb")
    with source:
        image = Image.open(source)
        image.draft("RGB", limit)
        image = ImageOps.exif_transpose(image)
        image.thumbnail(limit, Image.Resampling.LANCZOS)
        image = image.convert("RGB")
        return QImage(
            image.tobytes(), image.width, image.height, image.width * 3, QImage.Format.Format_RGB888
        ).copy()


class FrameGrabber(QObject):
    """Qt owns the decoder threads. Keep all QObject lifetimes on the GUI thread."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stream = None
        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self.finish)
        self.player.errorOccurred.connect(self.failed)
        self.sink.videoFrameChanged.connect(self.capture)
        self.callback = None
        self.generation = 0

    def start(self, source, item, callback):
        if self.callback:
            raise RuntimeError("已有视频正在提取首帧。")
        if source:
            if not self.stream:
                self.stream = Stream(0.02)
            url = QUrl(self.stream.play(source, item))
        else:
            url = QUrl.fromLocalFile(str(DEMO / item.name))
        self.callback = callback
        self.deadline.start(8000)
        self.player.setSource(url)
        self.player.pause()

    def failed(self, *_):
        if self.callback:
            self.finish()

    def capture(self, frame):
        if not self.callback or not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        angle = frame.rotation().value
        if angle:
            image = image.transformed(QTransform().rotate(angle))
        image = image.scaled(
            480, 360, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.finish(image)

    def finish(self, image=None):
        callback, self.callback = self.callback, None
        self.deadline.stop()
        if callback:
            # Do not tear down a decoder inside its own videoFrameChanged signal.
            generation = self.generation
            QTimer.singleShot(0, self, lambda: self.deliver(generation, callback, image))

    def deliver(self, generation, callback, image):
        if generation != self.generation:
            return
        self.stop()
        callback(image)

    def stop(self):
        self.generation += 1
        self.callback = None
        self.deadline.stop()
        if self.stream:
            self.stream.stop()
        self.player.stop()
        self.player.setSource(QUrl())

    def close(self):
        self.stop()
        if self.stream:
            self.stream.close()
            self.stream = None


def video_frame(source, item):
    """Synchronous single-frame probe. The workbench uses FrameGrabber asynchronously."""
    if QCoreApplication.instance() is None or not QThread.isMainThread():
        raise RuntimeError("视频预览需要 Qt 主线程。")
    loop = QEventLoop()
    result = []
    grabber = FrameGrabber()

    def ready(image):
        result.append(image)
        loop.quit()

    try:
        grabber.start(source, item, ready)
        loop.exec()
        if not result or not result[0]:
            raise ValueError("无法读取视频首帧。")
        return result[0]
    finally:
        grabber.close()


def byte_range(value, size):
    if not value:
        return 0, size
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
    if not match or not any(match.groups()):
        raise ValueError()
    a, b = match.groups()
    start = int(a) if a else max(0, size - int(b))
    stop = min(size, int(b) + 1) if a and b else size
    if not 0 <= start < stop:
        raise ValueError()
    return start, stop


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.serve(False)

    def do_GET(self):
        self.serve(True)

    def serve(self, body):
        active = self.server.active
        if not active or self.path != active[0]:
            self.send_error(404)
            return
        _token, source, media = active
        value = self.headers.get("Range")
        try:
            start, stop = byte_range(value, media.size)
        except ValueError:
            self.send_error(416)
            return
        try:
            self.send_response(206 if value else 200)
            self.send_header("Content-Type", mimetypes.guess_type(media.name)[0] or "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            if value:
                self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{media.size}")
            self.send_header("Content-Length", str(stop - start))
            self.end_headers()
            while body and start < stop and self.server.active is active:
                n = min(1024**2 - start % (1024**2), stop - start)
                self.wfile.write(source.read(media, start, n))
                start += n
        except (OSError, ValueError, ProbeError):
            self.close_connection = True


class Stream:
    def __init__(self, poll_interval=0.1):
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.active = None
        threading.Thread(
            target=self.http.serve_forever, kwargs={"poll_interval": poll_interval}, daemon=True
        ).start()

    def play(self, source, media):
        token = "/" + secrets.token_urlsafe(24)
        self.http.active = (token, source, media)
        return f"http://127.0.0.1:{self.http.server_port}{token}"

    def stop(self):
        self.http.active = None

    def close(self):
        self.stop()
        self.http.shutdown()
        self.http.server_close()


class _ReadCache:
    """Coalesce concurrent thumbnail and preview requests for the same USB block."""

    def __init__(self, source, capacity, block):
        self.block = block
        self.source = source
        self.capacity = capacity
        self.blocks = OrderedDict()
        self.lock = threading.Lock()
        self.pending = {}

    def _read_block(self, item, offset):
        key = (item, offset)
        with self.lock:
            if key in self.blocks:
                self.blocks.move_to_end(key)
                return self.blocks[key]
            pending = self.pending.get(key)
            if pending is None:
                self.pending[key] = owner = Future()
        if pending is not None:
            # Keep the result for current waiters even if the LRU evicts the block immediately.
            return pending.result()
        try:
            length = min(self.block, item.size - offset)
            data = self.source.read(item, offset, length)
            if len(data) != length:
                raise OSError("素材片段读取不完整，请刷新后重试。")
            with self.lock:
                self.blocks[key] = data
                if len(self.blocks) > self.capacity:
                    self.blocks.popitem(last=False)
            owner.set_result(data)
            return data
        except Exception as exc:
            owner.set_exception(exc)
            raise
        finally:
            with self.lock:
                self.pending.pop(key)

    def read(self, item, offset, length):
        if offset < 0 or length < 0 or offset + length > item.size:
            raise ValueError("素材读取范围无效")
        if not length:
            return b""
        first = offset // self.block * self.block
        data = b"".join(self._read_block(item, pos) for pos in range(first, offset + length, self.block))
        return data[offset - first : offset - first + length]


class VideoBuffer(_ReadCache):
    """Separate video and photo budgets prevent thumbnail reads evicting playback data."""

    def __init__(self, source, capacity=24):
        super().__init__(source, capacity, 1024 * 1024)
        self.photos = _ReadCache(source, 6, 4 * 1024 * 1024)

    def read(self, item, offset, length):
        if not item.video:
            return self.photos.read(item, offset, length)
        return super().read(item, offset, length)

    def warm(self, item):
        self._read_block(item, 0)
        if item.size > self.block:
            self._read_block(item, (item.size - 1) // self.block * self.block)
