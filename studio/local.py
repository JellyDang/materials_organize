"""A folder library. All moves stay on one volume and must never replace an existing file."""

import ctypes
import hashlib
import os
import re
import stat
import sys
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import RLock

from .library import Library, Media, Store

IMAGES = {
    ".jpg",
    ".jpeg",
    ".jfif",
    ".png",
    ".bmp",
    ".webp",
    ".heic",
    ".heif",
    ".avif",
    ".gif",
    ".tif",
    ".tiff",
}
VIDEOS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".3gp", ".mpeg", ".mpg", ".mts", ".m2ts"}
PACKAGES = {".photoslibrary", ".photolibrary", ".aplibrary", ".app", ".bundle", ".framework", ".lrdata"}
RESERVED = re.compile(r"(?:CON|AUX|PRN|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", re.IGNORECASE)


def album_name(name):
    name = name.strip()
    if (
        not name
        or name.startswith(".")
        or name.endswith(".")
        or len(name.encode()) > 150
        or re.search(r'[\\/:*?"<>|\x00-\x1f\x7f]', name)
        or RESERVED.fullmatch(name)
        or Path(name).suffix.lower() in PACKAGES
    ):
        raise ValueError("请输入有效的文件夹名称，不能使用路径、系统保留名或隐藏目录。")
    return name


def excluded(s):
    return (
        stat.S_ISLNK(s.st_mode)
        or getattr(s, "st_flags", 0) & getattr(stat, "UF_HIDDEN", 0)
        or getattr(s, "st_file_attributes", 0)
        & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_HIDDEN)
    )


def identity(s):
    return s.st_dev, s.st_ino


def media_key(s, video):
    return f"{'v' if video else 'p'}{s.st_dev}-{s.st_ino}"


@contextmanager
def directory_fd(path, expected):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if identity(os.fstat(fd)) != expected:
            raise ValueError("目录已变化，请刷新。")
        yield fd
    finally:
        os.close(fd)


def rename_exclusive(src, dst, old_dir, new_dir):
    if os.name == "nt":
        # On Windows os.rename fails if the destination exists, unlike POSIX.
        os.rename(src, dst)
        return
    with directory_fd(src.parent, old_dir) as a, directory_fd(dst.parent, new_dir) as b:
        libc = ctypes.CDLL(None, use_errno=True)
        if sys.platform == "darwin":
            rename, flag = libc.renameatx_np, 4  # RENAME_EXCL
        else:
            rename, flag = libc.renameat2, 1  # RENAME_NOREPLACE
        if rename(a, os.fsencode(src.name), b, os.fsencode(dst.name), flag):
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), str(dst))


class LocalFolder:
    local = True
    album_name = staticmethod(album_name)

    def __init__(self, root):
        root = Path(root)
        if root.is_symlink() or root.is_junction():
            raise ValueError("请选择实际的素材目录。")
        self.root = root.resolve(strict=True)
        if not self.root.is_dir() or any(
            p.suffix.lower() in PACKAGES for p in (self.root, *self.root.parents)
        ):
            raise ValueError("请选择普通文件夹，不能直接整理应用或系统照片图库的内部文件。")
        self.dirs = {"": identity(self.root.stat())}
        key = os.path.normcase(str(self.root)), self.dirs[""]
        self.device = "local-" + hashlib.sha256(repr(key).encode()).hexdigest()
        self.label = "本地 · " + (self.root.name or str(self.root))
        self.skipped = 0
        self.lock = RLock()

    def directory(self, folder):
        path = self.root / folder
        if (
            folder not in self.dirs
            or identity(path.lstat()) != self.dirs[folder]
            or path.resolve(strict=True) != path
        ):
            raise ValueError("目录已变化或与扫描时不一致，请刷新素材库。")
        return path

    def load(self, db, cancel=None, progress=None, previous=None):
        """Walk only real directories. Reuse unchanged records on manual refresh."""
        pending = [""]
        items = {}
        visited = 0
        while pending:
            if cancel and cancel.is_set():
                return None
            folder = pending.pop()
            try:
                entries = os.scandir(self.directory(folder))
            except OSError:
                if not folder:
                    raise
                self.skipped += 1
                del self.dirs[folder]
                continue
            with entries:
                for entry in entries:
                    if cancel and cancel.is_set():
                        return None
                    visited += 1
                    if progress and visited % 200 == 0:
                        progress(visited, len(items))
                    name = entry.name
                    if name.startswith(".") or not name.isprintable() or "\\" in name:
                        continue
                    try:
                        # Windows DirEntry.stat may return zero for the file index.
                        s = os.lstat(entry.path) if os.name == "nt" else entry.stat(follow_symlinks=False)
                    except OSError:
                        self.skipped += 1
                        continue
                    ext = os.path.splitext(name)[1].lower()
                    if excluded(s) or s.st_dev != self.dirs[""][0]:
                        self.skipped += 1
                        continue
                    if stat.S_ISDIR(s.st_mode):
                        if ext not in PACKAGES:
                            sub = f"{folder}/{name}" if folder else name
                            self.dirs[sub] = identity(s)
                            pending.append(sub)
                        continue
                    if ext not in IMAGES and ext not in VIDEOS:
                        continue
                    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or not s.st_size or not s.st_ino:
                        self.skipped += 1
                        continue
                    key = media_key(s, ext in VIDEOS)
                    old = previous.get(key) if previous else None
                    if old and (old.folder, old.name, old.size, old.modified) == (
                        folder,
                        name,
                        s.st_size,
                        s.st_mtime_ns,
                    ):
                        items[key] = old
                    else:
                        items[key] = Media(key, folder, name, s.st_size, s.st_mtime_ns, int(s.st_mtime))
        if cancel and cancel.is_set():
            return None
        store = Store(db, self.device)
        albums = [p for p in store.prefs().get("albums", []) if p and p in self.dirs]
        return Library(list(items.values()), albums, self, store)

    def create(self, folder):
        if album_name(folder) != folder:
            raise ValueError("图集名称无效。")
        path = self.directory("") / folder
        path.mkdir()
        self.dirs[folder] = identity(path.lstat())

    @staticmethod
    def verify(item, s):
        if (
            excluded(s)
            or not stat.S_ISREG(s.st_mode)
            or s.st_nlink != 1
            or (media_key(s, item.video), s.st_size, s.st_mtime_ns) != (item.key, item.size, item.modified)
        ):
            raise ValueError("原文件已变化，请刷新后再操作。")

    def path(self, item):
        if not item.name or Path(item.name).name != item.name or item.name.startswith("."):
            raise ValueError("文件名无效。")
        path = self.directory(item.folder) / item.name
        self.verify(item, path.lstat())
        return path

    def check(self, src, dest):
        if replace(src, folder=dest.folder) != dest:
            raise ValueError("目标文件不匹配。")
        a = self.path(src)
        b = self.directory(dest.folder) / dest.name
        if os.path.lexists(b):
            raise ValueError(f"目标已有同名文件「{dest.name}」，未覆盖。")
        return a, b

    def move(self, src, dest):
        # Keep this app's preview handles closed during rename (particularly on Windows).
        with self.lock:
            a, b = self.check(src, dest)
            rename_exclusive(a, b, self.dirs[src.folder], self.dirs[dest.folder])
            self.path(dest)
            if os.path.lexists(a):
                raise ValueError("原位置仍有文件，请刷新核对。")
            return dest

    def read(self, item, start, length):
        if start < 0 or length < 0 or start + length > item.size:
            raise ValueError("读取范围无效。")
        with self.lock, self.path(item).open("rb") as stream:
            self.verify(item, os.fstat(stream.fileno()))
            stream.seek(start)
            data = stream.read(length)
            if len(data) != length:
                raise OSError("文件读取不完整，请刷新素材库。")
            return data
