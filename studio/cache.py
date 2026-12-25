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
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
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
        return hashlib.sha256(
            repr((device, m.key, m.name, m.size, m.modified, m.taken)).encode()
        ).hexdigest()

    def configure(self, mb, clear=False):
        with self.lock:
            self.epoch += 1
            self.limit = mb * 1024**2
            try:
                with closing(sqlite3.connect(self.path)) as db, db:
                    if clear:
                        db.execute("DELETE FROM thumbs")
                        self.usage = 0
                    self.trim(db)
            except sqlite3.Error as exc:
                self.error = str(exc)
                self.limit = 0

    def trim(self, db):
        if not self.limit or self.usage <= self.limit:
            return
        for key, size in db.execute("SELECT id,length(jpeg) FROM thumbs ORDER BY used").fetchall():
            db.execute("DELETE FROM thumbs WHERE id=?", (key,))
            self.usage -= size
            if self.usage <= self.limit * 0.92:
                break

    def get(self, key):
        with self.lock:
            if not self.limit:
                return
            try:
                with closing(sqlite3.connect(self.path)) as db, db:
                    row = db.execute("SELECT jpeg FROM thumbs WHERE id=?", (key,)).fetchone()
                    if row:
                        db.execute("UPDATE thumbs SET used=? WHERE id=?", (time.time_ns(), key))
                        image = QImage.fromData(row[0], "JPEG")
                        if not image.isNull():
                            return image
            except sqlite3.Error as exc:
                self.error = str(exc)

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
            try:
                with closing(sqlite3.connect(self.path)) as db, db:
                    old = db.execute("SELECT length(jpeg) FROM thumbs WHERE id=?", (key,)).fetchone()
                    db.execute("INSERT OR REPLACE INTO thumbs VALUES (?,?,?)", (key, time.time_ns(), data))
                    self.usage += len(data) - (old[0] if old else 0)
                    self.trim(db)
            except sqlite3.Error as exc:
                self.error = str(exc)
