"""Workspace settings are independent of media, album order and the move journal."""

import json
from dataclasses import asdict, dataclass, replace

EDGES = {"left": "左侧", "right": "右侧", "top": "顶部", "bottom": "底部"}
POS = {"albums": "我的图集", "media": "待分类"}
RATIOS = {"auto": 0, "original": 0, "1:1": 1, "4:3": 0.75, "16:9": 0.5625, "9:16": 16 / 9}
BACKGROUNDS = {
    "夜色": "#141821",
    "纯黑": "#000000",
    "石墨灰": "#454952",
    "浅灰": "#e4e8ef",
    "白色": "#ffffff",
}


@dataclass(frozen=True)
class Layout:
    albums: str = "left"
    media: str = "right"
    outer: str = "albums"
    show_albums: bool = True
    show_media: bool = True
    aw: int = 0
    mw: int = 0
    ah: int = 0
    mh: int = 0
    locked: bool = False
    adaptive: bool = True
    immersive: bool = False
    album_style: str = "list"
    album_columns: int = 0
    cover: int = 48
    font: int = 14
    covers: bool = True
    counts: bool = True
    numbers: bool = True
    flow: str = "auto"
    columns: int = 1
    thumb: int = 252
    ratio: str = "auto"
    crop: bool = True
    gap: int = 6
    filename: bool = False
    date: bool = False
    filesize: bool = False
    duration: bool = True
    video_badge: bool = True
    background: str = "夜色"
    fit: str = "fit"
    info: str = "top"
    navigation: bool = True
    auto_hide: bool = False

    def dock(self, panel, edge):
        if panel == "preview":
            panel = next((p for p in POS if getattr(self, "show_" + p) and getattr(self, p) == edge), None)
            if not panel:
                return self
            edge = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}[edge]
        other = "media" if panel == "albums" else "albums"
        change = {panel: edge, "show_" + panel: True}
        if getattr(self, other) == edge:
            change[other] = getattr(self, panel)
        return replace(self, **change)

    @classmethod
    def read(cls, data):
        if not isinstance(data, dict):
            return cls()
        choices = {
            "albums": EDGES,
            "media": EDGES,
            "outer": POS,
            "ratio": RATIOS,
            "background": BACKGROUNDS,
            "fit": ("fit", "original", "width", "height"),
            "info": ("top", "bottom", "off"),
            "flow": ("auto", "vertical", "horizontal"),
            "album_style": ("list", "compact", "large", "grid"),
        }
        bounds = {
            "aw": (0, 16000),
            "mw": (0, 16000),
            "ah": (0, 16000),
            "mh": (0, 16000),
            "cover": (24, 128),
            "font": (11, 20),
            "thumb": (60, 300),
            "columns": (0, 6),
            "album_columns": (0, 6),
            "gap": (2, 12),
        }
        clean = {}
        for key, default in asdict(cls()).items():
            value = data.get(key)
            if type(value) is not type(default):
                continue
            if key in choices and value not in choices[key]:
                continue
            if key in bounds and not bounds[key][0] <= value <= bounds[key][1]:
                continue
            clean[key] = value
        spec = cls(**clean)
        return spec if spec.albums != spec.media else cls()


PRESETS = {
    "经典三栏": Layout(),
    "左右反转": Layout(albums="right", media="left"),
    "底部胶片": Layout(media="bottom", ratio="16:9", thumb=158),
    "底部图集": Layout(albums="bottom", album_style="compact"),
    "多列网格": Layout(columns=3, thumb=120, ratio="1:1", gap=4),
    "极简分类": Layout(show_media=False),
    "沉浸分类": Layout(immersive=True, albums="bottom", show_media=False, album_style="compact", locked=True),
}
CLASSIC = next(iter(PRESETS))


class LayoutBook:
    """Keep a working copy per source type and explicit, named presets shared between sources."""

    def __init__(self, prefs):
        self.settings = prefs.settings
        self.initial = Layout(aw=prefs.left, mw=prefs.right)
        try:
            raw = json.loads(self.settings.value("layouts/v1", "{}"))
            if not isinstance(raw, dict):
                raw = {}
        except (ValueError, TypeError):
            raw = {}

        def read_group(key):
            data = raw.get(key)
            return (
                {k: Layout.read(v) for k, v in data.items() if k and k not in PRESETS and isinstance(v, dict)}
                if isinstance(data, dict)
                else {}
            )

        if raw:
            self.initial = Layout()
        self.custom = read_group("custom")
        self.last = read_group("last")
        self.default = raw.get("default")
        if self.default not in self.names():
            self.default = CLASSIC
        self.restore = raw.get("restore", True) is not False
        self.active = {}

    def names(self):
        return list(PRESETS) + list(self.custom)

    def get(self, name):
        return PRESETS[name] if name in PRESETS else self.custom[name]

    def current(self, source):
        if source not in self.active:
            base = self.initial if self.default == CLASSIC and self.restore else self.get(self.default)
            self.active[source] = self.last.get(source, base) if self.restore else base
        return self.active[source]

    def save(self, source=None, spec=None):
        if source:
            self.active[source] = self.last[source] = spec
        data = {"last": self.last, "custom": self.custom, "default": self.default, "restore": self.restore}
        self.settings.setValue("layouts/v1", json.dumps(data, default=asdict, ensure_ascii=False))

    def put(self, name, spec, old=None):
        name = name.strip()
        if not name or not name.isprintable() or len(name) > 28 or (name != old and name in self.names()):
            raise ValueError("换个未使用的名称，长度为 1 至 28 个字符。")
        if old:
            self.custom.pop(old)
            if old == self.default:
                self.default = name
        self.custom[name] = spec
        self.save()

    def remove(self, name):
        del self.custom[name]
        if name == self.default:
            self.default = CLASSIC
        self.save()
