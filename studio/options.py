"""Desktop preferences shared by the welcome page and the organizer."""

from PySide6.QtCore import QRectF, QSettings, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QSlider, QVBoxLayout

from .updates import VERSION
from .widgets import INK, SOFT, box, button, label, line


class Switch(QCheckBox):
    def __init__(self, title):
        super().__init__(title)
        self.setFixedHeight(28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(INK))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())
        t = QRectF(self.width() - 41, 4, 38, 21)
        if self.hasFocus():
            p.setPen(QPen(QColor("#91a1fd"), 1))
            p.drawRoundedRect(t.adjusted(-2, -2, 2, 2), 13, 13)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4059ee" if self.isChecked() else "#bcc5d6"))
        p.drawRoundedRect(t, 11, 11)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(t.x() + (20 if self.isChecked() else 3), t.y() + 3, 15, 15))
        p.end()


class Preferences:
    def __init__(self, directory):
        self.settings = QSettings(str(directory / "desktop.ini"), QSettings.Format.IniFormat)
        self.autoplay = self.settings.value("autoplay", True, bool)
        self.loop = self.settings.value("loop", True, bool)
        self.animation = self.settings.value("animation", True, bool)
        self.preload = self.settings.value("preload", True, bool)
        self.volume = self.settings.value("volume", 70, int)
        self.muted = self.settings.value("muted", False, bool)
        self.rate = self.settings.value("rate", 1.0, float)
        self.disk = self.settings.value("disk", 512, int)
        self.left = self.settings.value("left", 0, int)
        self.right = self.settings.value("right", 0, int)

    def save(self):
        for key, value in vars(self).items():
            if key != "settings":
                self.settings.setValue(key, value)
        self.settings.sync()


class Options(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(456)
        self.reset_widths = False
        self.disk = parent.disk
        self.opts = parent.opts
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(10)
        head, h = box()
        h.addWidget(label("整理与预览", 18, INK, True))
        h.addStretch()
        self.reset = button("还原栏宽", self.restore)
        h.addWidget(self.reset)
        layout.addWidget(head)
        self.checks = {}
        for key, title in [
            ("animation", "分类成功后显示移入图集动画"),
            ("preload", "预加载下一项图片或视频片段"),
            ("autoplay", "选中视频时自动播放"),
            ("loop", "循环播放视频"),
        ]:
            option = Switch(title)
            option.setChecked(getattr(self.opts, key))
            layout.addWidget(option)
            self.checks[key] = option
        row, bar = box()
        bar.addWidget(label("音量"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(self.opts.volume)
        self.volume.setStyleSheet(
            "QSlider::groove:horizontal{background:#d8deeb} QSlider::sub-page:horizontal{background:#4059ee} QSlider::handle:horizontal{background:#4059ee}"
        )
        bar.addWidget(self.volume, 1)
        number = label(f"{self.opts.volume}%")
        number.setMinimumWidth(42)
        self.volume.valueChanged.connect(lambda v: number.setText(f"{v}%"))
        bar.addWidget(number)
        self.rate = QComboBox()
        for n in [0.5, 1, 1.5, 2]:
            self.rate.addItem(f"{n}×", n)
        self.rate.setCurrentIndex(self.rate.findData(self.opts.rate))
        bar.addWidget(self.rate)
        layout.addWidget(row)
        layout.addWidget(line())
        cache, c = box()
        c.addWidget(label("本机缩略图缓存", 16, INK, True))
        c.addStretch()
        self.limit = QComboBox()
        for n in (0, 128, 256, 512, 1024, 2048):
            self.limit.addItem(f"{n} MB" if n else "关闭", n)
        self.limit.setCurrentIndex(self.limit.findData(self.opts.disk))
        c.addWidget(self.limit)
        layout.addWidget(cache)
        tip = label("仅保存缩略图，断开手机后仍保留。关闭缓存会停止读写，已有内容可单独清空。", 13, SOFT)
        tip.setWordWrap(True)
        layout.addWidget(tip)
        info, i = box()
        self.usage = label("", 13, SOFT)
        self.update_usage()
        i.addWidget(self.usage, 1)
        i.addWidget(button("立即清空", self.clear))
        layout.addWidget(info)
        layout.addWidget(line())
        bottom, b = box()
        b.addWidget(button("关于", lambda: parent.about(self)))
        b.addWidget(button("检查更新 · v" + VERSION, parent.updater.show_updates, style="link"))
        b.addStretch()
        b.addWidget(button("取消", self.reject))
        b.addWidget(button("保存设置", self.accept, style="primary"))
        layout.addWidget(bottom)

    def update_usage(self):
        self.usage.setText("缓存不可用" if self.disk.error else f"已使用 {self.disk.usage / 1024**2:.2f} MB")

    def clear(self):
        self.disk.configure(self.opts.disk, clear=True)
        self.update_usage()

    def restore(self):
        self.reset_widths = True
        self.reset.setText("保存后还原栏宽")
        self.reset.setEnabled(False)

    def accept(self):
        for key, check in self.checks.items():
            setattr(self.opts, key, check.isChecked())
        if self.reset_widths:
            self.opts.left = self.opts.right = 0
        if self.volume.value() != self.opts.volume:
            self.opts.muted = False
        self.opts.volume = self.volume.value()
        self.opts.rate = self.rate.currentData()
        self.opts.disk = self.limit.currentData()
        self.disk.configure(self.opts.disk)
        self.opts.save()
        super().accept()
