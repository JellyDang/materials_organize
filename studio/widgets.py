import sys

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPointF,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListView,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

BLUE = "#4059ee"
INK = "#182238"
SOFT = "#707d91"
FONT = "PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI"
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
ICONS = {
    "pin": "M8 3h8l-1 7 4 4v1H5v-1l4-4zM12 15v6",
    "more": "M4 12h.1M12 12h.1M20 12h.1",
    "check": "M5 12l4 4 10-10",
    "gear": "M10 2h4l.6 2.4 2.3 1.3 2.3-.6 2 3.4-1.7 1.8v3.4l1.7 1.8-2 3.4-2.3-.6-2.3 1.3L14 22h-4l-.6-2.4-2.3-1.3-2.3.6-2-3.4 1.7-1.8v-3.4L2.8 8.5l2-3.4 2.3.6 2.3-1.3zM15.5 12a3.5 3.5 0 1 0-7 0 3.5 3.5 0 1 0 7 0",
    "new": "M12 5v14M5 12h14",
    "undo": "M9 5L3 11l6 6M4 11h10q7 0 7 8",
    "reload": "M21 10a9 9 0 1 0-2 8M21 4v6h-6",
    "up": "M8 4h13M8 10h9M8 16h5M4 3v17m-3-3 3 3 3-3",
    "down": "M8 16h13M8 10h9M8 4h5M4 20V3M1 6l3-3 3 3",
    "folder": "M3 7q0-3 3-3h4l3 3h6q2 0 2 2v9q0 2-2 2H5q-2 0-2-2z",
    "settings": "M3 7h5m4 0h9M3 17h9m4 0h5M8 5v4h4V5zM12 15v4h4v-4z",
    "prev": "M15 5l-7 7 7 7",
    "next": "M9 5l7 7-7 7",
    "play": "M6 4l14 8-14 8z",
    "pause": "M8 5v14M16 5v14",
    "plus": "M17 17l5 5M10 7v6M7 10h6M18 10a8 8 0 1 0-16 0 8 8 0 1 0 16 0",
    "minus": "M17 17l5 5M7 10h6M18 10a8 8 0 1 0-16 0 8 8 0 1 0 16 0",
    "expand": "M9 4H4v5M15 4h5v5M4 15v5h5M20 15v5h-5",
    "sound": "M3 9h4l5-4v14l-5-4H3zM16 8q4 4 0 8M19 5q7 7 0 14",
    "mute": "M3 9h4l5-4v14l-5-4H3zM16 9l6 6M22 9l-6 6",
    "phone": "M8 2h8q3 0 3 3v14q0 3-3 3H8q-3 0-3-3V5q0-3 3-3M11 18h2",
    "exit": "M9 4H4v16h5m-1-8h13m-5-5 5 5-5 5",
    "rotate": "M20 10a8 8 0 1 0-1 7M20 4v6h-6",
    "all": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    "image": "M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M14 9h1",
    "video": "M3 5h13v14H3zM16 10l6-4v12l-6-4",
}
LOGO = """<rect x="1" y="1" width="38" height="38" rx="11" fill="#435df1"/>
<path d="M10 14L27 9l4 15-17 5z" fill="#aebeff"/>
<rect x="9" y="14" width="21" height="16" rx="3" fill="#fff"/>
<path d="M11 27l6-7 4 4 3-3 4 6z" fill="#455ef0"/><circle cx="24" cy="18" r="1.7" fill="#ff964f"/>"""
PHONE = """<ellipse cx="122" cy="155" rx="86" ry="8" fill="#e5eaf9"/>
<g transform="rotate(-10 105 80)"><rect x="65" y="12" width="80" height="141" rx="15" fill="#25304f"/>
<rect x="69" y="16" width="72" height="132" rx="12" fill="#c9dcff"/>
<path d="M69 89l28-38 24 31 20-19v53H69z" fill="#87a7fa"/>
<path d="M69 108l35-32 37 34v25q0 13-12 13H81q-12 0-12-12z" fill="#415ae8"/>
<circle cx="105" cy="23" r="3" fill="#243351"/><path d="M96 142h18" stroke="white" stroke-width="3"/></g>
<g transform="rotate(10 165 88)"><rect x="117" y="60" width="93" height="72" rx="10" fill="#d8dff5"/>
<rect x="115" y="56" width="93" height="72" rx="10" fill="white"/>
<rect x="121" y="62" width="81" height="60" rx="5" fill="#e7ecff"/>
<circle cx="181" cy="79" r="9" fill="#ffac5a"/>
<path d="M121 107l25-25 24 25 12-11 20 17v4q0 5-5 5h-71q-5 0-5-5z" fill="#5269ed"/></g>
<path d="M178 19v20M168 29h20M38 78v13M31 84h14" stroke="#8f9efa" stroke-width="4" stroke-linecap="round"/>"""

STYLE = """
QWidget {color:#1b263b; font-size:14px;}
QWidget#surface, QDialog, QMessageBox {background:#fff;}
QWidget#canvas {background:#141821;}
QWidget#bar {background:#f3f5f9; border-radius:10px;}
QWidget#waiting {background:#f6f8fe;}
QWidget#line {background:#e5e8ef;}
QLabel {background:transparent;}
QPushButton {border:none;background:transparent;padding:6px 9px;border-radius:7px;min-height:21px;}
QPushButton:hover {background:#edf1fc;color:#354fdb;}
QPushButton:pressed {background:#dfe5ff;}
QPushButton:disabled {color:#aab3c2;}
QPushButton:focus-visible, QLineEdit:focus {border:1px solid #5874fa;}
QPushButton#primary {background:#4059ee;color:white;font-weight:600;}
QPushButton#primary:hover {background:#3149d2;}
QPushButton#primary:disabled {background:#c1c8ec;}
QPushButton#tab {padding:6px 12px;color:#576477;}
QPushButton#tab:checked {background:#fff;color:#354fe3;font-weight:600;}
QPushButton#dark {color:#f2f4ff;}
QPushButton#dark:hover {background:#343a47;}
QLineEdit {background:#f4f6fa;padding:8px;border-radius:7px;border:1px solid #edf0f6;}
QListView {border:none;outline:none;background:white;}
QListWidget::item {padding:7px;}
QListWidget::item:selected {background:#e7ebff;color:#22317b;}
QScrollBar:vertical {background:transparent;width:7px;}
QScrollBar::handle:vertical {background:#c8cfdc;min-height:28px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
QSlider::groove:horizontal {height:4px;background:#555c6b;border-radius:2px;}
QSlider::sub-page:horizontal {background:#8798ff;border-radius:2px;}
QSlider::handle:horizontal {background:white;margin:-5px 0;width:14px;border-radius:7px;}
QSplitter::handle {background:#e9edf6;}
QSplitter::handle:hover, QSplitter::handle:pressed {background:#7389ff;}
QPushButton#link {color:#4059ee; padding:4px 6px;}
QPushButton#link:checked {background:#e9edff;}
QMenu {background:white; border:1px solid #dae0ef; padding:5px;}
QMenu::item {padding:7px 24px 7px 12px;}
QMenu::item:selected {background:#e9edff;color:#3149d2;}
QToolTip {background:#fff;color:#182238;border:1px solid #ddd;padding:4px;}
"""


def svg(body, w, h, view="0 0 24 24"):
    data = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{body}</svg>'
    pix = QPixmap(w * 2, h * 2)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    QSvgRenderer(data.encode()).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return pix


def icon(name, color=INK):
    path = ICONS[name]
    return QIcon(
        svg(
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
            20,
            20,
        )
    )


def font(px, bold=False):
    f = QFont(FONT)
    f.setPixelSize(px)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def box(horizontal=True, gap=8, margin=0, name=""):
    w = QWidget()
    w.setObjectName(name)
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(w)
    layout.setSpacing(gap)
    layout.setContentsMargins(*((margin,) * 4 if isinstance(margin, int) else margin))
    return w, layout


def label(text, size=14, color=INK, bold=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setStyleSheet(f"color:{color};font-size:{size}px;font-weight:{600 if bold else 400};")
    return w


def button(text, action, glyph="", tip="", style=""):
    w = QPushButton(text)
    w.setObjectName(style)
    if glyph:
        w.setIcon(icon(glyph, "#fff" if style in ("primary", "dark") else INK))
        w.setIconSize(QSize(18, 18))
        if not text:
            w.setFixedSize(34, 34)
    w.setToolTip(tip or text)
    w.setAccessibleName(tip or text)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(lambda _=False: action())
    return w


def line(vertical=False):
    w = QWidget()
    w.setObjectName("line")
    (w.setFixedWidth if vertical else w.setFixedHeight)(1)
    return w


def clock(ms):
    secs = ms // 1000
    return f"{secs // 60:02d}:{secs % 60:02d}"


class Rows(QAbstractListModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.values = []

    def reset(self, values):
        self.beginResetModel()
        self.values = values
        self.endResetModel()

    def remove_at(self, row):
        self.beginRemoveRows(QModelIndex(), row, row)
        self.values.pop(row)
        self.endRemoveRows()

    def rowCount(self, parent=None):
        return len(self.values)

    def data(self, index, role):
        if index.isValid() and role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.AccessibleTextRole):
            v = self.values[index.row()]
            return v[0] if isinstance(v, tuple) else v.path


def cropped(p, image, rect, radius):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.fillPath(path, QColor("#e6ebf5"))
    if image and not image.isNull():
        p.save()
        p.setClipPath(path)
        size = image.size().scaled(rect.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        dest = QRectF(0, 0, size.width(), size.height())
        dest.moveCenter(rect.center())
        p.drawImage(dest, image)
        p.restore()


class Tiles(QStyledItemDelegate):
    def __init__(self, view, album, thumb):
        super().__init__(view)
        self.view, self.album, self.thumb = view, album, thumb

    def sizeHint(self, option, index):
        w = self.view.viewport().width()
        return QSize(w, 70 if self.album else max(88, round(w * 0.635)))

    def paint(self, p, option, index):
        p.save()
        try:
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            r = QRectF(option.rect)
            value = index.model().values[index.row()]
            if self.album:
                path, items, shortcut = value
                hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
                if hover or self.view.active == path:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("#edf1ff"))
                    p.drawRoundedRect(r.adjusted(6, 2, -5, -2), 10, 10)
                target = QRectF(15, r.y() + 11, 48, 48)
                cropped(p, self.thumb(items[0]) if items else None, target, 8)
                if not items:
                    icon("folder", BLUE).paint(p, target.adjusted(12, 12, -12, -12).toRect())
                p.setPen(QColor(INK))
                p.setFont(font(14, True))
                name = path.rsplit("/", 1)[-1]
                badge = shortcut < 10 and r.width() > 188
                text = p.fontMetrics().elidedText(
                    name, Qt.TextElideMode.ElideRight, int(r.width() - 82 - 32 * (badge or hover))
                )
                p.drawText(r.adjusted(75, 10, -4, -26), LEFT, text)
                p.setFont(font(12))
                p.setPen(QColor(SOFT))
                p.drawText(r.adjusted(75, 34, -8, -10), LEFT, f"{len(items):,} 项")
                if path in self.view.pinned:
                    p.setBrush(QColor(BLUE))
                    p.setPen(QPen(QColor("white"), 1.5))
                    p.drawEllipse(QPointF(57, r.y() + 16), 10, 10)
                    icon("pin", "#ffffff").paint(p, QRectF(50, r.y() + 9, 14, 14).toRect())
                if hover:
                    icon("more", BLUE).paint(p, QRectF(r.right() - 35, r.y() + 25, 20, 20).toRect())
                elif badge:
                    b = QRectF(r.right() - 36, r.y() + 24, 22, 22)
                    p.setPen(QPen(QColor("#dee3ed")))
                    p.setBrush(QColor("#f9fafd"))
                    p.drawRoundedRect(b, 5, 5)
                    p.setPen(QColor(SOFT))
                    p.drawText(b, CENTER, str(shortcut))
                if self.view.drop_mark and self.view.drop_mark[0] == index.row():
                    p.setPen(QPen(QColor(BLUE), 3))
                    y = r.bottom() - 2 if self.view.drop_mark[1] else r.top() + 2
                    p.drawLine(QPointF(8, y), QPointF(r.right() - 8, y))
            else:
                t = r.adjusted(14, 6, -14, -6)
                cropped(p, self.thumb(value), t, 8)
                if index.row() == self.view.currentIndex().row():
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(QColor(BLUE), 3))
                    p.drawRoundedRect(t.adjusted(-3, -3, 3, 3), 11, 11)
                if self.view.multi:
                    checked = value.key in self.view.marked
                    p.setPen(QPen(QColor("white"), 1.6))
                    p.setBrush(QColor(BLUE) if checked else QColor(10, 20, 38, 120))
                    p.drawEllipse(t.topLeft() + QPointF(17, 17), 10, 10)
                    if checked:
                        icon("check", "#ffffff").paint(
                            p, QRectF(t.topLeft() + QPointF(8, 8), QSize(18, 18)).toRect()
                        )
                if value.video:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(12, 18, 30, 180))
                    b = QRectF(t.right() - 72, t.bottom() - 29, 65, 22)
                    p.drawRoundedRect(b, 5, 5)
                    p.setPen(QColor("white"))
                    p.setFont(font(11, True))
                    p.drawText(b, CENTER, "▶  " + clock(value.duration))
        finally:
            p.restore()


class Rail(QListView):
    menu = Signal(str, object)
    dropped = Signal(str, str, bool)
    picked = Signal(int, object)

    def __init__(self, album, thumb, clicked):
        super().__init__()
        self.album = album
        self.marked, self.pinned = set(), set()
        self.multi = False
        self.active = self.pressed_at = self.drop_mark = None
        self.rows = Rows(self)
        self.setModel(self.rows)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setItemDelegate(Tiles(self, album, thumb))
        self.action = clicked
        self.setSelectionMode(QListView.SelectionMode.NoSelection)
        self.setToolTip(
            "拖动图集排序，右键查看内容或置顶" if album else "按住 Ctrl / ⌘ 多选，按住 Shift 连选"
        )
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        idx = self.indexAt(pos)
        self.pressed_at = None
        if not idx.isValid():
            return
        if self.album and (
            event.button() == Qt.MouseButton.RightButton
            or (sys.platform == "darwin" and event.modifiers() & Qt.KeyboardModifier.MetaModifier)
        ):
            self.menu.emit(self.rows.values[idx.row()][0], self.viewport().mapToGlobal(pos))
        elif event.button() == Qt.MouseButton.LeftButton:
            self.pressed_at = (pos, idx.row(), self.rows.values, event.modifiers())

    def mouseMoveEvent(self, event):
        if not self.album or not self.pressed_at or not event.buttons() & Qt.MouseButton.LeftButton:
            return super().mouseMoveEvent(event)
        pos = event.position().toPoint()
        if (
            not self.drop_mark
            and (pos - self.pressed_at[0]).manhattanLength() < QApplication.startDragDistance()
        ):
            return
        self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        scroll = self.verticalScrollBar()
        if pos.y() < 18 or pos.y() > self.viewport().height() - 18:
            scroll.setValue(scroll.value() + (-12 if pos.y() < 18 else 12))
        idx = self.indexAt(pos)
        self.drop_mark = (idx.row(), pos.y() > self.visualRect(idx).center().y())
        self.viewport().update()

    def mouseReleaseEvent(self, event):
        down, mark = self.pressed_at, self.drop_mark
        self.pressed_at = self.drop_mark = None
        self.viewport().unsetCursor()
        self.viewport().update()
        if not down or event.button() != Qt.MouseButton.LeftButton:
            return
        start, i, values, mods = down
        pos = event.position().toPoint()
        idx = self.indexAt(pos)
        if not idx.isValid() or values is not self.rows.values:
            return
        row = idx.row()
        if mark:
            if row != i:
                self.dropped.emit(values[i][0], values[row][0], pos.y() > self.visualRect(idx).center().y())
            return
        if i != row or (start - pos).manhattanLength() >= QApplication.startDragDistance():
            return
        if not self.album:
            self.picked.emit(i, mods)
        elif pos.x() > self.viewport().width() - 42:
            self.menu.emit(values[i][0], self.viewport().mapToGlobal(pos))
        else:
            self.action(values[i])


class Photo(QWidget):
    double = Signal()

    def __init__(self):
        super().__init__()
        self.display(None, "")

    def display(self, image, message=""):
        self.image, self.message = image, message
        self.angle, self.factor, self.offset = 0, 1, QPointF()
        self.update()

    def zoom(self, by):
        self.factor = max(0.25, min(12, self.factor * by))
        if self.factor <= 1:
            self.offset = QPointF()
        self.update()

    def wheelEvent(self, event):
        self.zoom(1.2 if event.angleDelta().y() > 0 else 1 / 1.2)

    def mouseDoubleClickEvent(self, event):
        self.double.emit()

    def mousePressEvent(self, event):
        self.anchor = event.position()

    def mouseMoveEvent(self, event):
        if self.factor > 1 and hasattr(self, "anchor"):
            self.offset += event.position() - self.anchor
            self.anchor = event.position()
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        if self.image:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.translate(QRectF(self.rect()).center() + self.offset)
            p.rotate(self.angle)
            w, h = self.width(), self.height()
            if self.angle % 180:
                h, w = w, h
            scale = self.factor * min(w / self.image.width(), h / self.image.height())
            p.scale(scale, scale)
            p.drawImage(QPointF(-self.image.width() / 2, -self.image.height() / 2), self.image)
        else:
            p.setPen(QColor("#c6cedf"))
            p.setFont(font(15))
            p.drawText(self.rect().adjusted(18, 0, -18, 0), CENTER | Qt.TextFlag.TextWordWrap, self.message)
        p.end()
