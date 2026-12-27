"""The update UI owns its own worker lane, independent of scans and media transfers."""

import shutil
import time
from threading import Event

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QVBoxLayout,
)

from .installer import handoff, installation, stage_update
from .updates import RELEASES, VERSION, GitHub, UpdateError
from .widgets import BLUE, SOFT, box, button, label, line


def guarded(work, message):
    try:
        return work()
    except UpdateError:
        raise
    except Exception:  # noqa: BLE001 - redact network and installation details
        # No tracebacks or temporary URLs in user-facing errors.
        raise UpdateError(message) from None


class UpdateDialog(QDialog):
    progress = Signal(int, int)

    def __init__(self, window):
        super().__init__(window)
        self.owner = window
        self.prefs = window.opts.settings
        self.task = None
        self.release = None
        self.downloaded = None
        self.stop = Event()
        self.setWindowTitle("软件更新")
        self.setMinimumWidth(466)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        col = QVBoxLayout(self)
        col.setContentsMargins(22, 18, 22, 18)
        col.setSpacing(10)
        header, h = box()
        h.addWidget(label("软件更新", 19, bold=True))
        h.addStretch()
        h.addWidget(label("当前版本   v" + VERSION, 13, SOFT))
        col.addWidget(header)
        panel, body = box(False, 6, 14, "bar")
        self.status = label("检查 GitHub 发布版本", 15, BLUE, True)
        self.status.setWordWrap(True)
        body.addWidget(self.status)
        self.detail = label("", 13, SOFT)
        self.detail.setWordWrap(True)
        body.addWidget(self.detail)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setFixedHeight(74)
        self.notes.setStyleSheet("border:0;background:transparent;font-size:13px;")
        self.notes.setPlaceholderText("此版本暂无更新说明")
        body.addWidget(self.notes)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.setStyleSheet(
            "QProgressBar{background:#dce3f7;border:0;border-radius:3px} QProgressBar::chunk{background:#4059ee;border-radius:3px}"
        )
        self.progress.connect(self.on_progress, Qt.ConnectionType.QueuedConnection)
        body.addWidget(self.bar)
        col.addWidget(panel)
        self.auto = QCheckBox("启动时自动检查更新（每天最多一次）")
        self.auto.setChecked(self.prefs.value("updates/auto", True, bool))
        self.auto.toggled.connect(lambda state: self.prefs.setValue("updates/auto", state))
        col.addWidget(self.auto)
        self.preview = QCheckBox("接收预览版更新")
        self.preview.setChecked(self.prefs.value("updates/preview", True, bool))
        self.preview.toggled.connect(self.change_channel)
        col.addWidget(self.preview)
        links, r = box()
        r.addWidget(button("GitHub 发布页", lambda: QDesktopServices.openUrl(QUrl(RELEASES)), style="link"))
        r.addStretch()
        self.folder = button("打开下载目录", self.open_folder, style="link")
        r.addWidget(self.folder)
        col.addWidget(links)
        col.addWidget(line())
        footer, f = box()
        self.refresh = button("重新检查", self.check, style="link")
        f.addWidget(self.refresh)
        self.skip = button("跳过此版本", self.skip_version)
        f.addWidget(self.skip)
        f.addStretch()
        self.dismiss = button("关闭", self.reject)
        f.addWidget(self.dismiss)
        self.primary = button("检查更新", self.action, style="primary")
        self.primary.setDefault(True)
        f.addWidget(self.primary)
        col.addWidget(footer)
        self.render()

    def change_channel(self, enabled):
        self.prefs.setValue("updates/preview", enabled)
        self.check()

    def automatic(self):
        if self.task or self.isVisible() or not self.auto.isChecked():
            return
        elapsed = time.time() - self.prefs.value("updates/last", 0, int)
        if 0 <= elapsed < 86400:
            return
        self.check(True)

    def show_updates(self):
        if self.isVisible():
            self.raise_()
            return
        if not self.task and not self.release:
            self.check()
        self.exec()

    def render(self):
        active = bool(self.task)
        self.preview.setEnabled(not active)
        self.notes.setVisible(bool(self.release and not active and not self.downloaded))
        self.folder.setVisible(bool(self.downloaded))
        self.refresh.setVisible(bool(self.release and self.release.asset and not active))
        self.bar.setVisible(active)
        self.skip.setVisible(bool(self.release and not active and not self.downloaded))
        self.dismiss.setEnabled(self.task != "stage")
        self.dismiss.setText("取消下载" if self.task == "download" else "关闭")
        self.primary.setEnabled(not active)
        title = "检查更新"
        if self.downloaded:
            title = "安装并重启" if installation() else "查看安装包"
        elif self.release and self.release.asset:
            title = "下载更新"
        self.primary.setText(title)
        self.adjustSize()

    def run(self, task, work, done):
        self.task = task
        self.bar.setRange(0, 100 if task == "download" else 0)
        self.bar.setValue(0)
        self.render()

        def finish(value, error):
            self.task = None
            done(value, error)
            self.render()

        self.owner.jobs.submit("updates", work, finish)

    def check(self, automatic=False):
        if self.task:
            return
        client = GitHub()
        include_preview = self.preview.isChecked()
        self.release = self.downloaded = None
        self.owner.update_btn.setText("检查更新")
        self.status.setText("正在检查更新…")
        self.detail.setText("正在读取 GitHub 公开发布列表。")
        self.prefs.setValue("updates/last", int(time.time()))

        def checked(value, error):
            if error:
                self.status.setText("暂时无法检查更新")
                self.detail.setText(error)
                return
            if not value:
                self.status.setText("已是最新版本")
                self.detail.setText(f"当前 v{VERSION}，暂无更高版本。")
                self.owner.update_btn.setText("检查更新")
                return
            skipped = self.prefs.value("updates/skip", "") == value.version
            if automatic and skipped and not self.isVisible():
                return
            self.release = value
            self.status.setText("可更新到 v" + value.version + ("  ·  预览版" if value.preview else ""))
            self.notes.setPlainText(value.notes)
            self.detail.setText(
                f"{value.asset.name}   ·   {value.asset.size / 1024**2:.1f} MB"
                if value.asset
                else "此版本没有适配本机的应用包，请查看发布页。"
            )
            self.owner.update_btn.setText("新版 v" + value.version)
            if (
                automatic
                and not skipped
                and not self.owner.lib
                and not self.owner.busy
                and not QApplication.activeModalWidget()
            ):
                self.open()

        def work():
            return guarded(
                lambda: client.check(include_preview=include_preview), "检查失败，请检查网络后重试。"
            )

        self.run("check", work, checked)

    def skip_version(self):
        self.prefs.setValue("updates/skip", self.release.version)
        self.owner.update_btn.setText("检查更新")
        self.release = None
        self.reject()

    def action(self):
        if self.task:
            return
        if self.downloaded:
            if installation():
                self.install()
            else:
                self.open_folder()
        elif self.release and self.release.asset:
            self.download()
        else:
            self.check()

    def on_progress(self, count, size):
        if self.task == "download":
            self.bar.setValue(count * 100 // size)
            self.detail.setText(f"{count / 1024**2:.1f} MB  /  {size / 1024**2:.1f} MB")

    def download(self):
        self.stop.clear()
        self.status.setText("正在下载 v" + self.release.version)
        self.detail.setText("正在读取安装包校验信息…")
        client = GitHub()

        def work():
            return client.download(self.release, self.owner.data, self.stop, self.progress.emit)

        def done(value, error):
            self.downloaded = value
            if error:
                self.status.setText("未完成下载")
                self.detail.setText(error)
            else:
                self.status.setText("v" + self.release.version + " 已通过 SHA-256 校验")
                self.detail.setText(
                    "安装时会退出并重启应用，旧版将保留为备份。"
                    if installation()
                    else "当前运行环境不支持原地安装，请打开目录手动安装。"
                )

        self.run("download", lambda: guarded(work, "下载中断，请检查网络或磁盘空间后重试。"), done)

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.downloaded[0].parent)))

    def blocked(self):
        w = self.owner
        return bool(w.busy or w.moves or w.scan_cancel or w.editing or w.blocked)

    def install(self):
        if self.blocked():
            self.detail.setText("请先结束编辑、扫描或移动，并核对待处理的操作。")
            return
        if (
            QMessageBox.question(
                self,
                "安装更新",
                f"安装{'预览版' if self.release.preview else ''} v{self.release.version} 并重新启动？\n会先自检新版并保留旧版，未保存的演示操作会重置。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        target = installation()
        self.status.setText("正在验证并自检新版…")
        self.detail.setText("请等待验证完成，期间可能短暂显示演示窗口。")

        def done(stage, error):
            if error:
                self.status.setText("无法自动安装")
                self.detail.setText(error)
                return
            try:
                if self.blocked():
                    raise OSError
                handoff(target, stage)
            except OSError:
                shutil.rmtree(stage, ignore_errors=True)
                self.status.setText("暂时无法重启，请稍后重试。")
                return
            self.accept()
            QTimer.singleShot(0, self.owner, self.owner.finish_update)

        self.run(
            "stage",
            lambda: guarded(
                lambda: stage_update(self.downloaded, self.release, target),
                "新版自检未通过或目录不可写。旧版未改动，请查看下载目录。",
            ),
            done,
        )

    def reject(self):
        if self.task == "stage":
            return
        if self.task == "download":
            self.stop.set()
            self.status.setText("正在取消下载…")
            return
        super().reject()
