"""Tk controller for ephemeral takes. Background jobs only receive snapshots."""

from copy import deepcopy
import tkinter as tk
from tkinter import messagebox, ttk

import cloud_panel
import orchestra
from arrangement import LABELS
from candidate_manager import CandidateManager
from compatibility_checker import Validation, check
from preview_engine import PreviewEngine
from score_diff import merge_ranges
from session import ROLES, RequestIssue


class CandidateSession(PreviewEngine):
    def init_candidates(self):
        self.manager = None
        for key, letter in enumerate("ABCD", 1):
            self.root.bind(
                f"<KeyPress-{key}>",
                lambda event, k=letter: self.listen(k) if self.manager else None,
            )

    def open_candidates(self):
        if self.preview or self.busy or not self.composer.ready():
            return
        self.composer.stop_request()
        self.composer.listener.stop()
        w, box = cloud_panel.dialog(self.root, "Concorde  /  多候选")
        ttk.Label(box, text="按确认意图在本地生成，采纳前不会改写工程。").grid(sticky="w")
        controls = ttk.Frame(box)
        controls.grid(row=1, sticky="w", pady=10)
        count = tk.IntVar(w, 3)
        ttk.Label(controls, text="候选数").pack(side="left")
        for n in range(1, 4):
            ttk.Radiobutton(controls, text=str(n), value=n, variable=count).pack(side="left", padx=6)
        operations = ("上移 2 半音", "下移 2 半音", "逆行")
        mode = ttk.Combobox(box, state="readonly", width=42, values=(
            "整曲编配 · 共用段落与和声",
            f"当前选区 · 第 {self.span[0]+1:g}–{self.span[1]:g} 拍 · 保留段落与和声",
            *(f"选区精确操作 · {LABELS[self.role]} · {op}" for op in operations),
        ))
        mode.current(int(self.span != (0, self.doc["lengthQN"])))
        mode.grid(row=2, sticky="ew")
        ttk.Label(box, text="保护整轨（已锁音符始终保留）").grid(row=3, sticky="w", pady=(12, 3))
        tracks = ttk.Frame(box)
        tracks.grid(row=4, sticky="w")
        protected = {}
        for i, role in enumerate(ROLES):
            fixed = role in getattr(self, "protected", ())
            protected[role] = tk.BooleanVar(w, fixed)
            ttk.Checkbutton(tracks, text=LABELS[i], variable=protected[role],
                            state="disabled" if fixed else "normal").grid(
                row=i // 3, column=i % 3, padx=8, sticky="w")

        def submit():
            selection = mode.current()
            locked = tuple(r for r, value in protected.items() if value.get())
            operation = operations[selection - 2] if selection >= 2 else ""
            w.destroy()
            self.request_candidates(count.get(), locked, self.span if selection else None, operation)

        button = ttk.Button(box, text="生成候选", command=submit)
        button.grid(row=5, sticky="e", pady=(12, 0))
        cloud_panel.place(w, button)

    def request_candidates(self, count, protected=(), span=None, operation=""):
        if self.busy or self.preview or not self.composer.ready():
            return
        confirmed = self.composer.doc
        generation = confirmed.compile()
        original = self.doc
        protected = frozenset(protected).union(getattr(self, "protected", ()))
        self.stop()
        self.busy = True
        self.status = "正在本地编配和检查候选…"
        self.c.focus_set()
        self.draw()
        job = self.future = self.pool.submit(
            CandidateManager, deepcopy(original), generation.request, ROLES[self.role],
            span, self.modern, self.control, self.bpm, count, protected,
            generation=generation, operation=operation,
        )

        def done():
            if self.closed or self.future is not job:
                return
            if not job.done():
                self.root.after(30, done)
                return
            self.future = None
            self.busy = False
            try:
                manager = job.result()
                if (original is not self.doc or self.doc != manager.base.score
                        or self.composer.doc is not confirmed or self.composer.raw != confirmed.raw
                        or self.bpm != manager.original_bpm or self.modern != manager.base.intent.modern):
                    raise RequestIssue("工程或意图已变化，请重新确认。")
            except Exception as exc:
                self.message = str(exc) if isinstance(exc, RequestIssue) else "本次编配未完成，原稿已保留。"
                self.status = self.message
                self.composer.visible = True
                self.composer.report(self.message, True)
                self.draw()
                return
            self.start_candidates(manager)

        done()

    def start_candidates(self, manager):
        self.stop()
        self.remember_monitor()
        self.candidate_origin = self.doc
        self.candidate_draft = self.composer.doc
        self.plan = {}
        self.pending_run = None
        self.proposal_contract = manager.base.intent.contract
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
            self.candidate_origin = self.candidate_draft = None
            self.keep.configure(text="采纳改稿", state="normal")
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

    def accept_candidate(self):
        if not self.can_adopt():
            self.status = "请先返回候选或组合，并等待检查通过。"
            self.draw()
            return
        take = self.take()
        try:
            if (self.doc is not self.candidate_origin or self.preview is not take.score
                    or self.composer.doc is not self.candidate_draft
                    or self.composer.raw != self.candidate_draft.raw):
                raise RequestIssue("工程或确认意图已变化，请重新生成。")
            score = self.manager.approved(take, self.doc, self.bpm, self.modern)
        except ValueError as exc:
            self.status = str(exc)
            self.draw()
            return
        bpm, rack = take.intent.bpm, self.take_rack(False)
        checks = take.intent.contract.checks(self.doc, score, bpm=bpm)
        self.end_preview(restore=False)
        self.c.focus_set()
        if score == self.doc and bpm == self.bpm:
            self.status = "已保留原版"
            self.draw()
            return
        self.last_run = None
        self.checks = checks
        name = "自由组合" if take.label == "M" else "候选 " + take.label
        self.message = f"已采纳{name} · 可撤销"
        self.commit(score, self.message, rack, bpm=bpm, version=name)
        self.programs.pop(id(score), None)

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

    def request_mix(self, original):
        if not self.manager:
            return super().request_mix(original)
        # PreviewEngine requests both sides. Schedule the audible one first.
        if original != self.before:
            return
        return self.prewarm()["A" if original else self.selected]

    def prewarm(self):
        active = "A" if self.before else self.selected
        scores = {k: self.take(k).score for k in (active, self.selected, "A", *self.manager.versions)}
        settings = {k: (self.bpm, self.rack) if k == "A" else
                    (self.manager.base.intent.bpm, orchestra.arrange(self.rack, score, {}))
                    for k, score in scores.items()}
        jobs = self.warm_jobs = self.cache.warm_set(
            scores, self.bpm, self.audition_mutes(), self.rack, settings=settings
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
        return jobs

    def play_ranges(self):
        if self.manager:
            if self.range_mode == "issue":
                return (self.issue_region,)
            if self.range_mode == "changes":
                return merge_ranges(
                    self.change_windows, self.roll.length, self.padding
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
        resume = self.running
        playing = resume or play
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
        self.stop()
        self.diff, self.descriptions = take.diff, take.summary
        self.roll.length = self.diff.length
        if not self.diff.roles:
            self.only_changes = False
        self.preview = self.proposal = take.score
        self.before = False
        self.checks = take.intent.contract.checks(self.doc, self.preview, bpm=take.intent.bpm)
        if not playing:
            self.prewarm()
        if redraw and playing:
            self.play(resume=resume)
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
        if self.regenerating or self.manager.base.intent.exact:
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
        self.change_windows = self.manager.ranges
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
                min(self.roll.length, item.beat + 3),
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
