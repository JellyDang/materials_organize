"""Size-limited thumbnail storage. Only the encoded preview and a digest reach disk."""

import hashlib
import sqlite3
import threading
import time
from contextlib import closing

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage


class Thumbnails:
    def __init__(self, root, mb):
        self.path = root / "thumbnails-v1.sqlite"
        self.lock = threading.RLock()
        self.epoch = 0
        self.limit = mb * 1024**2
        self.usage = 0
        self.error = None
        self.touched = {}
        try:
            with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
                db.executescript("""
                PRAGMA auto_vacuum=FULL;
                CREATE TABLE IF NOT EXISTS thumbs(id TEXT PRIMARY KEY, used INTEGER, jpeg BLOB);
                CREATE INDEX IF NOT EXISTS recent ON thumbs(used);
                """)
                self.usage = db.execute("SELECT coalesce(sum(length(jpeg)),0) FROM thumbs").fetchone()[0]
                self.trim(db)
        except sqlite3.Error as exc:
            self.error = str(exc)
            self.limit = 0

    @staticmethod
    def key(device, m):
        return hashlib.sha256(repr((device, m.key, m.name, m.size, m.modified, m.taken)).encode()).hexdigest()

    def configure(self, mb, clear=False):
        with self.lock:
            self.epoch += 1
            self.limit = mb * 1024**2
            try:
                with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
                    if clear:
                        self.touched.clear()
                        db.execute("DELETE FROM thumbs")
                        self.usage = 0
                    self.trim(db)
            except sqlite3.Error as exc:
                self.error = str(exc)
                self.limit = 0

    def flush_touches(self, db):
        if self.touched:
            db.executemany("UPDATE thumbs SET used=? WHERE id=?", ((t, k) for k, t in self.touched.items()))
            self.touched.clear()

    def trim(self, db):
        if not self.limit or self.usage <= self.limit:
            return
        self.flush_touches(db)
        # Never materialize every row in a multi-GB cache to evict a few thumbnails.
        target = self.limit * 0.92
        while self.usage > target:
            rows = db.execute("SELECT id,length(jpeg) FROM thumbs ORDER BY used LIMIT 128").fetchall()
            if not rows:
                self.usage = 0
                break
            for key, size in rows:
                db.execute("DELETE FROM thumbs WHERE id=?", (key,))
                self.usage -= size
                if self.usage <= target:
                    break

    def get(self, key):
        with self.lock:
            if not self.limit:
                return
            try:
                with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
                    row = db.execute("SELECT jpeg FROM thumbs WHERE id=?", (key,)).fetchone()
                    if not row:
                        return
                    # Last-access times are hints, never movement records. Batch them before eviction.
                    self.touched[key] = time.time_ns()
                    if len(self.touched) >= 64:
                        self.flush_touches(db)
            except sqlite3.Error as exc:
                self.error = str(exc)
                return
        image = QImage.fromData(row[0], "JPEG")
        if not image.isNull():
            return image

    def put(self, key, image, epoch):
        if not self.limit or image.isNull():
            return
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, "JPEG", 85):
            return
        data = bytes(buffer.data())
        with self.lock:
            if epoch != self.epoch or len(data) > self.limit:
                return
            previous_usage = self.usage
            try:
                with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
                    self.touched.pop(key, None)
                    old = db.execute("SELECT length(jpeg) FROM thumbs WHERE id=?", (key,)).fetchone()
                    db.execute("INSERT OR REPLACE INTO thumbs VALUES (?,?,?)", (key, time.time_ns(), data))
                    self.usage += len(data) - (old[0] if old else 0)
                    self.trim(db)
            except sqlite3.Error as exc:
                self.error = str(exc)
                self.usage = previous_usage
