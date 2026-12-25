"""Interactions for the three-panel desktop organizer."""

from uuid import uuid4

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QLabel, QMenu, QMessageBox

from .options import Options
from .widgets import icon


class DesktopActions:
    def settings(self):
        if self.busy:
            return
        dialog = Options(self)
        if dialog.exec():
            self.apply_playback()
            self.layout_widths()
            if not self.opts.preload:
                self.wanted = {self.key}
        dialog.deleteLater()

    def apply_playback(self):
        self.player.setLoops(QMediaPlayer.Loops.Infinite if self.opts.loop else 1)
        self.player.setPlaybackRate(self.opts.rate)
        self.speed.setText(f"{self.opts.rate:g}×")
        self.volume.blockSignals(True)
        self.volume.setValue(self.opts.volume)
        self.volume.blockSignals(False)
        self.audio.setVolume(self.opts.volume / 100)
        self.audio.setMuted(self.opts.muted)
        self.show_volume()

    def show_volume(self):
        silent = self.audio.isMuted() or not self.volume.value()
        self.mute.setIcon(icon("mute" if silent else "sound", "#fff"))
        self.volume.setToolTip(f"音量 {self.volume.value()}%")
        self.mute.setToolTip("恢复声音" if silent else "静音")

    def volume_changed(self, v):
        self.audio.setVolume(v / 100)
        self.audio.setMuted(False)
        self.opts.volume, self.opts.muted = v, False
        self.show_volume()
        self.save_audio.start(250)

    def toggle_sound(self):
        if not self.opts.volume:
            self.volume.setValue(50)
            return
        self.opts.muted = not self.audio.isMuted()
        self.audio.setMuted(self.opts.muted)
        self.show_volume()
        self.opts.save()

    def rate(self):
        rates = [1.0, 1.5, 2.0, 0.5]
        self.opts.rate = rates[(rates.index(self.opts.rate) + 1) % len(rates)]
        self.speed.setText(f"{self.opts.rate:g}×")
        self.player.setPlaybackRate(self.opts.rate)
        self.opts.save()

    def layout_widths(self):
        if self.focused:
            return
        w = self.width() - 2 * self.split.handleWidth()
        left = self.opts.left or min(296, max(174, int(w * 0.194)))
        right = self.opts.right or min(272, max(158, int(w * 0.178)))
        if w - left - right < 384:
            # Restore both preferred widths when the window is enlarged.
            available = max(0, w - 384 - 174 - 158)
            ratio = max(0, left - 174) / max(1, left + right - 174 - 158)
            left = 174 + int(ratio * available)
            right = 158 + available - int(ratio * available)
        self.split.setSizes([left, max(384, w - left - right), right])

    def store_widths(self):
        if not self.focused:
            self.opts.left, _, self.opts.right = self.split.sizes()
            self.save_audio.start(250)

    def album_menu(self, path, pos):
        if self.busy or not self.lib:
            return
        lib = self.lib
        menu = QMenu(self)
        see = menu.addAction(icon("folder"), "查看图集内容")
        pinned = path in self.lib.pinned
        pin = menu.addAction(icon("pin"), "取消置顶" if pinned else "置顶图集")
        choice = menu.exec(pos)
        menu.deleteLater()
        if self.lib is not lib or path not in lib.albums or self.busy:
            return
        if choice == see:
            self.browse(path)
        elif choice == pin:
            self.lib.pin(path)
            self.ordered(path)

    def reorder(self, path, target, below):
        if not self.lib or self.busy:
            return
        self.lib.reorder(path, target, below)
        self.ordered(path)

    def ordered(self, path):
        self.albums()
        self.save()
        for i, row in enumerate(self.alist.rows.values):
            if row[0] == path:
                self.alist.scrollTo(self.alist.rows.index(i))
                break
        self.note("图集顺序已调整，数字快捷键按当前顺序分配")

    def browse(self, path=None):
        if self.busy or not self.lib:
            return
        if path and not self.browsing:
            self.resume = self.key, self.mode, self.desc
        self.browsing = path
        if path:
            self.mode = 0
            self.rebuild()
            self.note("只读浏览  ·  " + path + "     按 Esc 返回待分类")
        else:
            key, self.mode, self.desc = self.resume
            self.rebuild(key)
            self.note("已返回待分类列表")

    def selection_ui(self):
        on = self.rail.multi
        self.multi_btn.setText("取消" if on else "多选")
        self.multi_btn.setChecked(on)
        self.batch_bar.setVisible(on)
        self.selection_count.setText(f"已选 {len(self.rail.marked):,}")
        self.pick_all.setText("清空" if self.queue and len(self.rail.marked) == len(self.queue) else "全选")
        self.rail.viewport().update()
        if on:
            self.note("勾选右侧素材，再点击左侧图集批量移动。按 Esc 取消多选。")
        elif not self.browsing and not self.blocked:
            self.note("右键查看图集，拖动调整顺序，单击图集移动当前素材")

    def multi(self, enabled):
        self.rail.multi = bool(enabled and not self.browsing)
        self.rail.marked.clear()
        self.anchor = self.pos if self.queue else 0
        self.selection_ui()

    def all_items(self):
        if not self.queue or self.browsing:
            return
        self.rail.multi = True
        self.rail.marked = (
            set() if len(self.rail.marked) == len(self.queue) else {m.key for m in self.queue}
        )
        self.selection_ui()

    def pick(self, row, mods):
        if self.busy:
            return
        key = self.queue[row].key
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        control = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if not self.browsing and (shift or control or self.rail.multi):
            if not self.rail.multi:
                self.multi(True)
                if control and self.key != key:
                    self.rail.marked.add(self.key)
            if shift:
                a, b = sorted((self.anchor, row))
                block = {m.key for m in self.queue[a : b + 1]}
                self.rail.marked = self.rail.marked | block if control else block
            else:
                self.rail.marked.symmetric_difference_update({key})
                self.anchor = row
            self.selection_ui()
        self.select(key)

    def escape(self):
        if self.focused:
            self.focus()
        elif self.rail.multi:
            self.multi(False)
        elif self.browsing:
            self.browse()

    def animate_move(self, path, moved):
        if not self.opts.animation or self.focused:
            return
        row = next((i for i, a in enumerate(self.alist.rows.values) if a[0] == path), None)
        if row is None:
            return
        rect = self.alist.visualRect(self.alist.rows.index(row))
        if not self.alist.viewport().rect().intersects(rect):
            return
        thumb = self.cache.get((moved.key, True)) or self.cache.get((moved.key, False))
        card = QLabel(self.work)
        card.setObjectName("movingThumbnail")
        card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        card.setStyleSheet("border:2px solid white; background:#4059ee; border-radius:5px;")
        card.setScaledContents(True)
        if thumb:
            side = min(thumb.width(), thumb.height())
            square = thumb.copy((thumb.width() - side) // 2, (thumb.height() - side) // 2, side, side)
            card.setPixmap(
                QPixmap.fromImage(
                    square.scaled(
                        200,
                        200,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            )
        else:
            card.setPixmap(icon("video" if moved.video else "image", "#ffffff").pixmap(48, 48))
        start = self.stage.mapTo(self.work, self.stage.rect().center())
        end = self.alist.viewport().mapTo(self.work, QPoint(39, rect.center().y()))
        anim = QPropertyAnimation(card, b"geometry", card)
        anim.setStartValue(QRect(start - QPoint(48, 48), QSize(96, 96)))
        anim.setEndValue(QRect(end - QPoint(24, 24), QSize(48, 48)))
        anim.setDuration(220)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(card.deleteLater)
        card.setGeometry(anim.startValue())
        card.show()
        card.raise_()
        anim.start()

    def assign(self, path):
        if not self.lib or self.busy:
            return
        if self.browsing:
            self.browse(path)
            return
        if not self.key or self.blocked:
            return
        if self.rail.multi:
            items = [m for m in self.queue if m.key in self.rail.marked]
            if not items:
                self.note("先在右侧勾选待移动的素材")
                return
            if self.lib.source and (len(items) > 1 or items[0].key != self.key or not self.ready):
                reply = QMessageBox.question(
                    self,
                    "确认批量分类",
                    f"将选中的 {len(items)} 项原文件移到「{path}」？\n其中可能包含尚未预览的素材。遇到异常将停止，已完成的项目可以撤销。",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
        else:
            if not self.ready:
                self.note("当前素材尚未成功预览，请稍候或跳过")
                return
            items = [self.lib.items[self.key]]
        self.transfer([(item, path) for item in items], False)

    def revert(self):
        if not self.lib or self.browsing or self.busy or self.blocked:
            return
        plans = [(after, before.folder) for _, before, after, _ in self.lib.last_action()]
        if plans:
            self.transfer(plans, True)

    def transfer(self, plans, undo):
        self.set_busy(True)
        self.stop_video()
        self.cancelled = False
        self.cancel_btn.setVisible(len(plans) > 1)
        lib = self.lib
        batch = uuid4().hex if len(plans) > 1 and not undo else None
        total = len(plans)
        moved = []
        verb = "撤销" if undo else "移动"
        self.note(f"正在{verb} 0 / {total}")

        def finish(error=None, uncertain=False):
            self.cancel_btn.hide()
            self.set_busy(False)
            self.count = max(0, self.count + (-len(moved) if undo else len(moved)))
            self.blocked = uncertain
            if undo and moved:
                if self.mode and any(m.video != (self.mode == 2) for m in moved):
                    self.mode = 0
                self.rebuild(moved[-1].key)
            elif moved:
                moved_keys = {m.key for m in moved}
                first = next((i for i, m in enumerate(self.queue) if m.key in moved_keys), 0)
                self.rebuild(None, first)
                self.animate_move(plans[0][1], moved[0])
            else:
                self.undo.setEnabled(bool(lib.history) and not self.blocked)
                self.select(self.key)
            if error or self.cancelled and len(moved) < total:
                result = f"已{verb} {len(moved)} / {total} 项，剩余操作已停止"
                self.note(result + ("，请刷新核对" if uncertain else ""))
                if error:
                    self.alert(
                        result + "。\n" + error + ("\n请先刷新并核对手机相册。" if uncertain else "")
                    )
            elif undo:
                self.note(f"已撤销 {total} 项，素材已回到原目录")
            else:
                self.note(f"已将 {total} 项移至「{plans[0][1].rsplit('/', 1)[-1]}」")

        def advance(result, error):
            if error:
                finish(error, bool(lib.source and result is None))
                return
            if result:
                item = plans[len(moved)][0]
                lib.commit(item, result, undo, batch)
                moved.append(result[1])
            if self.cancelled or len(moved) == total:
                finish()
                return
            self.note(f"正在{verb} {len(moved)} / {total}")
            item, folder = plans[len(moved)]
            self.jobs.submit(
                "device", lambda: lib.perform(item, folder, undo, batch, checked=True), advance
            )

        def prepared(_, error):
            if error:
                finish(error)
            else:
                advance(None, None)

        self.jobs.submit("device", lambda: lib.preflight(plans), prepared)

    def cancel_batch(self):
        self.cancelled = True
        self.note("将在当前操作结束后停止")
