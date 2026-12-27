"""Rearrange the live views without resetting models, selection or playback."""

from dataclasses import replace

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QSplitter

from .layout_dialogs import Appearance, LayoutManager, layout_icon, save_as
from .layouts import BACKGROUNDS, EDGES, POS, PRESETS, Layout, LayoutBook
from .widgets import BLUE, CENTER, box, button, label

H, V = Qt.Orientation.Horizontal, Qt.Orientation.Vertical


def axis(edge):
    return H if edge in ("left", "right") else V


class Grip(QLabel):
    """A title handle captures the mouse until release; no file drag/drop is involved."""

    def __init__(self, window, panel):
        super().__init__("⠿  " + POS.get(panel, "素材预览"))
        self.owner = window
        self.panel = panel
        self.setToolTip("拖到工作台边缘停靠，拖动预览可与侧栏互换")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setStyleSheet("color:#334ecf;font-weight:600;padding-left:8px")
        self.origin = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.origin = event.globalPosition().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if (
            self.origin is not None
            and (event.globalPosition().toPoint() - self.origin).manhattanLength()
            >= QApplication.startDragDistance()
        ):
            self.owner.drag_to(self.panel, event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        pos = event.globalPosition().toPoint()
        self.owner.drop_hint.hide()
        if (
            self.origin is not None
            and (pos - self.origin).manhattanLength() >= QApplication.startDragDistance()
        ):
            self.owner.drag_to(self.panel, pos, True)
        self.origin = None


class Workspace:
    def init_workspace(self):
        self.book = LayoutBook(self.opts)
        self.spec = Layout()
        self.scope = None
        self.editing = False
        self.changing = False
        self.before_full = None
        self.full_active = False
        self.chrome_visible = True
        self.panels = {"albums": self.left, "media": self.right}
        self.shelf, self.shelf_row = box(True, 8, (12, 0, 12, 0), "bar")
        self.shelf.setFixedHeight(44)
        row = self.shelf_row
        row.addWidget(label("编辑布局", 15, BLUE, True))
        row.addWidget(label("拖动标题停靠", 12))
        row.addStretch()
        for key, name in POS.items():
            row.addWidget(button(name, lambda k=key: self.position_menu(k)))
        row.addWidget(
            button(
                "互换",
                lambda: self.apply_layout(replace(self.spec, albums=self.spec.media, media=self.spec.albums)),
            )
        )
        row.addWidget(button("还原", lambda: self.apply_layout(Layout())))
        row.addWidget(button("取消", lambda: self.finish_edit(False)))
        row.addWidget(button("完成", lambda: self.finish_edit(True), style="primary"))
        self.shelf.hide()
        self.work.layout().insertWidget(0, self.shelf)
        self.grips = {}
        for key, panel in {**self.panels, "preview": self.middle}.items():
            strip, bar = box(True, 0, 0, "bar")
            grip = Grip(self, key)
            bar.addWidget(grip, 1)
            if key in POS:
                bar.addWidget(button("", lambda k=key: self.toggle_panel(k), "close", "隐藏此区域"))
            strip.setFixedHeight(34)
            strip.hide()
            panel.layout().insertWidget(0, strip)
            self.grips[key] = strip
        self.drop_hint = label("", 16, BLUE, True)
        self.drop_hint.setParent(self.work)
        self.drop_hint.setAlignment(CENTER)
        self.drop_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.drop_hint.setStyleSheet(
            "background:rgba(227,234,255,222);border:2px dashed #4059ee;color:#243ebe;border-radius:8px"
        )
        self.drop_hint.hide()
        for splitter in [self.split, self.outer_split]:
            splitter.setChildrenCollapsible(False)
            splitter.setHandleWidth(4)
            splitter.splitterMoved.connect(self.store_widths)
        self.idle = QTimer(self)
        self.idle.setInterval(160)
        self.idle.timeout.connect(self.watch_pointer)
        self.last_mouse = None
        self.still = 0
        self.reflow = QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(self.finish_reflow)

    def load_workspace(self):
        scope = "local" if self.lib.local else "phone" if self.lib.source else "demo"
        if self.scope != scope:
            self.scope = scope
            spec = self.book.current(scope)
            self.before_full = Layout() if spec.immersive else None
        else:
            spec = self.spec
        self.apply_layout(spec, False)

    def leave_workspace(self):
        if self.editing:
            self.finish_edit(False)
        self.idle.stop()
        self.reflow.stop()
        self.set_full(False)
        self.scope = None

    def set_full(self, enabled):
        if enabled == self.full_active:
            return
        self.full_active = enabled
        if enabled:
            self.before_state = self.windowState()
            self.showFullScreen()
        else:
            self.setWindowState(self.before_state)
            self.show()

    def apply_layout(self, spec, remember=True):
        if self.busy:
            return
        if remember and spec.immersive and not self.spec.immersive:
            self.before_full = self.spec if self.scope else Layout()
        self.changing = True
        self.spec = spec
        self.focused = False
        self.search.clearFocus()
        self.set_full(spec.immersive and not self.editing)
        self.header.setVisible(not self.editing and not self.full_active)
        self.shelf.setVisible(self.editing)
        self.update_footer()
        self.top_line.setVisible(not self.full_active)
        self.bottom_line.setVisible(not self.full_active and not self.editing)
        for g in self.grips.values():
            g.setVisible(self.editing)
        self.drop_hint.hide()
        # Keep the video widget in the same parent. Only the two rails can move.
        mixed = axis(spec.albums) != axis(spec.media) and spec.show_albums and spec.show_media
        outside = spec.outer if mixed else None
        inner = "media" if outside == "albums" or (not mixed and not spec.show_albums) else "albums"
        self.split.setOrientation(axis(getattr(spec, inner)))
        self.outer_split.setOrientation(axis(getattr(spec, outside)) if mixed else H)
        for key, widget in self.panels.items():
            edge = getattr(spec, key)
            visible = getattr(spec, "show_" + key)
            splitter = self.outer_split if key == outside else self.split
            if visible:
                splitter.insertWidget(0 if edge in ("left", "top") else splitter.count(), widget)
            else:
                widget.hide()
                widget.setParent(self.work)
            widget.setVisible(visible)
        for splitter in [self.split, self.outer_split]:
            for i in range(1, splitter.count()):
                handle = splitter.handle(i)
                handle.setEnabled(not spec.locked)
                handle.setToolTip("布局已锁定" if spec.locked else "拖动调整区域大小")
        for key, panel in self.panels.items():
            horizontal = axis(getattr(spec, key)) == V
            panel.setMinimumSize(
                0 if horizontal else (174 if key == "albums" else 158),
                (80 if self.editing or self.full_active else 104) if horizontal else 0,
            )
            if key == "albums":
                self.album_controls(horizontal)
                self.alist.arrange(spec, horizontal)
            else:
                self.rail.arrange(spec, horizontal)
        self.photo.fit = spec.fit
        self.photo.setStyleSheet("background:" + BACKGROUNDS[spec.background])
        self.photo.update()
        self.name.setVisible(spec.info != "off")
        self.middle.layout().insertWidget(1 if spec.info != "bottom" else -1, self.preview_bar)
        self.layout_btn.setToolTip("布局 · " + self.layout_name())
        self.changing = False
        self.set_chrome(True)
        self.still = 0
        if self.full_active or spec.auto_hide:
            self.idle.start()
        else:
            self.idle.stop()
        self.layout_widths()
        self.reflow.start(0)
        if remember and not self.editing:
            self.book.save(self.scope, spec)

    def album_controls(self, horizontal):
        # In a bottom or top dock the actions share a row with the search box.
        if horizontal:
            for child in [self.search_box, self.manage_btn, self.back_btn]:
                self.album_head.layout().addWidget(child)
        else:
            self.left.layout().insertWidget(2, self.search_box)
            self.left.layout().addWidget(self.manage_btn)
            self.left.layout().addWidget(self.back_btn)
        normal = not self.editing and not self.full_active
        self.album_line.setVisible(normal and not horizontal)
        self.manage_btn.setVisible(normal and not self.browsing and not self.source_albums)
        self.back_btn.setVisible(normal and bool(self.browsing or self.source_albums))
        if axis(self.spec.media) == V:
            self.rail_head.layout().insertWidget(1, self.batch_bar, 1)
        else:
            self.right.layout().insertWidget(2, self.batch_bar)
        self.rail_head.setVisible(not self.editing)
        self.batch_bar.setVisible(not self.editing and self.rail.multi)
        self.rail.setEnabled(not self.editing)
        self.alist.setEnabled(not self.editing)
        self.left.layout().setContentsMargins(0, 4 if horizontal else 12, 0, 4 if horizontal else 10)
        self.album_head.setVisible(normal)
        self.search_box.setVisible(normal)
        self.right.layout().setContentsMargins(0, 4 if axis(self.spec.media) == V else 12, 0, 0)

    def layout_name(self):
        for name in self.book.names():
            if self.spec == self.book.get(name):
                return name
        return "自定义"

    def finish_reflow(self):
        if not self.lib:
            return
        self.layout_widths()
        self.set_chrome(self.chrome_visible)
        for view in (self.alist, self.rail):
            view.doItemsLayout()
        if self.rail.isVisible() and self.rail.currentIndex().isValid():
            self.rail.scrollTo(self.rail.currentIndex())

    def layout_widths(self):
        if self.changing or not self.scope or self.focused:
            return
        spec = self.spec
        for splitter in [self.outer_split, self.split]:
            if splitter.count() < 2:
                continue
            horiz = splitter.orientation() == H
            total = (splitter.width() if horiz else splitter.height()) - (
                splitter.count() - 1
            ) * splitter.handleWidth()
            # The outer splitter may still have the previous geometry on a window resize.
            if horiz and (splitter == self.outer_split or self.outer_split.count() == 1):
                total = self.width() - (splitter.count() - 1) * splitter.handleWidth()
            sizes = [0] * splitter.count()
            mins = [0] * splitter.count()
            center = splitter.indexOf(self.middle) if splitter == self.split else splitter.indexOf(self.split)
            for key, panel in self.panels.items():
                i = splitter.indexOf(panel)
                if i < 0 or panel.isHidden():
                    continue
                album = key == "albums"
                if horiz:
                    mins[i] = 174 if album else 158
                    ideal = min(296, int(total * 0.194)) if album else min(272, int(total * 0.178))
                    if not album and (
                        spec.columns != 1 or spec.album_style == "grid" and spec.outer == "media"
                    ):
                        ideal = min(
                            int(total * 0.35),
                            max(
                                255,
                                (spec.columns or 3) * (spec.thumb + 2 * spec.gap) + 10,
                            ),
                        )
                    if not spec.adaptive:
                        ideal = 240 if album else (380 if spec.columns != 1 else 220)
                    wanted = (spec.aw if album else spec.mw) or ideal
                else:
                    mins[i] = 80 if self.editing else (68 if self.full_active else 104 if album else 108)
                    if not album and (spec.filename or spec.date or spec.filesize):
                        mins[i] += 24
                    ideal = 80 if self.full_active else 148 if album else 184
                    if spec.adaptive and not self.full_active:
                        ideal = min(ideal, max(114, int(total * 0.27)))
                    wanted = (spec.ah if album else spec.mh) or ideal
                sizes[i] = max(mins[i], wanted)
            minimum = 384 if horiz else 165
            spare = max(0, total - minimum - sum(mins))
            excess = sum(sizes) - sum(mins)
            if excess > spare:
                sizes = [m + int((n - m) * spare / excess) for n, m in zip(sizes, mins)]
            sizes[center] = max(1, total - sum(sizes))
            splitter.setSizes(sizes)

    def store_widths(self):
        if self.changing or self.focused or not self.scope or self.spec.locked:
            return
        changes = {}
        for key, panel in self.panels.items():
            sp = panel.parentWidget()
            if not isinstance(sp, QSplitter) or panel.isHidden():
                continue
            size = sp.sizes()[sp.indexOf(panel)]
            changes[key[0] + ("w" if sp.orientation() == H else "h")] = size
        self.spec = replace(self.spec, **changes)
        if not self.editing:
            if self.spec.albums == "left" and self.spec.media == "right":
                self.opts.left, self.opts.right = self.spec.aw, self.spec.mw
                self.save_audio.start(250)
            self.book.save(self.scope, self.spec)

    def update_footer(self):
        # Keep the stop button and sync status accessible even while fullscreen.
        self.foot.setVisible(self.busy or bool(self.moves) or not (self.full_active or self.editing))

    def set_chrome(self, visible):
        self.chrome_visible = visible
        show = not self.editing and (not self.full_active or visible)
        self.batch_hint.setVisible(self.rail.multi and not self.rail.isVisible() and not self.editing)
        self.preview_bar.setVisible(
            show or (self.rail.multi and not self.rail.isVisible() and not self.editing)
        )
        self.nav.setVisible(self.spec.navigation and show and self.middle.height() >= 206)
        self.full_exit.setVisible(self.full_active)
        self.transport.setVisible(
            bool(
                not self.editing
                and self.key
                and self.lib
                and self.lib.items[self.key].video
                and (visible or not (self.spec.auto_hide or self.full_active))
            )
        )
        if self.full_active:
            self.left.setVisible(visible)
            self.layout_widths()

    def watch_pointer(self):
        pos = QCursor.pos()
        if pos != self.last_mouse or QApplication.mouseButtons() or QApplication.activePopupWidget():
            self.last_mouse = pos
            self.still = 0
            if not self.chrome_visible:
                self.set_chrome(True)
        else:
            self.still += 1
            if self.still == 14 and self.chrome_visible:
                self.set_chrome(False)

    def toggle_panel(self, key):
        self.apply_layout(replace(self.spec, **{"show_" + key: not getattr(self.spec, "show_" + key)}))

    def position_menu(self, key):
        menu = QMenu(self)
        for edge, name in EDGES.items():
            action = menu.addAction("停靠到" + name)
            action.setCheckable(True)
            action.setChecked(getattr(self.spec, key) == edge and getattr(self.spec, "show_" + key))
            action.triggered.connect(lambda _, e=edge: self.apply_layout(self.spec.dock(key, e)))
        menu.addSeparator()
        if axis(self.spec.albums) != axis(self.spec.media):
            action = menu.addAction("铺满所在边")
            action.setCheckable(True)
            action.setChecked(self.spec.outer == key)
            action.triggered.connect(
                lambda checked: self.apply_layout(
                    replace(
                        self.spec,
                        outer=key if checked else ("albums" if key == "media" else "media"),
                    )
                )
            )
        menu.addAction(
            "隐藏" if getattr(self.spec, "show_" + key) else "显示",
            lambda: self.toggle_panel(key),
        )
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def drag_to(self, key, point, release=False):
        if not self.editing:
            return
        area = self.outer_split
        pos = area.mapFromGlobal(point)
        if not area.rect().contains(pos):
            self.drop_hint.hide()
            return
        w, h = area.width(), area.height()
        x, y = pos.x() / w, pos.y() / h
        distances = {"left": x, "right": 1 - x, "top": y, "bottom": 1 - y}
        edge = min(distances, key=distances.get)
        proposal = self.spec.dock(key, edge)
        if distances[edge] > 0.3 or proposal == self.spec:
            self.drop_hint.hide()
            return
        if release:
            self.apply_layout(proposal)
            return
        target = {
            "left": QRect(0, 0, w // 4, h),
            "right": QRect(3 * w // 4, 0, w // 4, h),
            "top": QRect(0, 0, w, h // 4),
            "bottom": QRect(0, 3 * h // 4, w, h // 4),
        }[edge]
        target.translate(area.mapTo(self.work, QPoint()))
        self.drop_hint.setGeometry(target)
        self.drop_hint.setText(POS.get(key, "预览") + "  ·  " + EDGES[edge])
        self.drop_hint.raise_()
        self.drop_hint.show()

    def edit_layout(self):
        if self.busy or self.editing or self.spec.locked:
            return
        self.saved_layout = self.spec
        self.editing = True
        self.apply_layout(self.spec)

    def finish_edit(self, accept):
        if not self.editing:
            return
        self.editing = False
        self.apply_layout(self.spec if accept else self.saved_layout)

    def immersive(self):
        if self.editing or self.busy:
            return
        if self.full_active:
            self.apply_layout(self.before_full or Layout())
        else:
            self.apply_layout(PRESETS["沉浸分类"])

    def layout_menu(self):
        if self.busy or self.editing or self.full_active:
            return
        menu = QMenu(self)
        for name, spec in PRESETS.items():
            action = menu.addAction(layout_icon(spec), name + ("    ✓" if spec == self.spec else ""))
            action.triggered.connect(lambda _, s=spec: self.apply_layout(s))
        if self.book.custom:
            sub = menu.addMenu("我的布局")
            for name, spec in self.book.custom.items():
                sub.addAction(
                    layout_icon(spec),
                    name.replace("&", "&&"),
                    lambda checked=False, s=spec: self.apply_layout(s),
                )
        menu.addSeparator()
        menu.addAction("编辑布局…", self.edit_layout).setEnabled(not self.spec.locked)
        menu.addAction("区域显示设置…", lambda: Appearance(self).exec())
        for key, name in POS.items():
            a = menu.addAction("显示" + name)
            a.setCheckable(True)
            a.setChecked(getattr(self.spec, "show_" + key))
            a.setEnabled(not self.spec.locked)
            a.triggered.connect(lambda _, k=key: self.toggle_panel(k))
        lock = menu.addAction("锁定布局")
        lock.setCheckable(True)
        lock.setChecked(self.spec.locked)
        lock.triggered.connect(lambda state: self.apply_layout(replace(self.spec, locked=state)))
        menu.addSeparator()
        menu.addAction("保存为新布局…", lambda: save_as(self, self.spec))
        menu.addAction("管理布局…", lambda: LayoutManager(self).exec())
        menu.addAction("恢复经典三栏", lambda: self.apply_layout(Layout()))
        menu.exec(self.layout_btn.mapToGlobal(self.layout_btn.rect().bottomLeft()))
        menu.deleteLater()
