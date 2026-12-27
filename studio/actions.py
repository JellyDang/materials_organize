"""Interactions for the three-panel desktop organizer."""

from bisect import bisect_left, insort_right
from dataclasses import replace
from uuid import uuid4

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QLabel, QMenu, QMessageBox

from .about import AboutDialog
from .options import Options
from .widgets import icon


class DesktopActions:
    def about(self, parent=None):
        dialog = AboutDialog(parent or self)
        check_updates = dialog.exec() == dialog.DialogCode.Accepted
        dialog.deleteLater()
        if check_updates:
            self.updater.show_updates()

    def settings(self):
        if self.busy:
            return
        dialog = Options(self)
        if dialog.exec():
            self.apply_playback()
            if dialog.reset_widths and self.scope:
                self.apply_layout(replace(self.spec, aw=0, mw=0, ah=0, mh=0))
            else:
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

    def album_menu(self, path, pos):
        if self.editing or self.busy or not self.lib:
            return
        if self.moves:
            self.note("同步完成后可查看图集内容")
            return
        lib = self.lib
        menu = QMenu(self)
        see = menu.addAction(icon("folder"), "查看图集内容")
        pinned = path in self.lib.pinned
        pin = menu.addAction(icon("pin"), "取消置顶" if pinned else "置顶图集")
        cover = menu.addAction("将当前素材设为封面")
        cover.setEnabled(self.browsing == path and bool(self.key))
        auto = menu.addAction("恢复自动封面")
        auto.setEnabled(path in lib.covers)
        menu.addSeparator()
        reclassify = menu.addAction(icon("reload"), "重新分类此图集")
        bind = menu.addAction("设置图集快捷键…")
        choice = menu.exec(pos)
        menu.deleteLater()
        if self.lib is not lib or path not in lib.albums or self.busy:
            return
        if choice == see:
            self.browse(path)
        elif choice == reclassify:
            self.set_sources([path])
        elif choice == bind:
            self.bind_key(path)
        elif choice in (cover, auto):
            if choice == cover:
                lib.covers[path] = self.key
            else:
                lib.covers.pop(path, None)
            self.albums()
            self.save()
            self.note("已更新图集封面，仅在此电脑生效")
        elif choice == pin:
            self.lib.pin(path)
            self.ordered(path)

    def reorder(self, path, target, below):
        if not self.lib or self.busy or self.moves:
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
        self.note("图集顺序已调整，已固定的快捷键保持不变")

    def browse(self, path=None):
        if self.busy or self.moves or not self.lib:
            return
        if not path and not self.browsing:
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
            self.note("已返回重新分类列表" if self.source_albums else "已返回待分类列表")

    def selection_ui(self):
        on = self.rail.multi
        self.multi_btn.setText("取消" if on else "多选")
        self.multi_btn.setChecked(on)
        self.batch_bar.setVisible(on and not self.editing)
        self.batch_hint.setVisible(on and not self.rail.isVisible() and not self.editing)
        self.batch_hint.setText(f"已选 {len(self.rail.marked):,} 项")
        self.selection_count.setText(f"已选 {len(self.rail.marked):,}")
        self.pick_all.setText("清空" if self.queue and len(self.rail.marked) == len(self.queue) else "全选")
        self.rail.viewport().update()
        if self.moves:
            self.note("正在移动文件，可继续单条分类")
        elif on:
            self.note("勾选待分类素材，再点击图集批量移动。按 Esc 取消多选。")
        elif not self.browsing and not self.blocked:
            self.note(
                "重新分类中 · 按 Esc 返回待分类"
                if self.source_albums
                else "将素材拖到图集，或单击图集移动当前素材"
            )

    def multi(self, enabled):
        self.rail.multi = bool(enabled and not self.browsing and not self.moves)
        self.rail.marked.clear()
        self.anchor = self.pos if self.queue else 0
        self.selection_ui()

    def all_items(self):
        if not self.queue or self.browsing or self.moves:
            return
        self.rail.multi = True
        self.rail.marked = set() if len(self.rail.marked) == len(self.queue) else {m.key for m in self.queue}
        self.selection_ui()

    def pick(self, row, mods):
        if self.busy:
            return
        key = self.queue[row].key
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        control = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if self.moves and (shift or control):
            self.note("同步完成后可批量选择")
            return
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
        if self.drag_origin is not None:
            self.rail.pressed_at = None
            self.cancel_drag()
        elif self.editing:
            self.finish_edit(False)
        elif self.full_active:
            self.immersive()
        elif self.focused:
            self.focus()
        elif self.rail.multi:
            self.multi(False)
        elif self.browsing:
            self.browse()
        elif self.source_albums:
            self.set_sources()

    def animate_move(self, path, moved):
        if not self.opts.animation or self.focused or not self.alist.isVisible():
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
        end = self.alist.viewport().mapTo(self.work, rect.center())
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
        if not self.lib or self.busy or self.editing:
            return
        if self.browsing:
            self.browse(path)
            return
        if self.blocked:
            self.note("上次操作结果待核对，请先刷新素材库")
            return
        if not self.key or path not in self.lib.albums:
            return
        if self.rail.multi:
            if self.moves:
                return
            items = [m for m in self.queue if m.key in self.rail.marked]
            if not items:
                self.note("先在待分类区勾选待移动的素材")
                return
            if any(m.folder == path for m in items):
                self.note("所选素材包含目标图集里的文件，请取消勾选这些文件")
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
            if items[0].folder == path:
                self.note("素材已在这个图集中，请选择其他图集")
                return
            if self.lib.source:
                self.enqueue_move(items[0], path)
                return
        self.transfer([(item, path) for item in items], False)

    def empty_message(self):
        if self.browsing:
            return "图集中没有匹配的素材"
        if self.moves:
            return "当前列表已分配，正在移动文件…" if self.lib.local else "当前列表已分配，正在同步手机…"
        return "当前列表已整理完毕"

    def update_progress(self):
        self.update_footer()
        syncing = bool(self.moves)
        for button in (
            self.rail_title,
            self.back_btn,
            self.manage_btn,
            self.refresh_btn,
            self.multi_btn,
            self.home_btn,
        ):
            button.setEnabled(not syncing)
        self.add_album.setEnabled(not self.browsing and not syncing)
        self.undo.setEnabled(
            bool(syncing or self.lib.history) and not (self.blocked or self.browsing or self.undo_requested)
        )
        if self.browsing:
            self.progress.setText(f"图集共 {self.totals[0]:,} 项")
            return
        text = f"已整理 {self.count:,} 项    剩余 {self.totals[0]:,} 项"
        if self.source_albums:
            text = f"重新分类 · {len(self.source_albums)} 个图集    剩余 {self.totals[0]:,} 项"
        if syncing:
            text = f"同步中 {len(self.moves)} 项    " + text
            msg = "取消排队 " if len(self.moves) > 1 else "同步完成后撤销 "
            self.undo.setToolTip(msg + self.moves[-1][0].name + "   Ctrl / ⌘ Z")
        elif self.lib.history:
            recent = self.lib.last_action()
            msg = f"撤销上一批 {len(recent)} 项" if len(recent) > 1 else "撤销移动 " + recent[0][1].name
            self.undo.setToolTip(msg + "   Ctrl / ⌘ Z")
        else:
            self.undo.setToolTip("撤销上次分类   Ctrl / ⌘ Z")
        self.progress.setText(text)

    def enqueue_move(self, item, path):
        # Only the first entry can be in flight. The others haven't touched the phone.
        if self.undo_requested:
            self.note("正在等待撤销，请稍候")
            return
        if len(self.moves) >= 20:
            self.note("已有 20 项正在同步，请稍候再分类当前素材")
            return
        if not self.lib.local and self.lib.source.sdk < 29:
            self.note("旧版系统仅支持浏览")
            return
        if path not in self.lib.albums or (
            item.folder in self.lib.albums and self.origins.get(item.key) != item.folder
        ):
            return
        self.moves.append((item, path))
        self.animate_move(path, item)
        self.rail.rows.remove_at(self.pos)
        total, photos, videos = self.totals
        self.totals = total - 1, photos - int(not item.video), videos - int(item.video)
        self.tab_labels()
        self.update_progress()
        self.select(None, self.pos)
        self.note(
            f"正在移至「{path.rsplit('/', 1)[-1]}」，可继续分类" + ("" if self.lib.local else "，请勿拔线")
        )
        if len(self.moves) == 1:
            self.sync_next()

    def sync_next(self):
        lib = self.lib
        item, folder = self.moves[0]

        def work():
            try:
                lib.preflight([(item, folder)])
            except ValueError as exc:
                return None, str(exc)
            return lib.perform(item, folder, checked=True, sources=self.source_albums), None

        def done(outcome, error):
            # Until both phone and journal confirm success, lib.items stays unchanged.
            if error or outcome[1]:
                waiting = len(self.moves) - 1
                self.moves.clear()
                self.undo_requested = False
                self.blocked = bool(error)
                self.show_restored(item)
                reason = "同步结果待核对" if error else "未移动"
                detail = f"「{item.name}」{reason}。"
                if waiting:
                    detail += f"另有 {waiting} 项未执行，已返回待分类。"
                if error:
                    detail += "请刷新并核对文件位置，程序不会自动重试。"
                self.note(detail)
                self.alert(detail + "\n" + (error or outcome[1]))
                return
            result, _ = outcome
            lib.commit(item, result)
            self.moves.popleft()
            self.count += 1
            if item.folder in self.groups:
                self.groups[item.folder].remove(item)
            insort_right(self.groups[folder], result[1], key=lambda m: lib.rank[m.key])
            self.alist.viewport().update()
            if self.undo_requested:
                self.undo_requested = False
                self.update_progress()
                self.revert()
                return
            self.update_progress()
            if self.moves:
                self.sync_next()
            else:
                if not self.key:
                    self.photo.display(None, self.empty_message())
                self.note(f"已同步至「{folder.rsplit('/', 1)[-1]}」")

        self.jobs.submit("device", work, done)

    def show_restored(self, item):
        if self.mode and item.video != (self.mode == 2):
            self.mode = 0
        self.rebuild(item.key)

    def revert(self):
        if not self.lib or self.browsing or self.busy or self.blocked:
            return
        if self.moves:
            if len(self.moves) > 1:
                item, _ = self.moves.pop()
                self.show_restored(item)
                self.note("已取消排队中的分类")
            else:
                self.undo_requested = True
                self.update_progress()
                self.note("正在移动，确认成功后自动撤销")
            return
        plans = [(after, before.folder) for _, before, after, _ in self.lib.last_action()]
        if plans:
            self.transfer(plans, True)

    def restore_single(self, previous, item):
        # Undo one move without resetting the whole model. Stable rank also breaks timestamp ties.
        if (
            self.source_albums
            or self.lib.order_dirty
            or item.folder in self.groups
            or previous.folder not in self.groups
            or self.browsing
        ):
            return False
        if self.mode and item.video != (self.mode == 2):
            return False
        group = self.groups[previous.folder]
        if previous not in group:
            return False
        group.remove(previous)
        sign = 1 if self.desc else -1
        rank = self.lib.rank
        pos = bisect_left(self.queue, sign * rank[item.key], key=lambda m: sign * rank[m.key])
        self.rail.rows.insert_at(pos, item)
        total, photos, videos = self.totals
        self.totals = total + 1, photos + int(not item.video), videos + int(item.video)
        self.tab_labels()
        self.update_progress()
        self.albums()
        self.select(None, pos)
        self.multi(False)
        return True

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
            if undo and total == 1 and moved and self.restore_single(plans[0][0], moved[0]):
                self.note("已撤销 1 项，素材已回到原目录")
                return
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
                    self.alert(result + "。\n" + error + ("\n请先刷新并核对文件位置。" if uncertain else ""))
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
                "device",
                lambda: lib.perform(item, folder, undo, batch, checked=True, sources=self.source_albums),
                advance,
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
