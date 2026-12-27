import sys
from datetime import datetime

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
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from .layouts import RATIOS, Layout

BLUE = "#4059ee"
INK = "#182238"
SOFT = "#707d91"
FONT = "PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI"
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
ICONS = {
    "layout": "M3 4h18v16H3zM9 4v16M16 4v16",
    "close": "M6 6l12 12M18 6L6 18",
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

STYLE = """
QWidget {color:#1b263b; font-size:14px;}
QWidget#surface, QDialog, QMessageBox {background:#fff;}
QWidget#canvas {background:#141821;}
QWidget#bar {background:#f3f5f9; border-radius:10px;}
QWidget#waiting {background:#f6f8fe;}
QWidget#sourceCard {background:white; border:1px solid #e0e6f5; border-radius:16px;}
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
QScrollBar:horizontal {background:transparent;height:7px;}
QScrollBar::handle:horizontal {background:#c8cfdc;min-width:28px;border-radius:3px;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
QScrollBar::add-page:horizontal,QScrollBar::sub-page:horizontal {background:transparent;}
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

    def insert_at(self, row, item):
        self.beginInsertRows(QModelIndex(), row, row)
        self.values.insert(row, item)
        self.endInsertRows()

    def remove_at(self, row):
        self.beginRemoveRows(QModelIndex(), row, row)
        self.values.pop(row)
        self.endRemoveRows()

    def rowCount(self, parent=None):
        return len(self.values)

    def data(self, index, role):
        if index.isValid() and role in (
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.AccessibleTextRole,
        ):
            v = self.values[index.row()]
            return v[0] if isinstance(v, tuple) else v.path


def cropped(p, image, rect, radius, crop=True):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.fillPath(path, QColor("#e6ebf5"))
    if image and not image.isNull():
        p.save()
        p.setClipPath(path)
        size = image.size().scaled(
            rect.size().toSize(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding if crop else Qt.AspectRatioMode.KeepAspectRatio,
        )
        dest = QRectF(0, 0, size.width(), size.height())
        dest.moveCenter(rect.center())
        p.drawImage(dest, image)
        p.restore()


class Tiles(QStyledItemDelegate):
    def __init__(self, view, album, thumb):
        super().__init__(view)
        self.view, self.album, self.thumb = view, album, thumb

    def sizeHint(self, option, index):
        return self.view.cell()

    def album_tile(self, p, r, value, hover, row):
        view = self.view
        path, items, num = value
        cfg = view.config
        style = cfg.album_style
        stack = style in ("large", "grid") and (not view.strip or r.height() >= 92)
        compact = style == "compact" or (view.strip and r.height() < 60)
        selected = view.active == path
        if view.drop_target == path:
            p.setPen(QPen(QColor(BLUE), 2))
            p.setBrush(QColor("#e1e8ff"))
            p.drawRoundedRect(r.adjusted(4, 2, -4, -2), 9, 9)
        elif hover or selected or view.strip:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#e7ecff" if hover or selected else "#f2f5fb"))
            p.drawRoundedRect(r.adjusted(5, 3, -5, -3), 9, 9)
        side = min(cfg.cover, r.height() - 14, r.width() * 0.36)
        if compact:
            side = min(side, 26)
        if stack:
            side = max(16, min(r.width() - 16, r.height() - cfg.font - 17 - 17 * cfg.counts))
        x, y = r.left() + 12, r.center().y() - side / 2
        if stack:
            x, y = r.center().x() - side / 2, r.top() + 6
        if cfg.covers:
            target = QRectF(x, y, side, side)
            cropped(
                p,
                self.thumb(view.covers.get(path) or items[0]) if items else None,
                target,
                7,
            )
            if not items:
                icon("folder", BLUE).paint(
                    p,
                    target.adjusted(side * 0.2, side * 0.2, -side * 0.2, -side * 0.2).toRect(),
                )
        if path in view.pinned:
            cx = x + side - 5 if cfg.covers else r.left() + 7
            cy = y + 5 if cfg.covers else r.top() + 7
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(BLUE))
            p.drawEllipse(QPointF(cx, cy), 6, 6)
            icon("pin", "#fff").paint(p, QRectF(cx - 5, cy - 5, 10, 10).toRect())
        number = cfg.numbers and bool(num)
        badge = hover or number
        bx = r.right() - 32
        by = r.top() + 5 if stack and cfg.covers else r.center().y() - 11
        if badge:
            b = QRectF(bx, by, 23, 22)
            p.setBrush(QColor("#ffffff"))
            p.setPen(QPen(QColor("#dce4f3"), 1))
            p.drawRoundedRect(b, 6, 6)
            if hover:
                icon("more", BLUE).paint(p, b.toRect())
            else:
                p.setFont(font(11, True))
                p.setPen(QColor(BLUE))
                p.drawText(b, CENTER, str(num))
        start = r.left() + 10 if stack or not cfg.covers else x + side + 10
        reserve = 36 if badge and not (stack and cfg.covers) else 10
        space = max(1, int(r.right() - start - reserve))
        detail = f"{len(items):,} 项" if cfg.counts else ""
        if path in view.sources:
            detail = "来源" if compact or not detail else "来源 · " + detail
        if view.show_parents and "/" in path and not compact:
            detail = (detail + " · " if detail else "") + path.rsplit("/", 1)[0]
        single = compact or not detail
        baseline = (
            y + side + 3
            if stack and cfg.covers
            else r.center().y() - (cfg.font + 6 + (0 if single else 18)) / 2
        )
        p.setFont(font(cfg.font, True))
        p.setPen(QColor(BLUE if path in view.sources else INK))
        align = CENTER if stack and cfg.covers else LEFT
        text = path.rsplit("/", 1)[-1]
        extra = min(space // 2, 34) if compact and detail else 0
        p.drawText(
            QRectF(start, baseline, space - extra, cfg.font + 6),
            align,
            p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, space - extra),
        )
        if detail:
            p.setFont(font(11 if compact else 12))
            p.setPen(QColor(SOFT))
            rect = QRectF(start, baseline + cfg.font + 6, space, 18)
            if compact:
                rect = QRectF(start + space - extra, baseline, extra, cfg.font + 6)
            p.drawText(
                rect,
                align,
                p.fontMetrics().elidedText(detail, Qt.TextElideMode.ElideMiddle, int(rect.width())),
            )
        if view.drop_mark and view.drop_mark[0] == row:
            p.setPen(QPen(QColor(BLUE), 3))
            if view.across:
                x = r.right() - 2 if view.drop_mark[1] else r.left() + 2
                p.drawLine(QPointF(x, r.top() + 4), QPointF(x, r.bottom() - 4))
            else:
                y = r.bottom() - 2 if view.drop_mark[1] else r.top() + 2
                p.drawLine(QPointF(r.left() + 8, y), QPointF(r.right() - 8, y))

    def media_tile(self, p, r, m, row):
        view = self.view
        cfg = view.config
        pad = cfg.gap
        margin = pad + 8 if not view.strip and not view.across else pad
        details = []
        if cfg.filename:
            details.append(m.name)
        fields = []
        if cfg.date and m.taken:
            try:
                fields.append(datetime.fromtimestamp(m.taken).strftime("%Y/%m/%d"))
            except (OSError, ValueError, OverflowError):
                pass
        if cfg.filesize:
            fields.append(f"{m.size / 1048576:.1f} MB")
        if cfg.date or cfg.filesize:
            details.append("  ·  ".join(fields))
        t = r.adjusted(margin, pad, -margin, -pad - 18 * len(details))
        if min(t.width(), t.height()) < 5:
            return
        if view.strip:
            height = min(t.height(), t.width() * (RATIOS[cfg.ratio] or 0.635))
            t.setTop(t.top() + (t.height() - height) / 2)
            t.setHeight(height)
        elif t.width() > cfg.thumb:
            t.setWidth(cfg.thumb)
            t.moveLeft(r.center().x() - t.width() / 2)
        cropped(p, self.thumb(m), t, 7, cfg.crop and cfg.ratio != "original")
        if row == view.currentIndex().row():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(BLUE), 2.5))
            p.drawRoundedRect(t.adjusted(-1.5, -1.5, 1.5, 1.5), 9, 9)
        if view.multi:
            checked = m.key in view.marked
            p.setPen(QPen(QColor("white"), 1.5))
            p.setBrush(QColor(BLUE) if checked else QColor(10, 20, 38, 120))
            p.drawEllipse(t.topLeft() + QPointF(14, 14), 10, 10)
            if checked:
                icon("check", "#fff").paint(p, QRectF(t.left() + 5, t.top() + 5, 18, 18).toRect())
        if m.video:
            duration = m.duration or view.durations.get(m.key)
            stamp = clock(duration) if cfg.duration and duration else ""
            if cfg.video_badge:
                stamp = "▶  " + (stamp or "视频")
            if stamp:
                p.setFont(font(11, True))
                width = min(t.width() - 4, p.fontMetrics().horizontalAdvance(stamp) + 14)
                b = QRectF(t.right() - width - 3, t.bottom() - 23, width, 20)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(12, 18, 30, 185))
                p.drawRoundedRect(b, 5, 5)
                p.setPen(QColor("#fff"))
                p.drawText(
                    b,
                    CENTER,
                    p.fontMetrics().elidedText(stamp, Qt.TextElideMode.ElideRight, int(width)),
                )
        for i, text in enumerate(details):
            p.setPen(QColor(INK if cfg.filename and not i else SOFT))
            p.setFont(font(12 if cfg.filename and not i else 11))
            p.drawText(
                QRectF(t.left(), t.bottom() + 3 + i * 18, t.width(), 17),
                LEFT,
                p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, int(t.width())),
            )

    def paint(self, p, option, index):
        p.save()
        try:
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            r = QRectF(option.rect)
            value = index.model().values[index.row()]
            if self.album:
                self.album_tile(
                    p,
                    r,
                    value,
                    bool(option.state & QStyle.StateFlag.State_MouseOver),
                    index.row(),
                )
            else:
                self.media_tile(p, r, value, index.row())
        finally:
            p.restore()


class Rail(QListView):
    menu = Signal(str, object)
    dropped = Signal(str, str, bool)
    picked = Signal(int, object)

    def __init__(self, album, thumb, clicked):
        super().__init__()
        self.config = Layout()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.covers = {}
        self.durations = {}
        self.strip = self.across = False
        self.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.show_parents = False
        self.album = album
        self.marked, self.pinned = set(), set()
        self.sources = frozenset()
        self.drop_target = None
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
            "拖动图集排序，右键查看内容、重新分类或设置快捷键"
            if album
            else "拖到图集分类，Ctrl / ⌘ 多选，Shift 连选"
        )
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def arrange(self, cfg, horizontal):
        self.config = cfg
        self.strip = horizontal if self.album or cfg.flow == "auto" else cfg.flow == "horizontal"
        self.across = self.strip or (cfg.album_style == "grid" if self.album else cfg.columns != 1)
        self.pressed_at = self.drop_mark = None
        self.setFlow(QListView.Flow.LeftToRight if self.across else QListView.Flow.TopToBottom)
        self.setWrapping(self.across and not self.strip)
        policy = Qt.ScrollBarPolicy
        self.setHorizontalScrollBarPolicy(
            policy.ScrollBarAsNeeded if self.strip else policy.ScrollBarAlwaysOff
        )
        self.setVerticalScrollBarPolicy(policy.ScrollBarAlwaysOff if self.strip else policy.ScrollBarAsNeeded)
        self.scheduleDelayedItemsLayout()
        self.viewport().update()

    def cell(self):
        cfg = self.config
        # Wrapped lists reserve the scrollbar even while Qt is measuring a short list.
        vw = (
            max(1, self.width() - self.verticalScrollBar().sizeHint().width())
            if self.across and not self.strip
            else max(1, self.viewport().width())
        )
        vh = max(1, self.viewport().height())
        if self.album:
            if self.strip:
                return QSize(max(194, cfg.cover + 146), vh)
            if cfg.album_style == "compact":
                return QSize(vw, max(40, cfg.font + 18))
            if cfg.album_style == "list":
                return QSize(vw, max(cfg.cover + 22 if cfg.covers else 0, cfg.font + 38))
            n = (cfg.album_columns or max(1, vw // 133)) if self.across else 1
            w = max(1, vw - 1) // min(n, max(1, vw // 102))
            side = min(w - 16, round(cfg.cover * (3.5 if not self.across else 2))) if cfg.covers else 0
            return QSize(w, side + cfg.font + 24 + 18 * cfg.counts)
        extra = 18 * (int(cfg.filename) + int(cfg.date or cfg.filesize))
        ratio = RATIOS[cfg.ratio] or 0.635
        if self.strip:
            width = min(cfg.thumb, max(60, int((vh - extra - 2 * cfg.gap) / ratio)))
            return QSize(width + cfg.gap * 2, max(1, vh))
        n = cfg.columns or max(1, vw // (cfg.thumb + cfg.gap * 2))
        w = max(1, vw - 1) // min(n, max(1, vw // (66 + 2 * cfg.gap)))
        inner = min(w - 2 * cfg.gap - (0 if self.across else 16), cfg.thumb)
        height = round(max(48, inner * ratio)) + 2 * cfg.gap
        if cfg.ratio == "auto" and not self.across and cfg.thumb == 252:
            height = max(88, round(min(300, w) * 0.635))
        return QSize(w, height + extra)

    def wheelEvent(self, event):
        if self.strip and not event.angleDelta().x() and not event.pixelDelta().x():
            scroll = self.horizontalScrollBar()
            scroll.setValue(scroll.value() - (event.pixelDelta().y() or event.angleDelta().y()))
            event.accept()
        else:
            super().wheelEvent(event)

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
        scroll = self.horizontalScrollBar() if self.strip else self.verticalScrollBar()
        coord, extent = (
            (pos.x(), self.viewport().width()) if self.strip else (pos.y(), self.viewport().height())
        )
        if coord < 18 or coord > extent - 18:
            scroll.setValue(scroll.value() + (-12 if coord < 18 else 12))
        idx = self.indexAt(pos)
        self.drop_mark = (
            idx.row(),
            pos.x() > self.visualRect(idx).center().x()
            if self.across
            else pos.y() > self.visualRect(idx).center().y(),
        )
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
                self.dropped.emit(
                    values[i][0],
                    values[row][0],
                    pos.x() > self.visualRect(idx).center().x()
                    if self.across
                    else pos.y() > self.visualRect(idx).center().y(),
                )
            return
        if i != row or (start - pos).manhattanLength() >= QApplication.startDragDistance():
            return
        if not self.album:
            self.picked.emit(i, mods)
        elif pos.x() > self.visualRect(idx).right() - 34 and (
            not self.config.covers
            or self.config.album_style not in ("large", "grid")
            or pos.y() < self.visualRect(idx).top() + 32
            or (self.strip and self.cell().height() < 92)
        ):
            self.menu.emit(values[i][0], self.viewport().mapToGlobal(pos))
        else:
            self.action(values[i])


class Photo(QWidget):
    double = Signal()

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.fit = "fit"
        self.display(None, "")

    def display(self, image, message="", *, reset=True):
        self.image, self.message = image, message
        if reset:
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
        if (self.factor > 1 or self.fit != "fit") and hasattr(self, "anchor"):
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
            x, y = w / self.image.width(), h / self.image.height()
            scale = self.factor * {"original": 1, "width": x, "height": y, "fit": min(x, y)}[self.fit]
            p.scale(scale, scale)
            p.drawImage(QPointF(-self.image.width() / 2, -self.image.height() / 2), self.image)
        else:
            p.setPen(QColor("#c6cedf"))
            p.setFont(font(15))
            p.drawText(
                self.rect().adjusted(18, 0, -18, 0),
                CENTER | Qt.TextFlag.TextWordWrap,
                self.message,
            )
        p.end()
