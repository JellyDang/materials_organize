"""Source selection, per-library sort order and stable album shortcuts."""

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QVBoxLayout,
)

from .library import ALBUM_KEYS, SORT_FIELDS
from .widgets import INK, SOFT, box, button, label


class Classification:
    def setup_classification(self):
        self.source_albums = frozenset()
        self.include_pending = True
        self.origins = {}
        self.pending_position = None

    def sort_fields(self):
        fields = SORT_FIELDS.copy()
        if self.lib.local:
            fields.pop("taken")
            fields.pop("duration")
        return fields

    def sort_menu(self):
        if not self.lib or self.busy or self.editing:
            return
        menu = QMenu(self)
        lib = self.lib
        fields = self.sort_fields()
        options = {}
        for field, title in fields.items():
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(field == lib.sort_field)
            options[action] = field
        menu.addSeparator()
        for desc, title in [(False, "升序"), (True, "降序")]:
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(desc == self.desc)
            options[action] = desc
        choice = menu.exec(self.sortbtn.mapToGlobal(self.sortbtn.rect().bottomRight()))
        value = options.get(choice)
        menu.deleteLater()
        if self.lib is lib and not self.busy and value is not None:
            if isinstance(value, bool):
                self.sort(lib.sort_field, value)
            else:
                self.sort(value, value not in ("name", "format", "folder"))

    def sort(self, field=None, descending=None):
        if not self.lib or self.busy or self.editing:
            return
        if field is not None:
            if field not in self.sort_fields():
                return
            self.lib.sort_items(field)
        self.desc = not self.desc if descending is None else descending
        if self.browsing:
            self.resume = self.resume[0], self.resume[1], self.desc
        self.rebuild()
        self.save()

    def set_sources(self, albums=(), include_pending=False):
        lib = self.lib
        if not lib or self.busy or self.moves or self.editing or self.blocked:
            return
        albums = frozenset(albums)
        if not albums.issubset(lib.albums):
            return
        key = None
        if self.browsing:
            if self.browsing in albums:
                key = self.key
            previous, self.mode, self.desc = self.resume
            self.browsing = None
        else:
            previous = self.key
        if albums:
            if not self.source_albums:
                self.pending_position = previous, self.mode
            self.mode = 0
        elif self.pending_position is not None:
            key, self.mode = self.pending_position
            self.pending_position = None
        else:
            key = previous
        self.source_albums = albums
        self.include_pending = include_pending or not albums
        # Snapshot the chosen files, so moving A → B completes an item even if B is also selected.
        self.origins = {m.key: m.folder for m in lib.items.values() if m.folder in albums} if albums else {}
        self.rebuild(key)
        self.note("重新分类中，选择其他图集移动原件。按 Esc 返回待分类。" if albums else "已返回待分类列表")

    def choose_sources(self):
        lib = self.lib
        if not lib or self.busy or self.moves or self.editing:
            return
        if self.blocked:
            self.note("请先刷新并核对文件位置")
            return
        if self.browsing:
            self.set_sources([self.browsing])
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("选择待分类来源")
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addWidget(label("选择待分类来源", 18, INK, True))
        tip = label(
            "勾选一个或多个图集重新分类。选择来源不会移动文件，点击目标图集后才会移动原件。",
            13,
            SOFT,
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        pending = QCheckBox("包含未归入图集的素材")
        pending.setChecked(self.include_pending if self.source_albums else False)
        layout.addWidget(pending)
        search = QLineEdit()
        search.setPlaceholderText("搜索来源图集")
        layout.addWidget(search)
        listing = QListWidget()
        options = {}
        for path in lib.albums:
            row = QListWidgetItem(f"{path}    ·    {len(self.groups[path]):,} 项", listing)
            row.setToolTip(path)
            row.setCheckState(
                Qt.CheckState.Checked if path in self.source_albums else Qt.CheckState.Unchecked
            )
            options[path] = row
        layout.addWidget(listing)

        def filter_paths(value):
            for path, row in options.items():
                row.setHidden(value.casefold() not in path.casefold())

        search.textChanged.connect(filter_paths)
        bar, buttons = box()
        reset = button("恢复默认", lambda: dialog.done(2), style="link")
        buttons.addWidget(reset)
        buttons.addStretch()
        buttons.addWidget(button("取消", dialog.reject))
        apply = button("确定", dialog.accept, style="primary")
        buttons.addWidget(apply)
        layout.addWidget(bar)

        def selected():
            return [path for path, row in options.items() if row.checkState() == Qt.CheckState.Checked]

        def update():
            count = len(selected())
            apply.setEnabled(bool(count or pending.isChecked()))
            apply.setText(f"重新分类 · {count} 个图集" if count else "仅待分类")

        listing.itemChanged.connect(update)
        pending.toggled.connect(update)
        update()
        dialog.resize(450, min(510, self.height() - 48))
        result = dialog.exec()
        if result and lib is self.lib:
            self.set_sources(selected() if result == 1 else [], pending.isChecked())
        dialog.deleteLater()

    def update_source_title(self):
        self.rail_title.setText(
            "重分类" if self.browsing else "重分类 ▾" if self.source_albums else "待分类 ▾"
        )
        if self.browsing:
            hint = "正在只读浏览，点击重新分类此图集"
        elif self.source_albums:
            hint = "更换本轮来源\n" + "\n".join(sorted(self.source_albums))
            if self.include_pending:
                hint += "\n含未分类素材"
        else:
            hint = "选择待分类来源，可对一个或多个图集重新分类"
        self.rail_title.setToolTip(hint)
        self.rail_title.setAccessibleName(hint)
        self.back_btn.setText("结束浏览" if self.browsing else "返回待分类")
        self.back_btn.setVisible(bool(self.browsing or self.source_albums) and not self.full_active)
        self.manage_btn.setVisible(not self.browsing and not self.source_albums and not self.full_active)

    def bind_key(self, path):
        lib = self.lib
        dialog = QDialog(self)
        dialog.setWindowTitle("图集快捷键")
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 18)
        title = label(path, 16, INK, True)
        title.setWordWrap(True)
        layout.addWidget(title)
        tip = label(
            "固定按键跟随此图集，置顶、搜索或拖动排序不会改变它。F 和 S 留给预览和跳过。",
            13,
            SOFT,
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        combo = QComboBox()
        combo.setAccessibleName("选择图集快捷键")
        combo.addItem("自动分配数字键", None)
        combo.addItem("不使用快捷键", "")
        current = lib.album_keys()
        owners = {key: p for p, key in current.items() if key and p != path}
        for key in ALBUM_KEYS:
            other = owners.get(key)
            fixed = other in lib.bindings
            suffix = ("已固定" if fixed else "自动分配") + " · " + other if other else ""
            combo.addItem(f"{key}    {suffix}", key)
            if fixed:
                combo.model().item(combo.count() - 1).setEnabled(False)
        if path in lib.bindings:
            combo.setCurrentIndex(combo.findData(lib.bindings[path]))
        layout.addWidget(combo)
        info = label("占用自动数字键后，其余图集会自动顺延。", 12, SOFT)
        layout.addWidget(info)
        bar, buttons = box()
        buttons.addStretch()
        buttons.addWidget(button("取消", dialog.reject))
        buttons.addWidget(button("保存", dialog.accept, style="primary"))
        layout.addWidget(bar)
        dialog.resize(420, 200)
        if dialog.exec() and lib is self.lib and path in lib.albums:
            lib.bind(path, combo.currentData())
            self.save()
            self.albums()
            self.note("图集快捷键已更新 · " + (lib.album_keys()[path] or "无快捷键"))
        dialog.deleteLater()

    def activate_album(self, key):
        if self.lib and not self.search.hasFocus():
            path = self.by_key.get(key)
            if path:
                self.assign(path)

    def init_media_drag(self):
        self.drag_origin = None
        self.drag_point = None
        self.drag_badge = label("", 13, "#fff", True)
        self.drag_badge.setParent(self)
        self.drag_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.drag_badge.setStyleSheet(
            "background:#4059ee;color:white;font-weight:600;padding:7px 12px;border-radius:8px"
        )
        self.drag_badge.hide()
        self.scroll_drag = QTimer(self)
        self.scroll_drag.setInterval(55)
        self.scroll_drag.timeout.connect(self.scroll_album_drag)
        for view in (self.rail.viewport(), self.photo, self.video):
            view.installEventFilter(self)

    def cancel_drag(self):
        self.drag_origin = None
        self.drag_point = None
        self.scroll_drag.stop()
        self.drag_badge.hide()
        self.alist.drop_target = None
        self.alist.viewport().update()

    def scroll_album_drag(self):
        if not self.drag_point or not self.drag_origin:
            return
        view = self.alist.viewport()
        pos = view.mapFromGlobal(self.drag_point)
        if not view.rect().contains(pos):
            return
        x, limit, scroll = (
            (pos.x(), view.width(), self.alist.horizontalScrollBar())
            if self.alist.strip
            else (pos.y(), view.height(), self.alist.verticalScrollBar())
        )
        if x < 23 or x > limit - 23:
            scroll.setValue(scroll.value() + (-16 if x < 23 else 16))
            self.drag_target(self.drag_point)

    def drag_target(self, point):
        view = self.alist.viewport()
        pos = view.mapFromGlobal(point)
        idx = self.alist.indexAt(pos)
        path = None
        if view.isVisible() and view.rect().contains(pos) and idx.isValid():
            path = self.alist.rows.values[idx.row()][0]
        _, _, _, _, folders, count = self.drag_origin
        invalid = path in folders
        self.alist.drop_target = None if invalid else path
        self.alist.viewport().update()
        text = "请选择其他图集" if invalid else "移至 " + path if path else "拖到目标图集"
        text = f"{count} 项  ·  " + self.drag_badge.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideMiddle, 235
        )
        self.drag_badge.setText(text)
        self.drag_badge.adjustSize()
        cursor = self.mapFromGlobal(point)
        self.drag_badge.move(
            max(0, min(cursor.x() + 12, self.width() - self.drag_badge.width())),
            max(0, cursor.y() - 42),
        )
        self.drag_badge.show()
        self.drag_badge.raise_()
        return self.alist.drop_target

    def wait_for_drop_preview(self, item, target):
        # A fast drop on an uncached thumbnail can beat the decoder. Keep the
        # destination explicit and cancelable, never move the previous preview.
        dialog = QDialog(self)
        dialog.setWindowTitle("等待预览")
        body = QVBoxLayout(dialog)
        info = label(f"正在加载「{item.name}」的预览。成功后移至「{target}」。", 13, INK)
        info.setWordWrap(True)
        body.addWidget(info)
        body.addWidget(button("取消移动", dialog.reject))
        dialog.resize(360, 125)
        session, queue = self.session, self.queue

        def check():
            if (
                self.session != session
                or self.queue is not queue
                or self.key != item.key
                or self.busy
                or self.blocked
                or self.rail.multi
                or self.browsing
            ):
                dialog.reject()
            elif self.ready:
                dialog.accept()

        poll = QTimer(dialog)
        poll.timeout.connect(check)
        poll.start(40)
        timeout = QTimer(dialog)
        timeout.setSingleShot(True)
        timeout.timeout.connect(dialog.reject)
        timeout.start(3000)
        accepted = dialog.exec()
        poll.stop()
        timeout.stop()
        dialog.deleteLater()
        if not accepted:
            self.note("未移动文件。可等待预览成功后重新拖动。")
        return accepted

    def media_event(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            self.cancel_drag()
            if (
                event.button() != Qt.MouseButton.LeftButton
                or self.busy
                or self.blocked
                or self.editing
                or self.browsing
                or not self.lib
                or not self.key
                or not self.alist.isVisible()
            ):
                return False
            if obj is self.rail.viewport():
                idx = self.rail.indexAt(event.position().toPoint())
                if not idx.isValid() or event.modifiers() != Qt.KeyboardModifier.NoModifier:
                    return False
                item = self.queue[idx.row()]
            else:
                if obj is self.photo and (self.photo.factor > 1 or self.photo.fit != "fit"):
                    return False
                item = self.lib.items[self.key]
            if self.rail.multi:
                if item.key not in self.rail.marked:
                    return False
                folders = {self.lib.items[k].folder for k in self.rail.marked}
                count = len(self.rail.marked)
            else:
                folders, count = {item.folder}, 1
            self.drag_origin = (
                obj,
                event.globalPosition().toPoint(),
                item,
                self.queue,
                folders,
                count,
            )
        if self.drag_origin is None or obj is not self.drag_origin[0]:
            return False
        if kind in (
            QEvent.Type.Hide,
            QEvent.Type.UngrabMouse,
            QEvent.Type.WindowDeactivate,
        ):
            self.cancel_drag()
            return False
        if kind not in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
            return False
        _, start, item, queue, _, _ = self.drag_origin
        point = event.globalPosition().toPoint()
        if (
            self.busy
            or self.blocked
            or self.editing
            or self.browsing
            or self.queue is not queue
            or self.lib.items.get(item.key) != item
        ):
            self.cancel_drag()
            return False
        if kind == QEvent.Type.MouseMove:
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self.cancel_drag()
                return False
            if self.drag_point is None:
                if (point - start).manhattanLength() < QApplication.startDragDistance():
                    return False
                self.rail.pressed_at = None
                if not self.rail.multi and self.key != item.key:
                    self.select(item.key)
                if self.drag_origin is None:
                    return True
                self.scroll_drag.start()
            self.drag_point = point
            self.drag_target(point)
            return True
        dragged = self.drag_point is not None
        target = self.drag_target(point) if dragged else None
        self.cancel_drag()
        if (
            target
            and event.button() == Qt.MouseButton.LeftButton
            and (self.rail.multi or self.key == item.key)
            and (self.rail.multi or self.ready or self.wait_for_drop_preview(item, target))
        ):
            self.assign(target)
        return dragged
