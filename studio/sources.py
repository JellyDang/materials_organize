"""Source picker and background folder scans for the desktop workbench."""

import subprocess
import sys
from threading import Event

from PySide6.QtCore import QProcess, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMenu

from .local import LocalFolder
from .widgets import BLUE, CENTER, INK, LOGO, SOFT, box, button, icon, label, svg


class Sources:
    def build_wait(self):
        self.scan_cancel = None
        self.monitor_phone = True
        self.setAcceptDrops(True)
        self.waiting, col = box(False, 14, 18, "waiting")
        self.pages.addWidget(self.waiting)
        col.addStretch()
        row, head = box()
        brand = label("")
        brand.setPixmap(svg(LOGO, 38, 38, "0 0 40 40"))
        head.addWidget(brand)
        head.addWidget(label("素材整理助手", 23, INK, True))
        col.addWidget(row, 0, CENTER)
        col.addSpacing(8)
        row, cards = box(True, 16)
        self.retry = button("检测手机", self.retry_poll, "reload", "检测已授权的 Android 手机", "primary")
        self.choose_btn = button("打开本地文件夹", self.choose_folder, "folder", style="primary")
        self.title = label(self.WAITING_TITLE, 18, INK, True)
        for glyph, title, desc, action in [
            ("phone", self.title, "Android 手机 · USB 调试", self.retry),
            ("folder", label("整理电脑素材", 18, INK, True), "也可以把文件夹拖到这里", self.choose_btn),
        ]:
            card, v = box(False, 9, 22, "sourceCard")
            card.setFixedWidth(260)
            art = label("")
            art.setPixmap(icon(glyph, BLUE).pixmap(35, 35))
            v.addWidget(art, 0, CENTER)
            v.addWidget(title, 0, CENTER)
            v.addWidget(label(desc, 13, SOFT), 0, CENTER)
            v.addSpacing(6)
            v.addWidget(action)
            cards.addWidget(card)
        col.addWidget(row, 0, CENTER)
        row, r = box()
        self.recent_btn = button("最近打开", self.show_recent, "folder")
        self.try_demo = button("体验演示", self.demo, "play", "仅操作内置示例，不连接手机")
        self.recent_btn.setEnabled(bool(self.recent_paths()))
        r.addWidget(self.recent_btn)
        r.addWidget(self.try_demo)
        r.addWidget(button("设置", self.settings, "gear"))
        self.update_btn = button("检查更新", lambda: self.updater.show_updates(), style="link")
        r.addWidget(self.update_btn)
        r.addWidget(button("关于", self.about))
        col.addWidget(row, 0, CENTER)
        self.connection = label("正在检查 USB 连接…", 13, SOFT)
        self.connection.setFixedSize(620, 54)
        self.connection.setWordWrap(True)
        self.connection.setAlignment(CENTER)
        col.addWidget(self.connection, 0, CENTER)
        self.cancel_scan = button("取消扫描", self.stop_scan, style="link")
        self.cancel_scan.hide()
        col.addWidget(self.cancel_scan, 0, CENTER)
        col.addStretch()

    def recent_paths(self):
        return self.opts.settings.value("recentFolders", [], list)

    def show_recent(self):
        menu = QMenu(self)
        paths = {}
        for path in self.recent_paths():
            text = menu.fontMetrics().elidedText(path, Qt.TextElideMode.ElideMiddle, 510)
            action = menu.addAction(text.replace("&", "&&"))
            action.setToolTip(path)
            paths[action] = path
        menu.addSeparator()
        clear = menu.addAction("清空最近打开记录")
        choice = menu.exec(self.recent_btn.mapToGlobal(self.recent_btn.rect().bottomLeft()))
        menu.deleteLater()
        if choice == clear:
            self.opts.settings.remove("recentFolders")
            self.opts.settings.sync()
            self.recent_btn.setEnabled(False)
        elif choice in paths:
            self.open_folder(paths[choice])

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择本地素材库")
        if folder:
            self.open_folder(folder)

    def stop_scan(self):
        if self.scan_cancel:
            self.scan_cancel.set()
            self.cancel_scan.setEnabled(False)
            self.connection.setText("正在取消扫描…")

    def scan_progress(self, visited, count):
        if self.scan_cancel and not self.scan_cancel.is_set():
            self.connection.setText(f"已检查 {visited:,} 个文件和目录，找到 {count:,} 项素材")

    def open_folder(self, folder):
        if self.busy or self.moves:
            return
        self.save()
        self.reset_session()
        self.stop_video()
        self.monitor_phone = False
        self.set_busy(True)
        self.pages.setCurrentWidget(self.waiting)
        self.connection.setText("正在扫描本地文件夹，原文件不会被修改…")
        self.cancel_scan.setEnabled(True)
        self.cancel_scan.show()
        self.scan_cancel = cancel = Event()
        previous = self.lib if self.lib and self.lib.local else None

        def scan():
            source = LocalFolder(folder)
            reuse = previous.items if previous and source.device == previous.source.device else None
            return source.load(self.data / "library.sqlite", cancel, self.jobs.progress.emit, reuse)

        def ready(lib, error):
            self.scan_cancel = None
            self.cancel_scan.hide()
            self.set_busy(False)
            if error or not lib or cancel.is_set():
                message = f"无法打开文件夹。{error}" if error else "已取消扫描"
                if self.lib:
                    self.pages.setCurrentWidget(self.work)
                    self.select(self.key)
                    self.note(message)
                    if error:
                        self.alert(message)
                else:
                    self.connection.setText(message)
                return
            root = str(lib.source.root)
            recent = [root] + [p for p in self.recent_paths() if p != root]
            self.opts.settings.setValue("recentFolders", recent[:8])
            self.opts.settings.sync()
            self.recent_btn.setEnabled(True)
            self.start(lib)

        self.jobs.submit("device", scan, ready)

    def home(self):
        if self.moves or self.busy:
            self.note("请等当前任务结束后再切换来源")
            return
        self.monitor_phone = False
        self.disconnect()
        self.connection.setText("请选择本地文件夹，或连接 Android 手机并点击「检测手机」。")

    def reveal(self):
        if self.busy or not self.lib or not self.lib.local or not self.key:
            return
        try:
            path = self.lib.source.path(self.lib.items[self.key])
            if sys.platform == "darwin":
                ok = QProcess.startDetached("/usr/bin/open", ["-R", str(path)])[0]
            elif sys.platform == "win32":
                subprocess.Popen(["explorer.exe", "/select,", str(path)])
                ok = True
            else:
                ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
            if not ok:
                raise OSError("系统无法打开文件位置。")
        except (OSError, ValueError) as exc:
            self.alert(str(exc))
