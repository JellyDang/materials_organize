"""Single-user primary storage. Never fall back to raw file moves or deletions."""

import hashlib
import re
import shlex
import time

from scripts import device_probe as probe
from scripts.check_device import find_adb

from .library import Library, Media, Store, same_file, valid_path

ROOT = "/storage/emulated/0/"
quote = shlex.quote


def detect():
    adb = probe.Adb(find_adb())
    adb.connect(None, 0)
    return adb


def parse_rows(text, video, dated):
    if text.strip() == "No result found.":
        return [], 0
    pattern = (
        r"Row: (\d+) _id=(\d+), _size=(\d+|NULL), date_modified=(\d+|NULL), "
        + (r"datetaken=(\d+|NULL), " if dated else "")
        + (r"duration=(\d+|NULL), " if video else "")
        + r"_data=(.*)"
    )
    result, skipped = [], 0
    for i, line in enumerate(text.strip("\n").split("\n")):
        match = re.fullmatch(pattern, line)
        if not match or int(match[1]) != i:
            raise probe.ProjectionError("无法完整读取媒体列表，请解锁手机并运行兼容性检测。")
        path = match.groups()[-1]
        if path.startswith(ROOT):
            path = path[len(ROOT) :]
        elif path.startswith("/sdcard/"):
            path = path[8:]
        else:
            skipped += 1
            continue
        if not valid_path(path) or match[3] in ("NULL", "0"):
            skipped += 1
            continue
        folder, _, name = path.rpartition("/")
        modified = int(match[4]) if match[4].isdigit() else 0
        taken = int(match[5]) // 1000 if dated and match[5].isdigit() else 0
        duration = int(match.groups()[-2]) if video and match.groups()[-2].isdigit() else 0
        result.append(
            Media(
                ("v" if video else "p") + match[2],
                folder,
                name,
                int(match[3]),
                modified,
                taken or modified,
                duration,
            )
        )
    return result, skipped


class Phone:
    def __init__(self, adb):
        self.adb = adb
        self.device = hashlib.sha256(adb.serial.encode()).hexdigest()[:24]
        self.info = probe.identity(adb)
        self.sdk = int(self.info["sdk"] or 0)
        self.label = self.info["market_name"] or self.info["model"] or "Android"
        self.skipped = 0

    def uri(self, video):
        table = "video/media" if video else "images/media"
        volume = "external_primary" if self.sdk >= 29 else "external"
        return f"content://media/{volume}/{table}"

    def query(self, video, key=None, verify=None):
        uri = self.uri(video)
        if key:
            uri += "/" + str(int(key[1:]))
        for dated in (True, False):
            cols = (
                "_id:_size:date_modified:"
                + ("datetaken:" if dated else "")
                + ("duration:" if video else "")
                + "_data"
            )
            cmd = f"content query --uri {uri} --projection {cols}"
            if self.sdk >= 29:
                cmd += " --where " + quote("is_pending=0" + (" AND is_trashed=0" if self.sdk >= 30 else ""))
            if verify:
                # Run both read-only checks in one ADB round trip. Never combine a write with a retry.
                cmd = self.status_command(*verify) + "\n" + cmd
            try:
                raw = self.adb.shell(cmd, timeout=20 if key else 120)
                if verify:
                    size, separator, raw = raw.partition("\n")
                    if not separator or size.strip() != str(verify[0].size):
                        return [], 0
                if "SecurityException" in raw and not raw.startswith("Row: "):
                    raise probe.ProbeError("手机拒绝读取媒体库，请检查授权。")
                return parse_rows(raw, video, dated)
            except probe.ProjectionError:
                if not dated:
                    raise

    def load(self, db):
        items = []
        self.skipped = 0
        for video in [False, True]:
            batch, skipped = self.query(video)
            items.extend(batch)
            self.skipped += skipped
        store = Store(db, self.device)
        return Library(items, store.prefs().get("albums", []), self, store)

    def writable(self):
        if self.sdk < 29:
            raise ValueError("此系统仅支持浏览。需要 Android 10 或以上的媒体库移动接口。")

    def create(self, folder):
        self.writable()
        if not valid_path(folder) or not re.fullmatch("Pictures/[^/]+", folder):
            raise ValueError("图集路径无效。")
        path = quote(ROOT + folder)
        reply = self.adb.shell(f"if mkdir {path} 2>/dev/null; then echo created; else echo refused; fi")
        if reply.strip() != "created":
            raise ValueError("未能创建目录。请检查是否已存在同名目录或手机限制了写入。")

    def status_command(self, src, dest):
        a, b = quote(ROOT + src.path), quote(ROOT + dest.path)
        folder = quote(ROOT + dest.folder)
        return (
            f"if [ -f {a} ] && [ ! -L {a} ] && [ -d {folder} ] && [ ! -L {folder} ] "
            f"&& [ ! -e {b} ] && [ ! -L {b} ]; then stat -c %s {a}; else echo conflict; fi"
        )

    def check(self, src, dest):
        self.writable()
        if not (
            valid_path(src.path)
            and valid_path(dest.path)
            and valid_path(dest.folder)
            and valid_path(src.folder)
            and src.name == dest.name
            and src.key == dest.key
        ):
            raise ValueError("源文件或目标目录不支持安全移动。")
        if not src.modified:
            raise ValueError("文件已变化、目标目录不可用或已有同名文件。请刷新后核对。")
        rows, _ = self.query(src.video, src.key, verify=(src, dest))
        if len(rows) != 1 or not same_file(rows[0], src):
            raise ValueError("文件已变化、目标目录不可用或已有同名文件。请刷新后核对。")

    def move(self, src, dest):
        # Bind only the relative directory. Android performs its own path and collision checks.
        uri = self.uri(src.video) + "/" + str(int(src.key[1:]))
        binding = quote("relative_path:s:" + dest.folder + "/")
        where = quote(f"_size={src.size} AND date_modified={src.modified}")
        self.adb.shell(f"content update --uri {uri} --bind {binding} --where {where}", timeout=40)
        for delay in [0, 0.3, 0.9]:
            time.sleep(delay)
            rows, _ = self.query(src.video, src.key, verify=(dest, src))
            if (
                len(rows) == 1
                and rows[0].key == src.key
                and rows[0].path == dest.path
                and rows[0].size == src.size
            ):
                return rows[0]
        raise ValueError("未能确认移动结果。请刷新并核对手机相册，不会自动重试。")

    def read(self, m, start, length):
        if not valid_path(m.path) or start < 0 or length < 0:
            raise ValueError("素材路径或读取范围无效。")
        block = 65536
        offset, extra = divmod(start, block)
        n = (length + extra + block - 1) // block
        cmd = f"dd if={quote(ROOT + m.path)} bs={block} skip={offset} count={n} 2>/dev/null"
        data = self.adb.run("exec-out", cmd, timeout=35, binary=True)
        chunk = data[extra : extra + length]
        if len(chunk) != length:
            raise OSError("读取不完整，请检查手机连接并刷新。")
        return chunk
