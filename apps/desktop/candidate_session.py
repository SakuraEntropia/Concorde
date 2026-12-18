"""Tk controller for ephemeral takes. Background jobs only receive snapshots."""

import sys
import tkinter as tk
from tkinter import messagebox

from arrangement import LABELS
from candidate_manager import CandidateManager
from compatibility_checker import Validation, check, data_error
from preview_engine import PreviewEngine
from score_diff import merge_ranges
from session import ROLES, RequestIssue


class CandidateSession(PreviewEngine):
    def init_candidates(self):
        self.manager = None
        self.count = 0
        self.protected = set()
        for key, letter in enumerate("ABCD", 1):
            self.root.bind(
                f"<KeyPress-{key}>",
                lambda event, k=letter: self.listen(k) if self.manager else None,
            )

    def reset_monitor(self):
        super().reset_monitor()
        self.protected.clear()
        self.count = 0

    def set_count(self, value):
        if self.busy or self.preview:
            return
        if not value and self.protected:
            self.status = "快速模式不支持锁轨，请先取消锁轨。"
            self.draw()
            return
        self.count = value
        self.message = "按当前选区生成，确认后才写入工程。" if value else ""
        self.draw()

    def protect_menu(self):
        if self.busy:
            return

        def toggle(role):
            self.protected.symmetric_difference_update({role})
            self.set_count(self.count or 3)

        menu = tk.Menu(self.root, tearoff=False)
        for r, title in zip(ROLES, LABELS, strict=True):
            menu.add_command(
                label=("✓  " if r in self.protected else "     ") + title,
                command=lambda role=r: toggle(role),
            )
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def request_candidates(self):
        self.status = "正在编配和检查候选…"
        self.draw()
        return self.pool.submit(
            CandidateManager,
            self.doc,
            self.history,
            ROLES[self.role],
            self.span,
            self.modern,
            self.control,
            self.bpm,
            self.count,
            tuple(self.protected),
        )

    def start_candidates(self, manager):
        self.remember_monitor()
        self.cache.enable_worker()
        self.manager = manager
        self.span = manager.base.intent.span
        self.range_mode = None
        self.card_offset = 0
        self.card_limit = 3
        self.notice = manager.notice
        self.regenerating = None
        self.verifying = None
        self.warm_jobs = {}
        self.readiness = {}
        self.selected = "B"
        self.change_windows = manager.ranges
        self.issue_index = 0
        self.dismissed = set()
        self.issue_region = None
        self.sel = None
        self.preview = None
        self.select_take("B", redraw=False)
        self.head = self.span[0]
        if self.diff.targets:
            self.head, self.role, note = self.diff.targets[0]
            self.fit(False)
            self.roll.pan(dx=int(self.head // 4) * 4 - self.roll.left)
            self.roll.reveal(self.head, note)
        self.status = "候选已就绪 · 工程保持原样"
        self.draw()

    def end_preview(self, restore):
        if self.manager:
            for job in (self.regenerating, self.verifying):
                if job:
                    job.cancel()
            self.manager = None
            self.cache.clear()
            self.warm_jobs = {}
            self.keep.configure(text="采纳 B 改稿", state="normal")
        super().end_preview(restore)

    def take(self, letter=None):
        letter = letter or self.selected
        return (
            self.manager.mix.current if letter == "M" else self.manager.versions[letter]
        )

    def can_adopt(self):
        return (
            not self.before and self.take().validation.ok and self.regenerating is None
        )

    def guard_adopt(self):
        if not self.can_adopt():
            self.status = "请先返回候选或组合，并等待检查通过。"
            self.draw()
            return False
        base = self.manager.base
        error = data_error(base.score, self.preview, base.intent)
        if error or self.doc != base.score:
            self.status = error or "工程已改变，请重新生成。"
            self.draw()
            return False
        return True

    def adopt_card(self, letter):
        if self.regenerating:
            return
        take = self.take(letter)
        if messagebox.askyesno(
            "采纳完整方案",
            f"将 {letter} · {take.name} 写入工程？本轮其他草稿和收藏将关闭。可撤销此次采纳。",
            parent=self.root,
        ):
            self.select_take(letter, redraw=False)
            self.accept()

    def prewarm(self):
        if not self.manager:
            return super().prewarm()
        active = "A" if self.before else self.selected
        # The first four entries cover all takes, or mix + A + two candidates.
        scores = {
            k: self.take(k).score
            for k in (active, self.selected, "A", *self.manager.versions)
        }
        jobs = self.warm_jobs = self.cache.warm_set(
            scores, self.bpm, self.audition_mutes(), self.rack
        )

        def poll(initial=False):
            if self.closed or not self.manager or self.warm_jobs is not jobs:
                return
            ready = {
                k: (
                    "准备中"
                    if not job.done()
                    else "失败"
                    if job.cancelled() or job.exception()
                    else "就绪"
                )
                for k, job in jobs.items()
            }
            if ready != self.readiness:
                self.readiness = ready
                if not initial:
                    self.draw()
            if "准备中" in ready.values():
                self.root.after(180, poll)

        poll(True)

    def play_ranges(self):
        if self.manager:
            if self.range_mode == "issue":
                return (self.issue_region,)
            if self.range_mode == "changes":
                return merge_ranges(
                    self.change_windows, self.doc["lengthQN"], self.padding
                )
        return super().play_ranges()

    def loop_region(self, mode):
        if self.manager and self.range_mode == "issue":
            self.range_mode = None
        super().loop_region(mode)

    def listen(self, letter):
        if letter == "A":
            self.clear_hold()
            self.compare(True)
        elif (
            letter == "M"
            and self.take("M").validation.verdict == "unchecked"
            and not self.verifying
        ):
            self.show_mix()
            if not self.running:
                self.play()
        elif letter == "M" or letter in self.manager.versions:
            self.select_take(letter, play=True)

    def select_take(self, letter, play=False, redraw=True):
        take = self.take(letter)
        playing = self.running or play
        self.clear_hold()
        if self.range_mode == "issue" and letter != "M":
            self.range_mode = None
        self.selected = letter
        if letter != "M":
            self.last_card = letter
            self.card_offset = max(0, min(self.card_offset, ord(letter) - ord("B")))
            self.card_offset = max(
                self.card_offset, ord(letter) - ord("B") + 1 - self.card_limit
            )
        self.diff, self.descriptions = take.diff, take.summary
        if not self.diff.roles:
            self.only_changes = False
        self.preview = self.proposal = take.score
        self.before = False
        ready = self.cache.jobs.get(
            self.cache.key(self.preview, self.bpm, self.audition_mutes(), self.rack)
        )
        warm = (
            ready and ready.done() and not ready.cancelled() and not ready.exception()
        )
        self.stop(
            keep_output=bool(
                redraw
                and playing
                and self.stamp is not None
                and warm
                and sys.platform == "win32"
            )
        )
        self.prewarm()
        if redraw and playing:
            self.play()
        elif redraw:
            self.draw()

    def scroll_cards(self, delta):
        if self.selected != "M":
            self.card_offset = max(
                0,
                min(
                    len(self.manager.versions) - 1 - self.card_limit,
                    self.card_offset + delta,
                ),
            )
            self.draw()

    def _worker(self, attribute, job, on_done):
        previous = getattr(self, attribute)
        if previous:
            previous.cancel()
        setattr(self, attribute, job)
        owner = self.manager

        def poll():
            if (
                self.closed
                or self.manager is not owner
                or getattr(self, attribute) is not job
            ):
                return
            if not job.done():
                self.root.after(25, poll)
                return
            setattr(self, attribute, None)
            try:
                value = job.result()
            except RequestIssue as err:
                self.notice = str(err)
            except Exception:
                if attribute == "verifying":
                    self.manager.mix.current.validation = Validation(
                        ("本次检查未完成，请重新选择。",)
                    )
                else:
                    self.notice = "这次处理未完成，已保留先前的音乐。"
            else:
                on_done(value)
            self.draw()

        self.root.after(20, poll)

    def redo_candidate(self, letter):
        if self.regenerating:
            return
        self.notice = f"正在重新生成 {letter}，其他版本仍可试听…"

        def done(take):
            self.manager.versions[letter] = take
            self.change_windows = self.manager.ranges
            self.notice = f"{letter} 已更新，组合内旧版用 * 标记。"
            if self.selected == letter and not self.before:
                self.select_take(letter)
            elif self.selected == letter:
                self.preview = self.proposal = take.score
                self.diff, self.descriptions = take.diff, take.summary
                self.prewarm()
            else:
                self.prewarm()

        self._worker(
            "regenerating", self.pool.submit(self.manager.regenerate, letter), done
        )
        self.draw()

    def bookmark(self, take):
        try:
            self.manager.bookmark(take)
            self.status = (
                "本轮已收藏 · 在自由组合中打开" if take.favorite else "已取消收藏"
            )
        except RequestIssue as err:
            self.status = str(err)
        self.draw()

    def details(self, letter):
        def locate(i):
            playing = self.running
            self.select_take(letter, redraw=False)
            self.locate_track(i)
            if playing:
                self.play()

        menu = tk.Menu(self.root, tearoff=False)
        for i, item in enumerate(self.take(letter).summary):
            menu.add_command(
                label=item.detail,
                command=lambda index=i: locate(index),
                state="normal" if item.bounds else "disabled",
            )
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def saved_menu(self):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(
            label="将当前组合收藏到创作历史",
            command=lambda: self.pin_take(self.manager.mix.current),
        )
        menu.add_separator()
        if not self.manager.saved:
            menu.add_command(label="点击 ☆ 保存本轮方案或组合", state="disabled")
        for i, take in enumerate(self.manager.saved.values(), 1):
            title = (
                take.name
                + " · "
                + (
                    "".join(k for k, _ in take.params["sources"].values())
                    if take.label == "M"
                    else take.label
                )
            )
            menu.add_command(
                label=f"{i:02}   {title}",
                command=lambda t=take: self.update_mix(
                    lambda: self.manager.mix.restore(t)
                ),
            )
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def choose_source(self, letter, role=None):
        def update():
            take = self.manager.mix.choose(self.take(letter), role)
            take.validation = Validation()
            return take

        self.update_mix(update)

    def update_mix(self, action):
        try:
            take = action()
        except RequestIssue as err:
            self.status = str(err)
            self.draw()
            return
        self.issue_index = 0
        if self.range_mode == "issue":
            self.range_mode = None
        if not take.validation.ok:
            base = self.manager.base

            def done(validation):
                if take is self.manager.mix.current:
                    take.validation = validation

            self._worker(
                "verifying",
                self.pool.submit(check, base.score, take.score, base.intent),
                done,
            )
        self.select_take("M")

    def show_mix(self):
        take = self.manager.mix.current
        if take.validation.ok:
            self.select_take("M")
        else:
            self.update_mix(lambda: take)

    def issue(self):
        items = self.manager.mix.current.validation.advice
        return items[self.issue_index % len(items)]

    def next_issue(self):
        self.issue_index += 1
        self.draw()

    def visit_issue(self, play):
        item = self.issue()
        self.stop()
        self.clear_hold()
        self.before = False
        self.range_mode = None
        self.navigate((item.beat, ROLES.index(item.role), item.pitch))
        if play:
            self.issue_region = (
                max(0, item.beat - 1),
                min(self.doc["lengthQN"], item.beat + 3),
            )
            self.range_mode = "issue"
            self.head = self.issue_region[0]
            self.play()

    def adjust_issue(self):
        item = self.issue()
        if item.suggested is None:
            self.status = "没有安全的单音调整，可换轨或保留效果。"
            self.draw()
            return
        name = LABELS[ROLES.index(item.role)]
        if messagebox.askyesno(
            "调整组合中的一个音",
            f"第 {int(item.beat // 4) + 1} 小节的{name}，将音高从 {item.pitch} 调到 {item.suggested}？仅修改组合草稿，可用「撤销选择」恢复。",
            parent=self.root,
        ):
            self.update_mix(lambda: self.manager.mix.adjust(item))

    def keep_effect(self):
        self.dismissed.symmetric_difference_update({self.take().uid})
        self.draw()
