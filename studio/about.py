"""Offline application information with opt-in links and update checking."""

from pathlib import Path

from PySide6.QtCore import QSize, QSysInfo, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
)

from .updates import REPO, VERSION
from .widgets import BLUE, CENTER, INK, LOGO, SOFT, box, button, label, line, svg

AUTHOR = "JellyDang"
PROJECT_URL = f"https://github.com/{REPO}"
ROOT = Path(__file__).resolve().parents[1]
TIP_IMAGE = ROOT / "assets" / "wechat-tip.jpg"
LICENSE_FILE = ROOT / "docs" / "LICENSE"
if not LICENSE_FILE.is_file():
    LICENSE_FILE = ROOT / "LICENSE"
CUP = """<path d="M4 9h13v5a6 6 0 0 1-6 6h-1a6 6 0 0 1-6-6zM17 9h1.5a3 3 0 0 1 0 6H17M8 3v3m5-3v3"
        stroke="#b46b29" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/>"""


class TipPreview(QDialog):
    def __init__(self, parent, image):
        super().__init__(parent)
        self.setWindowTitle("微信扫码打赏")
        self.setStyleSheet("QDialog { background:white; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(34, 24, 34, 18)
        layout.setSpacing(16)
        layout.addWidget(label("微信扫一扫，金额随意", 16, INK, True), 0, CENTER)
        size = parent.screen().availableGeometry().size()
        limit = min(size.width() - 120, size.height() - 208, image.width())
        picture = label("")
        picture.setAccessibleName("微信收款码")
        picture.setPixmap(
            image.scaled(
                limit, limit, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        )
        layout.addWidget(picture, 0, CENTER)
        layout.addWidget(button("关闭", self.reject), 0, CENTER)


class AboutDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("关于素材整理助手")
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content, layout = box(False, 16, (24, 22, 24, 14), "surface")
        self.scroll.setWidget(content)
        shell.addWidget(self.scroll, 1)

        header, row = box(True, 14)
        logo = label("")
        logo.setPixmap(svg(LOGO, 60, 60, "0 0 40 40"))
        row.addWidget(logo)
        title, stack = box(False, 4)
        stack.addWidget(label("素材整理助手", 21, INK, True))
        stack.addWidget(label("整理电脑文件夹和 Android 手机中的照片与视频", 13, SOFT))
        row.addWidget(title, 1)
        layout.addWidget(header)

        details, rows = box(False, 2, (16, 10, 10, 10), "bar")
        for name, value, url in [
            ("版本", f"v{VERSION}", None),
            ("运行平台", f"{QSysInfo.prettyProductName()}  ·  {QSysInfo.currentCpuArchitecture()}", None),
            ("作者", AUTHOR, f"https://github.com/{AUTHOR}"),
            ("项目主页", REPO, PROJECT_URL),
        ]:
            field, cells = box(True, 12)
            cells.addWidget(label(name, 13, SOFT))
            cells.addStretch()
            if url:
                link = button(value, lambda dest=url: self.visit(dest), tip=url, style="link")
                link.setAccessibleName(f"{name} {value}")
                cells.addWidget(link)
            else:
                text = label(value, 14, BLUE if name == "版本" else INK, True)
                text.setMinimumHeight(29)
                cells.addWidget(text)
                cells.setContentsMargins(0, 0, 6, 0)
            rows.addWidget(field)
        layout.addWidget(details)
        self.tip_image = QPixmap(str(TIP_IMAGE))
        if not self.tip_image.isNull():
            layout.addWidget(self.tip_panel())
        shell.addWidget(line())
        footer, actions = box(True, 8, (24, 12, 24, 14))
        actions.addWidget(button("反馈问题", lambda: self.visit(PROJECT_URL + "/issues"), style="link"))
        actions.addWidget(button("使用协议", self.show_license, style="link"))
        actions.addStretch()
        actions.addWidget(button("关闭", self.reject))
        actions.addWidget(button("检查更新", self.accept, style="primary"))
        shell.addWidget(footer)
        self.setMinimumWidth(max(450, content.minimumSizeHint().width() + 12))
        content.setMinimumHeight(content.sizeHint().height())
        host = parent
        while host.parentWidget() is not None:
            host = host.parentWidget()
        available = min(host.height(), parent.screen().availableGeometry().height()) - 52
        full = content.sizeHint().height() + footer.sizeHint().height() + 1
        self.resize(self.minimumWidth(), min(full, max(300, available)))

    def tip_panel(self):
        panel, body = box(False, 6, (12, 14, 12, 12), "bar")
        heading, row = box(True, 6)
        cup = label("")
        cup.setPixmap(svg(CUP, 22, 22))
        row.addWidget(cup)
        row.addWidget(label("请作者喝杯咖啡", 16, INK, True))
        body.addWidget(heading, 0, CENTER)
        body.addWidget(label("如果它帮你省了时间，欢迎微信扫码打赏。", 13, SOFT), 0, CENTER)
        body.addSpacing(3)
        self.tip_button = QPushButton()
        self.tip_button.setAutoDefault(False)
        self.tip_button.setAccessibleName("放大微信收款码")
        self.tip_button.setToolTip("点击放大微信收款码")
        self.tip_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tip_button.setIcon(QIcon(self.tip_image))
        self.tip_button.setIconSize(QSize(180, 180))
        self.tip_button.setFixedWidth(212)
        self.tip_button.setStyleSheet("""
            QPushButton {background:white;border:1px solid #e2e7f1;border-radius:12px;padding:0;min-height:210px;max-height:210px;}
            QPushButton:hover, QPushButton:focus {border-color:#4059ee;}
        """)
        self.tip_button.clicked.connect(self.enlarge_tip)
        body.addWidget(self.tip_button, 0, CENTER)
        body.addWidget(label("点击二维码放大 · 自愿打赏，金额随意", 12, SOFT), 0, CENTER)
        return panel

    def enlarge_tip(self):
        preview = TipPreview(self, self.tip_image)
        preview.exec()
        preview.deleteLater()

    def show_license(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("素材整理助手 · 使用协议")
        layout = QVBoxLayout(dialog)
        docs = ROOT / "docs"
        choices = QComboBox()
        choices.setAccessibleName("选择协议或第三方声明")
        choices.addItem("素材整理助手免费使用许可协议", LICENSE_FILE)
        choices.addItem("第三方组件与版权声明", docs / "THIRD_PARTY_NOTICES.md")
        choices.addItem("第三方源码地址与 SHA-256", docs / "sources.json")
        for path in sorted((docs / "licenses").glob("*.txt")):
            choices.addItem(path.stem, path)
        layout.addWidget(choices)
        body = QPlainTextEdit()
        body.setReadOnly(True)
        body.setAccessibleName("使用协议全文")
        body.setStyleSheet("QPlainTextEdit {font-size:14px; padding:12px; border:0;}")

        def display():
            try:
                text = choices.currentData().read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                text = "无法读取本地文件，请在项目主页查看 LICENSE 和 docs 目录。"
            body.setPlainText(text)

        choices.currentIndexChanged.connect(display)
        display()
        layout.addWidget(body)
        layout.addWidget(
            label("本软件使用 Qt、FFmpeg 等第三方库，许可和源码见上方列表。", 12, SOFT), 0, CENTER
        )
        layout.addWidget(button("关闭", dialog.reject), 0, CENTER)
        size = self.screen().availableGeometry()
        dialog.resize(min(620, size.width() - 60), min(640, self.height()))
        dialog.exec()
        dialog.deleteLater()

    def visit(self, url):
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.information(self, "无法打开浏览器", f"请在浏览器中打开以下地址\n{url}")
