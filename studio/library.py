"""Device-specific album choices and replay-free move journal."""

import json
import re
import sqlite3
import string
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from pathlib import Path, PurePosixPath

DEMO = Path(__file__).resolve().parents[1] / "assets" / "demo"


@dataclass(frozen=True)
class Media:
    key: str
    folder: str
    name: str
    size: int
    modified: int
    taken: int
    duration: int = 0

    @property
    def video(self):
        return self.key.startswith("v")

    @property
    def path(self):
        return f"{self.folder}/{self.name}" if self.folder else self.name


def valid_path(path):
    return bool(
        path
        and all(
            p and not p.startswith(".") and p == p.strip() and not re.search(r'[\\:*?"<>|\x00-\x1f\x7f]', p)
            for p in path.split("/")
        )
        and path.split("/")[0].casefold() != "android"
    )


def album_path(name):
    name = name.strip()
    if not valid_path(name) or "/" in name or len(name.encode()) > 150 or name.endswith("."):
        raise ValueError("请输入有效图集名。不能以点开头或结尾，也不能包含路径符号。")
    return "Pictures/" + name


def same_file(a, b):
    return (a.key, a.path, a.size, a.modified) == (b.key, b.path, b.size, b.modified)


class Store:
    def __init__(self, path, device):
        self.path = path
        self.device = device
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS prefs(device TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS moves(id INTEGER PRIMARY KEY, device TEXT,
                before TEXT, after TEXT, state TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS moves_device_state ON moves(device,state,id);
            CREATE TABLE IF NOT EXISTS batches(move_id INTEGER PRIMARY KEY, batch TEXT NOT NULL);
            """)

    def query(self, sql, *params):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, params).fetchall()

    def prefs(self):
        rows = self.query("SELECT value FROM prefs WHERE device=?", self.device)
        try:
            values = json.loads(rows[0][0]) if rows else {}
        except (ValueError, TypeError):
            return {}
        if not isinstance(values, dict):
            return {}
        # Corrupt settings must never silently classify source directories as albums.
        for field in ("albums", "pinned"):
            if field in values:
                paths = values[field]
                if not isinstance(paths, list) or not all(isinstance(p, str) and p for p in paths):
                    values.pop(field)
        if "mode" in values and values["mode"] not in (0, 1, 2):
            values.pop("mode")
        if "desc" in values and not isinstance(values["desc"], bool):
            values.pop("desc")
        if "key" in values and not isinstance(values["key"], str):
            values.pop("key")
        return values

    def save(self, data):
        self.query("INSERT OR REPLACE INTO prefs VALUES (?,?)", self.device, json.dumps(data))

    @staticmethod
    def encode(media):
        return json.dumps(asdict(media))

    def begin(self, before, after, batch=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute(
                "INSERT INTO moves(device,before,after,state) VALUES (?,?,?,'moving')",
                (self.device, self.encode(before), self.encode(after)),
            ).lastrowid
            if batch:
                db.execute("INSERT INTO batches VALUES (?,?)", (row, batch))
            return row

    def state(self, row, state, after=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute(
                "UPDATE moves SET state=?,after=coalesce(?,after) WHERE id=? AND device=?",
                (state, self.encode(after) if after else None, row, self.device),
            )
            if changed.rowcount != 1:
                raise ValueError("移动记录已变化，请刷新后核对文件位置。")

    def operations(self, *states):
        slots = ",".join("?" for s in states)
        rows = self.query(
            f"SELECT id,before,after,state FROM moves WHERE device=? AND state IN ({slots}) ORDER BY id DESC",
            self.device,
            *states,
        )
        return [(n, Media(**json.loads(a)), Media(**json.loads(b)), state) for n, a, b, state in rows]

    def reconcile(self, items):
        """Classify interrupted actions by observed state. Never retry a write on connect."""
        interrupted = self.operations("moving", "undoing")
        self.unresolved_paths = set()
        if not interrupted:
            return []
        index = {m.path: m for m in items}
        unresolved = []
        for n, before, after, state in interrupted:
            a, b = index.get(before.path), index.get(after.path)
            if a and not b and same_file(a, before):
                self.state(n, "cancelled" if state == "moving" else "undone")
            elif b and not a and same_file(b, after):
                self.state(n, "done")
            else:
                self.unresolved_paths.update((before.path.casefold(), after.path.casefold()))
                unresolved.append(before.name)
        return unresolved


# F and S are reserved by the preview and skip actions.
ALBUM_KEYS = "1234567890" + "".join(c for c in string.ascii_uppercase if c not in "FS")
SORT_FIELDS = {
    "taken": "拍摄时间",
    "modified": "修改时间",
    "name": "文件名",
    "size": "文件大小",
    "format": "文件格式",
    "folder": "来源目录",
    "duration": "视频时长",
}


def natural(text):
    return tuple(int(p) if i % 2 else p.casefold() for i, p in enumerate(re.split(r"([0-9]+)", text)))


class Library:
    def __init__(self, items, albums, source=None, store=None):
        self.items = {m.key: m for m in items}
        self.albums = list(dict.fromkeys(albums))
        self.source, self.store = source, store
        self.local = getattr(source, "local", False) is True
        self.bindings = {}
        self.pinned = set()
        self.covers = {}
        self.history = []
        self._paths = None
        self.pending = []
        if store:
            self.pending = store.reconcile(items)
            prefs = store.prefs()
            keys = prefs.get("bindings")
            if isinstance(keys, dict):
                for path in self.albums:
                    key = keys.get(path)
                    if key == "" or (key in tuple(ALBUM_KEYS) and key not in self.bindings.values()):
                        self.bindings[path] = key
            covers = prefs.get("covers")
            if isinstance(covers, dict):
                self.covers = {p: k for p, k in covers.items() if isinstance(k, str) and k in self.items}
            self.pinned = set(prefs.get("pinned", [])) & set(self.albums)
            self.albums.sort(key=lambda p: p not in self.pinned)
            ids = dict(
                store.query(
                    "SELECT move_id,batch FROM batches JOIN moves ON moves.id=batches.move_id WHERE device=? AND state='done'",
                    store.device,
                )
            )
            self.history = [(n, a, b, ids.get(n)) for n, a, b, _ in reversed(store.operations("done"))]
        # Recover only contiguous, verified chains, including A → B → C for a single file.
        expected = {}
        history = []
        for entry in reversed(self.history):
            _, before, after, _ = entry
            current = expected.get(after.key, self.items.get(after.key))
            if current and same_file(current, after):
                history.append(entry)
                expected[after.key] = before
            else:
                expected[after.key] = None
        self.history = history[::-1]
        self.sort_field = "modified" if self.local else "taken"
        self.sort_items(self.sort_field)

    def sort_items(self, field):
        if field not in SORT_FIELDS:
            raise ValueError("不支持的排序方式")

        def value(k):
            m = self.items[k]
            if field == "name":
                return natural(m.name)
            if field == "format":
                return m.name.rpartition(".")[2].casefold(), natural(m.name)
            if field == "folder":
                return natural(m.folder), natural(m.name)
            return getattr(m, field)

        self.sort_field = field
        self.order_dirty = False
        self.order = sorted(self.items, key=value, reverse=True)
        self.rank = {key: i for i, key in enumerate(self.order)}

    def album_keys(self):
        assigned = {p: key for p, key in self.bindings.items() if p in self.albums}
        reserved = set(assigned.values())
        free = iter(c for c in "123456789" if c not in reserved)
        for p in self.albums:
            if p not in assigned:
                assigned[p] = next(free, "")
        return assigned

    def bind(self, path, key):
        if path not in self.albums or (key is not None and key != "" and key not in tuple(ALBUM_KEYS)):
            raise ValueError("无效的图集或快捷键")
        if key and any(v == key and p != path for p, v in self.bindings.items()):
            raise ValueError("该按键已固定给其他图集，请先解除绑定。")
        if key is None:
            self.bindings.pop(path, None)
        else:
            self.bindings[path] = key

    def pin(self, path):
        self.albums.remove(path)
        if path in self.pinned:
            self.pinned.remove(path)
            self.albums.insert(len(self.pinned), path)
        else:
            self.pinned.add(path)
            self.albums.insert(0, path)

    def reorder(self, path, target, below):
        if path == target:
            return
        self.albums.remove(path)
        if target in self.pinned:
            self.pinned.add(path)
        else:
            self.pinned.discard(path)
        self.albums.insert(self.albums.index(target) + int(below), path)

    def last_action(self):
        if not self.history:
            return []
        batch = self.history[-1][3]
        if not batch:
            return [self.history[-1]]
        rows = []
        for row in reversed(self.history):
            if row[3] != batch:
                break
            rows.append(row)
        return rows

    def groups(self):
        # Sorting by source folder can change after a move. Re-index once per rebuild,
        # keeping individual writes in a long batch cheap.
        if self.order_dirty:
            self.sort_items(self.sort_field)
        result = {a: [] for a in self.albums}
        queue = []
        for k in self.order:
            m = self.items[k]
            if m.folder in result:
                result[m.folder].append(m)
            else:
                queue.append(m)
        return result, queue

    def create(self, name):
        if self.local:
            folder = self.source.album_name(name)
        else:
            folder = album_path(name)
        if any(folder.casefold() == f.casefold() for f in self.folders()):
            raise ValueError("该目录已经存在，请在「管理图集」中勾选或换个名称。")
        if self.source:
            self.source.create(folder)
        return folder

    def folders(self):
        if self.local:
            return set(self.source.dirs) - {""}
        return set(self.albums) | {m.folder for m in self.items.values() if m.folder}

    @staticmethod
    def _pair(item):
        return item.folder, PurePosixPath(item.name).stem.casefold(), item.video

    def _index_paths(self):
        # Built once on the device worker. Only commit() changes a loaded item's path.
        paths = Counter(m.path.casefold() for m in self.items.values())
        self._pairs = Counter(self._pair(m) for m in self.items.values()) if self.source else Counter()
        self._paths = paths
        self._indexed_count = len(self.items)

    def preflight(self, plans):
        if self._paths is None or self._indexed_count != len(self.items):
            self._index_paths()
        targets = set()
        for item, folder in plans:
            target = replace(item, folder=folder).path.casefold()
            if self.store and (
                target in self.store.unresolved_paths or item.path.casefold() in self.store.unresolved_paths
            ):
                raise ValueError("该文件有未核实的移动记录，请核对原目录和目标目录后刷新。")
            if target in self._paths or target in targets:
                raise ValueError(f"目标目录或批次中存在同名文件「{item.name}」，未移动。")
            targets.add(target)
            if self.source and (item.folder, self._pair(item)[1], not item.video) in self._pairs:
                raise ValueError(f"「{item.name}」可能属于动态照片，请先确认配对文件，避免拆分移动。")

    def perform(
        self,
        item,
        folder,
        undo=False,
        batch=None,
        checked=False,
        *,
        sources=frozenset(),
    ):
        if self.items.get(item.key) != item:
            raise ValueError("素材已变化，请刷新。")
        if undo:
            if not self.history or self.history[-1][2] != item:
                raise ValueError("撤销记录与素材不一致。")
            row, before, _, _ = self.history[-1]
            folder = before.folder
        elif (
            folder not in self.albums
            or item.folder == folder
            or (item.folder in self.albums and item.folder not in sources)
        ):
            raise ValueError("目标图集或素材已变化。")
        target = replace(item, folder=folder)
        if not checked:
            self.preflight([(item, folder)])
        if not self.source:
            return None, target
        self.source.check(item, target)
        if undo:
            self.store.state(row, "undoing")
        else:
            row = self.store.begin(item, target, batch)
        moved = self.source.move(item, target)
        self.store.state(row, "undone" if undo else "done", None if undo else moved)
        return row, moved

    def commit(self, item, result, undo=False, batch=None):
        row, moved = result
        if self._paths is not None:
            indexes = [(self._paths, item.path.casefold(), moved.path.casefold())]
            if self.source:
                indexes.append((self._pairs, self._pair(item), self._pair(moved)))
            for index, old, new in indexes:
                index[old] -= 1
                if not index[old]:
                    del index[old]
                index[new] += 1
        self.items[item.key] = moved
        if self.sort_field == "folder" or (
            self.sort_field in ("modified", "taken", "duration")
            and getattr(item, self.sort_field) != getattr(moved, self.sort_field)
        ):
            self.order_dirty = True
        if undo:
            self.history.pop()
        else:
            self.history.append((row, item, moved, batch))


def demo_library():
    albums = [
        "Pictures/" + s
        for s in (
            "山野旅行",
            "毛孩子",
            "美食日记",
            "城市漫步",
            "森林与植物",
            "咖啡时光",
        )
    ]
    files = [
        "00.jpg",
        "sunset.mp4",
        "09.jpg",
        "12.jpg",
        "08.jpg",
        "sky.mp4",
        "13.jpg",
        "10.jpg",
        "02.jpg",
        "11.jpg",
        "14.jpg",
    ]
    files += ["01.jpg", "03.jpg", "04.jpg", "05.jpg", "06.jpg", "07.jpg"]
    items = []
    for i, name in enumerate(files):
        video = name.endswith(".mp4")
        folder = "DCIM/Camera" if i < 11 else albums[i - 11]
        stamp = 1797883110 - i * 7624
        items.append(
            Media(
                ("v" if video else "p") + str(i),
                folder,
                name,
                (DEMO / name).stat().st_size,
                stamp,
                stamp,
                8000 if video else 0,
            )
        )
    return Library(items, albums)
