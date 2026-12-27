"""Editors for workspace display options and user-named layouts."""

from dataclasses import replace

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .layouts import BACKGROUNDS, RATIOS
from .widgets import BLUE, SOFT, box, button, label


def layout_icon(spec):
    pm = QPixmap(80, 60)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setPen(Qt.PenStyle.NoPen)
    r = pm.rect().adjusted(2, 3, -2, -3)
    for key in (spec.outer, "media" if spec.outer == "albums" else "albums"):
        if not getattr(spec, "show_" + key):
            continue
        edge = getattr(spec, key)
        part = r.adjusted(0, 0, 0, 0)
        if edge == "top":
            part.setHeight(14)
            r.setTop(part.bottom() + 4)
        elif edge == "bottom":
            part.setTop(part.bottom() - 13)
            r.setBottom(part.top() - 4)
        elif edge == "left":
            part.setWidth(17)
            r.setLeft(part.right() + 4)
        else:
            part.setLeft(part.right() - 16)
            r.setRight(part.left() - 4)
        p.fillRect(part, QColor(BLUE if key == "albums" else "#99a9e6"))
        if key == "media" and spec.columns > 1:
            for i in (1, 2):
                p.fillRect(part.left() + i * part.width() // 3, part.top(), 2, part.height(), QColor("#fff"))
    p.fillRect(r, QColor("#182238" if spec.immersive else "#cbd5ec"))
    p.end()
    return QIcon(pm)


class Appearance(QDialog):
    """Preview changes against the current photo, with transactional Cancel."""

    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("区域显示设置")
        self.window = window
        self.original = window.spec
        self.fields = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(label("区域显示设置", 18, bold=True))
        tabs = QTabWidget()
        tabs.setStyleSheet("""QTabWidget::pane {border:1px solid #dae0ef;background:white;}
        QTabBar::tab {padding:8px 14px;color:#52607a;}
        QTabBar::tab:selected {color:#334ecf;border-bottom:2px solid #4059ee;}
        QComboBox,QSpinBox {min-height:26px;} QWidget#settingsPane {background:white;}""")
        layout.addWidget(tabs)
        cols = {0: "自动", **{i: f"{i} 列" for i in range(1, 7)}}
        pages = [
            (
                "我的图集",
                [
                    (
                        "album_style",
                        "展示方式",
                        {"list": "标准列表", "compact": "紧凑列表", "large": "大图", "grid": "宫格"},
                    ),
                    ("album_columns", "宫格列数", cols),
                    ("cover", "封面大小", (24, 128)),
                    ("font", "名称字号", (11, 20)),
                    ("covers", "显示封面", None),
                    ("counts", "显示素材数量", None),
                    ("numbers", "显示数字快捷键", None),
                ],
            ),
            (
                "待分类",
                [
                    (
                        "flow",
                        "排列方向",
                        {"auto": "随停靠位置", "vertical": "纵向滚动", "horizontal": "横向胶片"},
                    ),
                    ("columns", "纵向列数", cols),
                    ("thumb", "缩略图最大宽度", (60, 300)),
                    (
                        "ratio",
                        "缩略图比例",
                        {k: {"auto": "默认", "original": "原始比例"}.get(k, k) for k in RATIOS},
                    ),
                    ("gap", "素材间距", {2: "紧凑", 6: "标准", 12: "宽松", 4: "精选网格"}),
                    ("crop", "居中裁剪", None),
                    ("filename", "显示文件名", None),
                    ("date", "显示拍摄或修改日期", None),
                    ("filesize", "显示文件大小", None),
                    ("duration", "显示已知视频时长", None),
                    ("video_badge", "显示视频标识", None),
                ],
            ),
            (
                "素材预览",
                [
                    ("background", "图片背景", {k: k for k in BACKGROUNDS}),
                    (
                        "fit",
                        "图片缩放",
                        {
                            "fit": "自适应窗口",
                            "original": "原始尺寸",
                            "width": "适应宽度",
                            "height": "适应高度",
                        },
                    ),
                    ("info", "文件信息", {"top": "顶部", "bottom": "底部", "off": "隐藏"}),
                    ("adaptive", "随窗口调整默认栏宽和高度", None),
                    ("navigation", "显示上一条和下一条", None),
                    ("auto_hide", "自动隐藏视频控制栏", None),
                ],
            ),
        ]
        for name, fields in pages:
            scroll = QScrollArea()
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setWidgetResizable(True)
            pane = QWidget()
            pane.setObjectName("settingsPane")
            form = QFormLayout(pane)
            form.setContentsMargins(20, 14, 20, 14)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
            form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
            form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
            form.setHorizontalSpacing(32)
            form.setVerticalSpacing(9)
            for key, text, options in fields:
                value = getattr(self.original, key)
                if options is None:
                    field = QCheckBox(text)
                    field.setChecked(value)
                    field.toggled.connect(self.changed)
                    form.addRow(field)
                else:
                    if isinstance(options, dict):
                        field = QComboBox()
                        for data, display in options.items():
                            field.addItem(display, data)
                        field.setCurrentIndex(field.findData(value))
                        field.currentIndexChanged.connect(self.changed)
                    else:
                        field = QSpinBox()
                        field.setRange(*options)
                        field.setSuffix(" px")
                        field.setValue(value)
                        field.valueChanged.connect(self.changed)
                    field.setMinimumWidth(155)
                    form.addRow(text, field)
                field.setAccessibleName(text)
                self.fields[key] = field
            scroll.setWidget(pane)
            tabs.addTab(scroll, name)
        layout.addWidget(label("窄窗口会自动减少列数。拖动此窗口可查看预览效果。", 12, SOFT))
        controls = QDialogButtonBox()
        controls.addButton(button("取消", self.reject), QDialogButtonBox.ButtonRole.RejectRole)
        controls.addButton(
            button("应用", self.accept, style="primary"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        layout.addWidget(controls)
        self.resize(432, min(562, window.height() - 40))
        self.dependencies()

    def dependencies(self):
        f = self.fields
        f["album_columns"].setEnabled(f["album_style"].currentData() == "grid")
        f["cover"].setEnabled(f["covers"].isChecked())
        f["columns"].setEnabled(f["flow"].currentData() != "horizontal")
        f["crop"].setEnabled(f["ratio"].currentData() != "original")

    def changed(self):
        self.dependencies()
        values = {}
        for key, field in self.fields.items():
            if isinstance(field, QComboBox):
                values[key] = field.currentData()
            elif isinstance(field, QSpinBox):
                values[key] = field.value()
            else:
                values[key] = field.isChecked()
        self.window.apply_layout(replace(self.original, **values), False)

    def done(self, result):
        self.window.apply_layout(self.window.spec if result else self.original, bool(result))
        super().done(result)
        self.deleteLater()


def save_as(window, spec, old=None, parent=None):
    name, ok = QInputDialog.getText(
        parent or window, "重命名布局" if old else "保存为新布局", "布局名称", text=old or ""
    )
    if ok:
        try:
            window.book.put(name, spec, old)
            window.note("已保存布局「" + name.strip() + "」")
            return name.strip()
        except ValueError as e:
            QMessageBox.warning(parent or window, "布局名称", str(e))


class LayoutManager(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("管理布局")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(480, min(560, window.height() - 40))
        self.window = window
        self.book = window.book
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        top, t = box()
        t.addWidget(label("布局方案", 18, bold=True))
        t.addStretch()
        t.addWidget(button("保存当前布局", lambda: self.clone(True), "new", style="link"))
        layout.addWidget(top)
        self.list = QListWidget()
        self.list.setIconSize(QSize(40, 30))
        self.list.setMinimumHeight(110)
        self.list.currentRowChanged.connect(self.buttons)
        self.list.itemDoubleClicked.connect(self.use)
        layout.addWidget(self.list, 1)
        row, bar = box(True, 4)
        self.rename = button("重命名", lambda: self.clone(False, True))
        self.delete = button("删除", self.remove)
        for btn in [
            button("复制", self.clone),
            self.rename,
            self.delete,
            button("设为默认", self.make_default),
        ]:
            bar.addWidget(btn)
        layout.addWidget(row)
        self.restore = QCheckBox("启动时分别恢复本地、手机和演示的上次布局")
        self.restore.setChecked(self.book.restore)
        self.restore.toggled.connect(self.remember)
        layout.addWidget(self.restore)
        layout.addWidget(label("关闭后，重新启动应用将使用默认布局。", 12, SOFT))
        bottom, b = box()
        b.addStretch()
        b.addWidget(button("关闭", self.reject))
        b.addWidget(button("使用所选布局", self.use, style="primary"))
        layout.addWidget(bottom)
        self.refresh(window.layout_name())

    def name(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self, current):
        self.list.clear()
        for name in self.book.names():
            text = name + ("    默认" if name == self.book.default else "")
            item = QListWidgetItem(layout_icon(self.book.get(name)), text, self.list)
            item.setData(Qt.ItemDataRole.UserRole, name)
            if name == current:
                self.list.setCurrentItem(item)
        if not self.list.currentItem():
            self.list.setCurrentRow(0)

    def buttons(self):
        for btn in [self.rename, self.delete]:
            btn.setEnabled(self.name() in self.book.custom)

    def clone(self, current=False, rename=False):
        spec = self.window.spec if current else self.book.get(self.name())
        name = save_as(self.window, spec, self.name() if rename else None, self)
        if name:
            self.refresh(name)

    def remove(self):
        name = self.name()
        if (
            name in self.book.custom
            and QMessageBox.question(self, "删除布局", f"删除「{name}」？只移除布局方案。")
            == QMessageBox.StandardButton.Yes
        ):
            self.book.remove(name)
            self.refresh(self.book.default)

    def make_default(self):
        self.book.default = self.name()
        self.restore.setChecked(False)
        self.book.save()
        self.refresh(self.book.default)

    def remember(self, state):
        self.book.restore = state
        self.book.save()

    def use(self):
        self.window.apply_layout(self.book.get(self.name()))
        self.accept()
