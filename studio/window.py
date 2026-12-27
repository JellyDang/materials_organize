import sqlite3
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QObject,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QAction, QIcon, QKeySequence, QMovie, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QSlider,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
)

from .actions import DesktopActions
from .cache import Thumbnails
from .classification import Classification
from .library import ALBUM_KEYS, DEMO, demo_library
from .options import Preferences
from .phone import Phone, detect
from .preview import FrameGrabber, Stream, VideoBuffer, decode
from .sources import Sources
from .update_dialog import UpdateDialog
from .widgets import (
    BLUE,
    CENTER,
    INK,
    LOGO,
    SOFT,
    STYLE,
    Photo,
    Rail,
    box,
    button,
    clock,
    icon,
    label,
    line,
    svg,
)
from .workspace import Workspace


class Dispatch(QObject):
    done = Signal(object, object, object)
    progress = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.closed = False
        self.workers = {
            k: ThreadPoolExecutor(n)
            for k, n in (
                ("monitor", 1),
                ("updates", 1),
                ("device", 1),
                ("preview", 2),
                ("thumb", 2),
            )
        }
        self.done.connect(self.finish, Qt.ConnectionType.QueuedConnection)

    def submit(self, lane, work, callback):
        def run():
            try:
                value, error = work(), None
            except Exception as e:  # noqa: BLE001 - report worker failures to the UI
                value, error = None, str(e) or "操作失败，请刷新后重试。"
            if not self.closed:
                self.done.emit(callback, value, error)

        if not self.closed:
            self.workers[lane].submit(run)

    def finish(self, callback, value, error):
        if not self.closed:
            callback(value, error)

    def close(self):
        self.closed = True
        for pool in self.workers.values():
            pool.shutdown(wait=False, cancel_futures=True)


class Window(QMainWindow, Workspace, DesktopActions, Sources, Classification):
    WAITING_TITLE = "连接你的手机"

    def __init__(self, demo=False, directory=None):
        super().__init__()
        self.setWindowTitle("素材整理助手")
        self.setStyleSheet(STYLE)
        self.setWindowIcon(QIcon(svg(LOGO, 64, 64, "0 0 40 40")))
        self.setMinimumSize(740, 480)
        self.jobs = Dispatch()
        self.shortcuts = []
        self.setup_classification()
        self.lib = self.stream = None
        self.frames = None
        self.frame_tasks = deque()
        self.moves = deque()
        self.undo_requested = False
        self.save_position = QTimer(self)
        self.save_position.setSingleShot(True)
        self.save_position.timeout.connect(self.save)
        self.blocked = False
        self.ready = self.busy = self.polling = self.focused = False
        self.failed = self.serial = None
        self.session = self.count = self.mode = 0
        self.desc = True
        self.key = None
        self.gif = None
        self.queue = []
        self.cache, self.inflight = OrderedDict(), set()
        self.data = directory or Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        )
        self.data.mkdir(parents=True, exist_ok=True)
        self.opts = Preferences(self.data)
        self.disk = Thumbnails(self.data, self.opts.disk)
        self.save_audio = QTimer(self)
        self.save_audio.setSingleShot(True)
        self.save_audio.timeout.connect(self.opts.save)
        self.browsing = None
        self.buffer = None
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.jobs.progress.connect(self.scan_progress, Qt.ConnectionType.QueuedConnection)
        self.build_wait()
        self.build_work()
        self.init_workspace()
        self.updater = UpdateDialog(self)
        if QApplication.platformName() == "cocoa":
            action = QAction("关于素材整理助手", self)
            action.setMenuRole(QAction.MenuRole.AboutRole)
            action.triggered.connect(lambda: self.about())
            self.menuBar().addMenu("帮助").addAction(action)
        self.apply_playback()
        self.setup_keys()
        self.search.installEventFilter(self)
        self.init_media_drag()
        self.resize(1260, 800)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(2000)
        if demo:
            self.demo()
        else:
            self.poll()

    def dropped_folder(self, event):
        if self.busy or self.moves or self.pages.currentWidget() != self.waiting:
            return None
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            path = Path(urls[0].toLocalFile())
            if path.is_dir():
                return path

    def dragEnterEvent(self, event):
        if self.dropped_folder(event):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self, event):
        path = self.dropped_folder(event)
        if path:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.open_folder(path)

    def build_work(self):
        self.work, layout = box(False, 0, 0, "surface")
        self.pages.addWidget(self.work)
        self.header, h = box(True, 6, (16, 0, 13, 0))
        self.header.setFixedHeight(70)
        brand = label("")
        brand.setPixmap(svg(LOGO, 36, 36, "0 0 40 40"))
        h.addWidget(brand)
        self.brand = label("素材整理", 18, INK, True)
        h.addWidget(self.brand)
        h.addStretch()
        segment, sg = box(True, 2, 4, "bar")
        self.tabs = []
        for i, symbol in enumerate(["all", "image", "video"]):
            tab = button("", lambda i=i: self.filter(i), style="tab")
            tab.setCheckable(True)
            tab.setProperty("symbol", symbol)
            self.tabs.append(tab)
            sg.addWidget(tab)
        segment.setFixedHeight(42)
        h.addWidget(segment)
        h.addStretch()
        self.undo = button("撤销", self.revert, "undo", "撤销上一次分类  Ctrl / ⌘ Z")
        h.addWidget(self.undo)
        self.refresh_btn = button("", self.reload, "reload", "刷新当前素材库或重置演示")
        h.addWidget(self.refresh_btn)
        self.home_btn = button("返回首页", self.home, "exit", "返回首页，切换素材来源")
        self.layout_btn = button("布局", self.layout_menu, "layout", "布局与显示设置")
        h.addWidget(self.layout_btn)
        h.addWidget(button("", self.settings, "gear", "设置"))
        h.addWidget(self.home_btn)
        layout.addWidget(self.header)
        self.top_line = line()
        layout.addWidget(self.top_line)
        self.outer_split = QSplitter(Qt.Orientation.Horizontal)
        self.split = b = QSplitter(Qt.Orientation.Horizontal)
        b.setHandleWidth(4)
        b.setChildrenCollapsible(False)
        self.outer_split.addWidget(b)
        layout.addWidget(self.outer_split, 1)
        self.left, l = box(False, 6, (0, 12, 0, 10))
        b.addWidget(self.left)
        head, a = box(True, 4, (16, 0, 12, 0))
        a.addWidget(label("我的图集", 16, INK, True))
        a.addStretch()
        self.add_album = button("", self.create, "new", "新建图集  Ctrl / ⌘ N", "primary")
        a.addWidget(self.add_album)
        self.album_head = head
        l.addWidget(head)
        search, s = box(True, 0, (13, 5, 13, 4))
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索图集")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.albums)
        self.search.setToolTip("按回车离开搜索框")
        self.search.returnPressed.connect(self.search.clearFocus)
        s.addWidget(self.search)
        self.search_box = search
        l.addWidget(search)
        self.empty_albums = label("请新建或勾选图集", 13, SOFT)
        l.addWidget(self.empty_albums, 0, CENTER)
        self.alist = Rail(True, self.thumb, lambda row: self.assign(row[0]))
        self.alist.menu.connect(self.album_menu)
        self.alist.dropped.connect(self.reorder)
        l.addWidget(self.alist, 1)
        self.album_line = line()
        l.addWidget(self.album_line)
        self.manage_btn = button("管理图集", self.manage, "settings", "选择已有目录作为图集")
        l.addWidget(self.manage_btn)
        self.back_btn = button(
            "返回待分类",
            lambda: self.browse() if self.browsing else self.set_sources(),
            "prev",
            "结束浏览  Esc",
            "primary",
        )
        l.addWidget(self.back_btn)
        self.middle, mid = box(False, 0, 0, "canvas")
        b.addWidget(self.middle)
        bar, t = box(True, 4, (15, 6, 10, 6))
        self.name = label("", 13, "#e6ebf7", True)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        t.addWidget(self.name, 1)
        self.batch_hint = label("", 12, "#e6ebf7", True)
        self.batch_hint.hide()
        t.addWidget(self.batch_hint)
        self.reveal_btn = button("", self.reveal, "folder", "在电脑中显示文件位置", "dark")
        t.addWidget(self.reveal_btn)
        self.tools = []
        for glyph, fn, tip in [
            ("minus", lambda: self.photo.zoom(0.8), "缩小"),
            ("plus", lambda: self.photo.zoom(1.25), "放大"),
            ("rotate", self.rotate, "旋转预览"),
        ]:
            btn = button("", fn, glyph, tip, "dark")
            self.tools.append(btn)
            t.addWidget(btn)
        t.addWidget(button("", self.focus, "expand", "切换大图模式  F / Esc", "dark"))
        self.full_exit = button("退出全屏", self.immersive, "exit", "退出全屏  Esc", "dark")
        t.addWidget(self.full_exit)
        self.full_exit.hide()
        self.preview_bar = bar
        mid.addWidget(bar)
        self.stage = QStackedWidget()
        self.photo, self.video = Photo(), QVideoWidget()
        self.photo.double.connect(self.focus)
        self.stage.addWidget(self.photo)
        self.stage.addWidget(self.video)
        mid.addWidget(self.stage, 1)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.positionChanged.connect(self.position)
        self.player.durationChanged.connect(self.duration_changed)
        self.player.playbackStateChanged.connect(self.play_icon)
        self.player.errorOccurred.connect(self.video_error)
        self.video.videoSink().videoFrameChanged.connect(self.frame_ready)
        self.transport, tr = box(True, 5, (8, 4, 8, 0))
        self.play = button("", self.play_pause, "play", "播放 / 暂停  空格", "dark")
        tr.addWidget(self.play)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.seek.sliderReleased.connect(lambda: self.player.setPosition(self.seek.value()))
        tr.addWidget(self.seek, 1)
        self.elapsed = label("00:00 / 00:00", 12, "#fff")
        tr.addWidget(self.elapsed)
        self.mute = button("", self.toggle_sound, "sound", "静音开关", "dark")
        tr.addWidget(self.mute)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(65)
        self.volume.setAccessibleName("视频音量")
        self.volume.valueChanged.connect(self.volume_changed)
        tr.addWidget(self.volume)
        self.speed = button("1×", self.rate, tip="切换播放倍速", style="dark")
        tr.addWidget(self.speed)
        mid.addWidget(self.transport)
        nav, n = box(True, 10, (8, 10, 8, 12))
        n.addStretch()
        n.addWidget(button("", lambda: self.step(-1), "prev", "上一条  ←", "dark"))
        self.index = label("", 13, "#e0e5ef")
        n.addWidget(self.index)
        n.addWidget(button("", lambda: self.step(1), "next", "下一条 / 跳过  →", "dark"))
        n.addStretch()
        self.nav = nav
        mid.addWidget(nav)
        self.right, r = box(False, 0, (0, 12, 0, 0))
        b.addWidget(self.right)
        rh, rt = box(True, 0, (6, 0, 4, 7))
        self.rail_title = button("待分类 ▾", self.choose_sources, tip="选择待分类来源")
        self.rail_title.setStyleSheet(
            "QPushButton {font-size:14px;font-weight:600;padding:5px 3px;} QPushButton:hover {background:#edf1fc;color:#354fdb;}"
        )
        rt.addWidget(self.rail_title)
        rt.addStretch()
        self.multi_btn = button(
            "多选",
            lambda: self.multi(not self.rail.multi),
            tip="多选、Shift 连选或 Ctrl / ⌘ 点选",
            style="link",
        )
        self.multi_btn.setCheckable(True)
        rt.addWidget(self.multi_btn)
        self.sortbtn = button("", self.sort_menu, "up", "排序方式")
        rt.addWidget(self.sortbtn)
        self.rail_head = rh
        r.addWidget(rh)
        self.batch_bar, batch = box(True, 0, (14, 0, 10, 4))
        self.selection_count = label("", 12, BLUE, True)
        batch.addWidget(self.selection_count)
        batch.addStretch()
        self.pick_all = button("全选", self.all_items, tip="全选当前筛选结果", style="link")
        batch.addWidget(self.pick_all)
        self.batch_bar.hide()
        r.addWidget(self.batch_bar)
        self.rail = Rail(False, self.thumb, None)
        self.rail.picked.connect(self.pick)
        r.addWidget(self.rail, 1)
        self.left.setMinimumWidth(174)
        self.right.setMinimumWidth(158)
        self.middle.setMinimumSize(384, 116)
        self.bottom_line = line()
        layout.addWidget(self.bottom_line)
        foot, f = box(True, 14, (15, 0, 15, 0))
        self.foot = foot
        foot.setFixedHeight(40)
        self.tag = label("", 12, BLUE, True)
        f.addWidget(self.tag)
        self.status = label("", 13, SOFT)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        f.addWidget(self.status, 1)
        self.progress = label("", 12, SOFT)
        self.cancel_btn = button("停止批次", self.cancel_batch, style="link")
        self.cancel_btn.hide()
        f.addWidget(self.cancel_btn)
        f.addWidget(self.progress)
        layout.addWidget(foot)

    def setup_keys(self):
        for key, fn in [
            ("Left", lambda: self.step(-1)),
            ("Right", lambda: self.step(1)),
            ("S", lambda: self.step(1)),
            ("F", self.focus),
            ("F11", self.immersive),
            ("Ctrl+Shift+L", self.layout_menu),
            ("Space", self.play_pause),
            ("Escape", self.escape),
            ("Ctrl+N", self.create),
            ("Ctrl+Z", self.revert),
            ("Ctrl+A", self.all_items),
        ]:
            self.shortcut(key, fn)
        for key in ALBUM_KEYS:
            self.shortcut(key, lambda key=key: self.activate_album(key))

    def eventFilter(self, obj, event):
        if obj is not self.search and self.media_event(obj, event):
            return True
        if obj is self.search and event.type() in (
            event.Type.FocusIn,
            event.Type.FocusOut,
        ):
            for shortcut in self.shortcuts:
                shortcut.setEnabled(event.type() == event.Type.FocusOut)
        return super().eventFilter(obj, event)

    def shortcut(self, key, action):
        shortcut = QShortcut(QKeySequence(key), self)
        self.shortcuts.append(shortcut)
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(
            lambda: (
                action()
                if self.lib
                and not self.busy
                and (self.drag_origin is None or action == self.escape)
                and not self.search.hasFocus()
                and (not self.editing or action == self.escape)
                else None
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "spec"):
            return
        w = self.width()
        self.layout_widths()
        self.reflow.start(0)
        self.brand.setVisible(w >= 990)
        self.layout_btn.setText("布局" if w >= 820 else "")
        self.undo.setText("撤销" if w >= 910 else "")
        self.home_btn.setText("返回首页" if w >= 900 else "首页")
        self.tab_labels()

    def tab_labels(self):
        if not self.lib:
            return
        for i, (tab, text, count) in enumerate(zip(self.tabs, ["全部", "图片", "视频"], self.totals)):
            tab.setChecked(i == self.mode)
            tab.setText(text + (f"  {count:,}" if self.width() >= 1080 else ""))
            tab.setToolTip(f"{text}  {count:,}")
            tab.setAccessibleName(text)
            tab.setIcon(icon(tab.property("symbol"), BLUE if i == self.mode else SOFT))

    def note(self, msg):
        self.status.setText(msg)
        self.status.setToolTip(msg)

    def retry_poll(self):
        self.monitor_phone = True
        self.connection.setText("正在检查 USB 连接…")
        self.failed = None
        self.poll()

    def poll(self):
        if (
            not self.monitor_phone
            or self.polling
            or self.moves
            or self.busy
            or QApplication.activeModalWidget()
            or (self.lib and (not self.lib.source or self.lib.local))
        ):
            return
        self.polling = True
        session = self.session

        def done(adb, error):
            self.polling = False
            if session != self.session or self.busy or self.moves or QApplication.activeModalWidget():
                return
            if error:
                if self.lib:
                    self.disconnect()
                self.failed = None
                self.connection.setText(error)
                self.connection.setToolTip(error)
            elif adb.serial != self.serial and self.failed != adb.serial:
                if self.lib:
                    self.disconnect()
                self.load(adb)

        self.jobs.submit("monitor", detect, done)

    def load(self, adb):
        self.set_busy(True)
        self.title.setText("正在读取手机相册")
        self.connection.setText("正在获取图集、图片和视频信息，请保持手机连接。")
        self.pages.setCurrentWidget(self.waiting)
        self.stop_video()
        self.reset_session()

        def ready(lib, error):
            self.set_busy(False)
            if error:
                self.disconnect()
                self.failed = adb.serial
                self.connection.setText(error)
                return
            self.start(lib)

        self.jobs.submit("device", lambda: Phone(adb).load(self.data / "library.sqlite"), ready)

    def set_busy(self, busy):
        self.busy = busy
        self.update_footer()
        self.retry.setEnabled(not busy)
        self.choose_btn.setEnabled(not busy)
        self.recent_btn.setEnabled(not busy and bool(self.recent_paths()))
        self.try_demo.setEnabled(not busy)
        self.header.setEnabled(not busy)
        self.left.setEnabled(not busy)
        self.right.setEnabled(not busy)

    def reset_session(self):
        self.cancel_drag()
        self.setup_classification()
        self.session += 1
        self.frame_tasks.clear()
        self.inflight.clear()
        if self.frames:
            self.frames.stop()

    def disconnect(self):
        if self.busy or self.moves:
            return
        if self.save_position.isActive():
            self.save()
        self.reset_session()
        self.stop_video()
        self.ready = False
        self.leave_workspace()
        self.buffer = self.browsing = None
        self.lib = self.serial = self.failed = None
        self.connection.setToolTip("")
        self.queue = []
        self.key = None
        self.cache.clear()
        self.groups = {}
        self.alist.rows.reset([])
        self.rail.rows.reset([])
        self.focused = False
        self.search.clear()
        self.photo.display(None)
        self.pages.setCurrentWidget(self.waiting)
        self.title.setText(self.WAITING_TITLE)
        self.connection.setText("请用数据线连接手机，打开 USB 调试并在手机上允许连接。")

    def demo(self):
        if not self.busy:
            self.start(demo_library())

    def start(self, lib):
        self.reset_session()
        self.cache.clear()
        self.lib = lib
        self.rail.durations.clear()
        self.buffer = VideoBuffer(lib.source) if lib.source else None
        self.browsing = None
        self.groups = {}
        self.cache.clear()
        self.serial = lib.source.adb.serial if lib.source and not lib.local else None
        self.stop_video()
        self.reveal_btn.setVisible(lib.local)
        self.tag.setText(lib.source.label[:22] if lib.source else "演示模式 · 本地示例")
        if lib.local:
            self.tag.setToolTip(str(lib.source.root))
        elif lib.source:
            info = lib.source.info
            self.tag.setToolTip(
                f"{info['model'] or '型号未知'}  ·  ColorOS {info['coloros'] or '未知'}  ·  Android {info['android'] or '未知'}"
            )
        else:
            self.tag.setToolTip("所有演示改动仅在本次会话中有效")
        self.search.clear()
        self.focused = False

        pref = lib.store.prefs() if lib.store else {}
        self.configured = "albums" in pref or lib.store is None
        self.mode = pref.get("mode", 0)
        self.desc = pref.get("desc", True)
        field = pref.get("sort_field")
        if isinstance(field, str) and field in self.sort_fields() and field != lib.sort_field:
            lib.sort_items(field)
        self.count = 0
        self.blocked = False
        self.key = None
        self.rebuild(pref.get("key"))
        self.pages.setCurrentWidget(self.work)
        self.load_workspace()
        self.note("点击图集、拖放素材或按快捷键分类，完成后自动显示下一条")
        if lib.local:
            self.note("点击图集会移动本地原文件，可撤销")
            if not self.configured and lib.folders():
                self.manage()
            elif not self.configured:
                self.configured = True
                self.save()
                self.note("点击加号创建图集，分类会移动本地原文件")
            if lib.pending:
                self.alert("上次的移动未能确认，请核对以下文件的位置。\n" + "\n".join(lib.pending[:6]))
            if lib.source.skipped:
                self.note(f"已跳过 {lib.source.skipped} 个链接、不可读或不支持的项目")
        elif lib.source:
            self.note("点击图集会直接移动手机原文件，可撤销")
            if not self.configured:
                self.manage()
            if lib.pending:
                self.alert(
                    "有上次中断的移动无法核实，请在手机中核对这些文件。\n" + "\n".join(lib.pending[:6])
                )
            if lib.source.skipped:
                self.note(f"已略过 {lib.source.skipped} 项非主存储、隐藏或路径不兼容的记录")
            if lib.source.sdk < 29:
                self.note("旧版系统仅支持浏览")

    def reload(self):
        if self.moves or self.busy or not self.lib:
            return
        if self.lib.local:
            self.open_folder(self.lib.source.root)
        elif self.lib.source:
            self.save()
            self.load(self.lib.source.adb)
        else:
            self.demo()

    def save(self):
        self.save_position.stop()
        if self.lib and self.lib.store and self.configured:
            key, mode, desc = self.resume if self.browsing else (self.key, self.mode, self.desc)
            if self.pending_position is not None:
                key, mode = self.pending_position
            try:
                self.lib.store.save(
                    {
                        "albums": self.lib.albums,
                        "pinned": sorted(self.lib.pinned),
                        "covers": self.lib.covers,
                        "sort_field": self.lib.sort_field,
                        "bindings": self.lib.bindings,
                        "mode": mode,
                        "desc": desc,
                        "key": key,
                    }
                )
            except sqlite3.Error:
                self.note("无法保存图集设置和浏览位置，请检查磁盘空间和写入权限。")

    def alert(self, msg):
        QMessageBox.warning(self, "素材整理助手", msg)

    def manage(self):
        if self.source_albums:
            return
        lib = self.lib
        if not lib or self.busy or self.browsing or self.moves:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("管理图集")
        dialog.resize(480, 500)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("勾选自己创建的图集", 18, INK, True))
        tip = label(
            (
                "勾选的文件夹显示在「我的图集」。每层目录单独选择，根目录和未勾选目录中的素材进入待分类。保存选择不会移动文件，点击图集会移动原文件。"
                if lib.local
                else "勾选的目录显示在「我的图集」，其余目录的素材进入待分类。保存选择不移动文件。返回工作台后，单击图集会移动当前原文件。"
            ),
            13,
            SOFT,
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        search = QLineEdit()
        search.setPlaceholderText("查找本地目录" if lib.local else "查找手机目录")
        layout.addWidget(search)
        paths = QListWidget()
        choices = []
        for path in lib.albums + sorted(lib.folders() - set(lib.albums)):
            opt = QListWidgetItem(path, paths)
            opt.setCheckState(Qt.CheckState.Checked if path in lib.albums else Qt.CheckState.Unchecked)
            choices.append(opt)
        layout.addWidget(paths)

        def search_paths(s):
            for opt in choices:
                opt.setHidden(s.casefold() not in opt.text().casefold())

        search.textChanged.connect(search_paths)
        layout.addWidget(button("保存选择", dialog.accept, style="primary"))
        if dialog.exec() and self.lib is lib:
            self.configured = True
            lib.albums = [opt.text() for opt in choices if opt.checkState() == Qt.CheckState.Checked]
            lib.pinned.intersection_update(lib.albums)
            lib.bindings = {p: k for p, k in lib.bindings.items() if p in lib.albums}
            self.save()
            self.rebuild(self.key)

    def create(self):
        lib = self.lib
        if not lib or self.busy or self.browsing or self.moves:
            return
        name, ok = QInputDialog.getText(
            self,
            "新建图集",
            "图集名称（在当前素材库根目录创建）"
            if lib.local
            else "图集名称（在 Pictures 下创建）"
            if lib.source
            else "图集名称",
        )
        if not ok or self.lib is not lib:
            return
        self.set_busy(True)

        def finish(path, error):
            self.set_busy(False)
            if error:
                self.alert(error)
                return
            self.configured = True
            lib.albums.append(path)
            self.search.clear()
            self.save()
            self.rebuild(self.key)
            self.alist.scrollToBottom()
            self.note(
                "已创建本地文件夹 " + path
                if lib.local
                else "已创建图集。手机相册可能在移入首条素材后显示。"
                if lib.source
                else "已创建演示图集"
            )

        self.jobs.submit("device", lambda: lib.create(name), finish)

    def filter(self, mode):
        self.mode = mode
        self.rebuild()

    def albums(self):
        if not self.lib:
            return
        text = self.search.text().casefold()
        keys = self.lib.album_keys()
        self.by_key = {k: p for p, k in keys.items() if k}
        rows = [(p, self.groups.get(p, []), keys[p]) for p in self.lib.albums if text in p.casefold()]
        self.alist.show_parents = self.lib.local
        self.alist.pinned = self.lib.pinned
        self.alist.covers = {
            p: m for p, k in self.lib.covers.items() if (m := self.lib.items.get(k)) and m.folder == p
        }
        self.alist.active = self.browsing
        self.alist.sources = self.source_albums if not self.browsing else frozenset()
        self.alist.rows.reset(rows)
        self.empty_albums.setVisible(not rows)
        self.empty_albums.setText("没有匹配的图集" if text else "请新建或勾选图集")

    def rebuild(self, key=None, fallback=0):
        scroll = self.alist.verticalScrollBar().value()
        self.groups, queue = self.lib.groups()
        if self.source_albums and not self.browsing:
            queue = [
                m
                for k in self.lib.order
                if (m := self.lib.items[k]).folder == self.origins.get(k)
                or (self.include_pending and m.folder not in self.groups)
            ]
        if self.moves:
            waiting = {item.key for item, _ in self.moves}
            queue = [item for item in queue if item.key not in waiting]
        if self.browsing:
            queue = self.groups[self.browsing]
        self.update_source_title()
        self.multi_btn.setVisible(not self.browsing)
        videos = sum(m.video for m in queue)
        self.totals = (len(queue), len(queue) - videos, videos)
        self.tab_labels()
        self.queue = [m for m in queue if not self.mode or m.video == (self.mode == 2)]
        if not self.desc:
            self.queue.reverse()
        self.sortbtn.setIcon(icon("up" if self.desc else "down"))
        field = self.sort_fields()[self.lib.sort_field]
        sort_tip = f"排序方式 · {field} · " + ("降序" if self.desc else "升序")
        self.sortbtn.setToolTip(sort_tip)
        self.sortbtn.setAccessibleName(sort_tip)
        self.update_progress()
        self.albums()
        self.alist.verticalScrollBar().setValue(scroll)
        self.rail.rows.reset(self.queue)
        self.select(key, fallback)
        self.multi(False)

    def select(self, key, fallback=0):
        self.stop_video()
        self.search.clearFocus()
        self.pos = min(fallback, len(self.queue) - 1)
        if key is not None:
            self.pos = next((i for i, m in enumerate(self.queue) if m.key == key), self.pos)
        m = self.queue[self.pos] if self.queue else None
        self.key = m.key if m else None
        ahead = 2 if self.opts.preload and self.lib.source else int(self.opts.preload)
        upcoming = self.queue[self.pos + 1 : self.pos + 1 + ahead]
        self.wanted = {self.key, *(entry.key for entry in upcoming)}
        self.index.setText(f"{self.pos + 1:,}   /   {len(self.queue):,}")
        self.transport.setVisible(
            bool(
                not self.editing
                and m
                and m.video
                and (self.chrome_visible or not (self.full_active or self.spec.auto_hide))
            )
        )
        for w in self.tools:
            w.setVisible(bool(m and not m.video))
        self.stage.setCurrentWidget(self.photo)
        self.photo.display(
            self.cache.get((m.key, True)) if m and not m.video else None,
            "正在加载预览…" if m else self.empty_message(),
        )
        self.reveal_btn.setEnabled(bool(m))
        self.name.setText("")
        self.ready = False
        if not m:
            self.save_position.start(300)
            return
        index = self.rail.rows.index(self.pos)
        self.rail.setCurrentIndex(index)
        self.rail.scrollTo(index)
        try:
            date = datetime.fromtimestamp(m.taken).strftime("%Y/%m/%d  %H:%M") if m.taken else ""
        except (OSError, ValueError, OverflowError):
            date = ""
        title = f"{m.name}     {date}    ·    {m.size / 1048576:.1f} MB"
        if self.source_albums or self.browsing:
            title = f"{m.folder or '根目录'}   /   {title}"
        self.name.setText(title)
        self.name.setToolTip(m.path + "\n" + title)
        if m.video:
            self.stage.setCurrentWidget(self.video)
            if self.lib.source:
                if not self.stream:
                    self.stream = Stream()
                url = QUrl(self.stream.play(self.buffer or self.lib.source, m))
            else:
                url = QUrl.fromLocalFile(str(DEMO / m.name))
            self.player.setSource(url)
            if self.opts.autoplay:
                self.player.play()
            else:
                self.player.pause()
        else:
            self.load_image(m, False)
        for nxt in upcoming:
            if not nxt.video:
                self.load_image(nxt, False)
            elif self.buffer:
                buf = self.buffer

                def prefetch(nxt=nxt, buf=buf):
                    if buf is self.buffer and nxt.key in self.wanted:
                        buf.warm(nxt)

                self.jobs.submit("preview", prefetch, lambda *_: None)
        self.save_position.start(300)

    def thumb(self, m):
        return self.load_image(m, True)

    def cache_image(self, key, image):
        self.cache[key] = image
        thumb = key[1]
        keys = [k for k in self.cache if k[1] == thumb]
        if len(keys) > (150 if thumb else 3):
            self.cache.pop(keys[0])

    def load_image(self, m, thumb):
        key = (m.key, thumb)
        session = self.session
        task = (session, key)
        if key in self.cache:
            self.cache.move_to_end(key)
            image = self.cache[key]
            if not thumb and self.key == m.key:
                self.display_image(m, image)
            return image
        if task in self.inflight:
            return
        if thumb and not m.video and (session, (m.key, False)) in self.inflight:
            return
        if thumb and sum(1 for s, k in self.inflight if s == session and k[1]) >= 6:
            return
        self.inflight.add(task)
        src = self.buffer or self.lib.source
        device = self.lib.store.device if self.lib.store else "sample"
        epoch = self.disk.epoch

        def work():
            if session != self.session or (not thumb and m.key not in self.wanted):
                return None
            if not thumb:
                return decode(src, m, False)
            digest = self.disk.key(device, m)
            value = self.disk.get(digest)
            if value is None and not m.video:
                value = decode(src, m, True)
                self.disk.put(digest, value, epoch)
            return value

        def done(image, error):
            self.inflight.discard(task)
            if session != self.session:
                return
            if not image and not error:
                if not thumb and self.key == m.key:
                    self.load_image(m, False)
                return
            if not thumb and m.key not in self.wanted:
                self.rail.viewport().update()
                return
            self.cache_image(key, image)
            if not thumb and image and (m.key, True) not in self.cache:
                small = image.scaled(
                    480,
                    360,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.cache_image((m.key, True), small)
                if self.disk.limit:
                    digest = self.disk.key(device, m)
                    self.jobs.submit(
                        "thumb",
                        lambda: self.disk.put(digest, small, epoch),
                        lambda *_: None,
                    )
            if thumb or not m.video:
                self.rail.viewport().update()
                self.alist.viewport().update()
            if not thumb and self.key == m.key:
                self.display_image(m, image)

        def cached(image, error):
            if session != self.session or image or error:
                done(image, error)
                return

            def decoded(value):
                if value and session == self.session and self.disk.limit:
                    digest = self.disk.key(device, m)
                    self.jobs.submit(
                        "thumb",
                        lambda: self.disk.put(digest, value, epoch),
                        lambda *_: None,
                    )
                done(value, None if value else "无法提取视频首帧")

            self.frame_tasks.append((session, src, m, decoded))
            if len(self.frame_tasks) == 1:
                self.next_frame()

        self.jobs.submit("thumb" if thumb else "preview", work, cached if thumb and m.video else done)

    def next_frame(self):
        while self.frame_tasks and self.frame_tasks[0][0] != self.session:
            self.frame_tasks.popleft()[3](None)
        if not self.frame_tasks:
            return
        if self.frames is None:
            self.frames = FrameGrabber(self)
        _, source, item, callback = self.frame_tasks[0]

        def received(image):
            if self.frame_tasks and self.frame_tasks[0][3] is callback:
                self.frame_tasks.popleft()
                callback(image)
                self.next_frame()

        try:
            self.frames.start(source, item, received)
        except OSError:
            received(None)

    def display_image(self, item, image):
        self.photo.display(image, "无法预览此素材，请检查连接或文件格式。", reset=False)
        self.ready = bool(image)
        if not (
            image and self.lib.local and item.name.lower().endswith(".gif") and item.size <= 32 * 1024**2
        ):
            return
        # Feed the animation from memory to avoid holding open a file about to move.
        session, source = self.session, self.buffer

        def play(data, error):
            if error or session != self.session or self.key != item.key or self.gif or self.busy:
                return
            buffer = QBuffer()
            buffer.setData(data)
            buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            self.gif = movie = QMovie(buffer, b"gif", self)
            buffer.setParent(movie)
            movie.setScaledSize(image.size())

            def frame(_):
                if self.gif is movie:
                    self.photo.image = movie.currentImage()
                    self.photo.update()

            movie.frameChanged.connect(frame)
            movie.start()

        self.jobs.submit("preview", lambda: source.read(item, 0, item.size), play)

    def step(self, delta):
        if not self.busy and self.queue:
            self.select(None, (self.pos + delta) % len(self.queue))

    def rotate(self):
        self.photo.angle = (self.photo.angle + 90) % 360
        self.photo.update()

    def focus(self):
        if self.full_active:
            self.immersive()
            return
        if self.editing:
            return
        self.focused = not self.focused
        self.left.setVisible(self.spec.show_albums and not self.focused)
        self.right.setVisible(self.spec.show_media and not self.focused)
        self.layout_widths()
        self.reflow.start(0)

    def play_pause(self):
        if self.player.source().isEmpty():
            return
        self.player.pause() if self.player.isPlaying() else self.player.play()

    def stop_video(self):
        if self.gif:
            self.gif.stop()
            self.gif.deleteLater()
            self.gif = None
        self.player.stop()
        self.player.setSource(QUrl())
        if self.stream:
            self.stream.stop()

    def frame_ready(self, frame):
        if (
            not self.opts.autoplay
            and self.lib
            and self.key
            and self.lib.items[self.key].video
            and frame.isValid()
            and not self.player.source().isEmpty()
        ):
            self.ready = True

    def duration_changed(self, millis):
        self.seek.setRange(0, max(0, millis))
        if millis > 0 and self.key and self.lib and self.lib.items[self.key].video:
            self.rail.durations[self.key] = millis
            self.rail.viewport().update()

    def position(self, millis):
        if not self.seek.isSliderDown():
            self.seek.setValue(millis)
        self.elapsed.setText(f"{clock(millis)} / {clock(self.player.duration())}")
        if millis > 0 and self.key and self.lib and self.lib.items[self.key].video:
            self.ready = True

    def play_icon(self, state):
        self.play.setIcon(
            icon(
                "pause" if state == QMediaPlayer.PlaybackState.PlayingState else "play",
                "#fff",
            )
        )

    def video_error(self, error, message):
        if self.player.source().isEmpty():
            return
        self.ready = False
        self.stage.setCurrentWidget(self.photo)
        self.photo.display(None, "视频无法播放，请检查连接或视频格式。")
        self.note(message)

    def finish_update(self):
        active = QApplication.activeModalWidget()
        if isinstance(active, QDialog):
            active.reject()
        if self.close():
            QApplication.quit()

    def closeEvent(self, event):
        if self.updater.task == "stage":
            event.ignore()
            return
        self.updater.stop.set()
        if self.moves:
            self.note("正在移动文件，请等完成后再退出")
            event.ignore()
            return
        if self.busy and self.lib and self.pages.currentWidget() == self.work:
            self.note("正在处理，请完成后退出")
            event.ignore()
            return
        self.idle.stop()
        self.stop_scan()
        self.timer.stop()
        self.opts.save()
        self.save()
        self.stop_video()
        if self.stream:
            self.stream.close()
        self.reset_session()
        if self.frames:
            self.frames.close()
        self.jobs.close()
        event.accept()
