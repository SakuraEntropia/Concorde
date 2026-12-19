"""Build a temporary sequence of region edits before one explicit commit."""

import tkinter as tk
from copy import deepcopy
from tkinter import messagebox, ttk

from arrangement import LABELS
from change_summary import bars
from compatibility_checker import check
from history_panel import (
    BG,
    GOLD,
    MINT,
    MUTED,
    PANEL,
    SELECTED,
    TEXT,
    UP,
    button,
    frame,
    label,
    window,
)
from music_comparison import Audition
from region_merge import common_length, describe_splice, merge
from session import ROLES, RequestIssue


class RegionPanel:
    def __init__(self, d, history):
        self.d = d
        self.history = history
        parent = history.win
        self.win = w = window(parent, "局部组合", 1000, 671)
        w.minsize(900, 570)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        self.closed = False
        self.jobs = None
        self.versions = d.versions
        self.revision = self.versions.token
        self.target = deepcopy(d.snapshot())
        self.steps = []
        self.span = d.span
        self.blocked = set(self.target.get("trackLocks", ()))
        self.choices = [("当前工作稿", None)]
        self.choices.extend(
            (f"{i:02}   " + v["name"], uid)
            for i, (uid, v) in enumerate(self.versions.nodes.items(), 1)
        )
        row = frame(w)
        label(row, "局部组合", MINT, 20).pack(side="left")
        label(row, "      取用这里的音符", MUTED).pack(side="left")
        self.source_menu = ttk.Combobox(
            row, state="readonly", width=29, values=[x[0] for x in self.choices]
        )
        self.source_menu.pack(side="left", padx=9)
        pick = history.uid
        self.source_menu.current(
            next(i for i, v in enumerate(self.choices) if v[1] == pick)
        )
        self.source_menu.bind("<<ComboboxSelected>>", lambda e: self.set_source())
        button(row, "返回", self.close, side="right")
        self.hint = label(w, "", MUTED, 12, anchor="w")
        self.hint.pack(fill="x", pady=6)
        row = frame(w)
        label(row, "拖动标尺框选小节，或选择段落", TEXT).pack(side="left")
        self.section_menu = ttk.Combobox(row, width=25, state="readonly")
        self.section_menu.pack(side="left", padx=10)
        self.section_menu.bind("<<ComboboxSelected>>", self.pick_section)
        self.start = tk.StringVar()
        self.end = tk.StringVar()
        for var, caption in ((self.start, "第"), (self.end, "至")):
            label(row, caption, MUTED).pack(side="left")
            tk.Entry(
                row,
                textvariable=var,
                width=4,
                bg=UP,
                fg=TEXT,
                relief="flat",
                justify="center",
                insertbackground=MINT,
            ).pack(side="left", padx=5)
        button(row, "选定小节", self.typed)
        button(row, "沿用标尺", lambda: self.select(d.span))
        self.plot = tk.Canvas(
            w, bg=PANEL, height=163, highlightthickness=0, cursor="crosshair"
        )
        self.plot.pack(fill="x", pady=9)
        self.plot.bind("<Configure>", lambda e: self.paint())
        self.plot.bind("<ButtonPress-1>", self.begin)
        self.plot.bind("<B1-Motion>", self.drag)
        self.plot.bind("<ButtonRelease-1>", lambda e: self.refresh_notes())
        row = frame(w)
        self.flags = {}
        for r, title in zip(ROLES, LABELS, strict=True):
            var = self.flags[r] = tk.BooleanVar(value=r not in self.blocked)
            tk.Checkbutton(
                row,
                text=title + (" · 锁" if r in self.blocked else ""),
                variable=var,
                command=self.refresh_notes,
                bg=BG,
                fg=TEXT,
                selectcolor=SELECTED,
                activebackground=BG,
                activeforeground=MINT,
                state="disabled" if r in self.blocked else "normal",
                font=("Segoe UI", -12),
            ).pack(side="left", padx=3)
        button(
            row, "只选当前轨", lambda: self.set_tracks((ROLES[d.role],)), side="right"
        )
        button(row, "全轨", lambda: self.set_tracks(ROLES), side="right")
        actions = frame(w, side="bottom", pady=(8, 0))
        button(actions, "生成片段预览", self.propose, True)
        button(actions, "撤销上一步", self.undo)
        button(actions, "▶ 原稿", lambda: self.listen(False))
        button(actions, "▶ 预览", lambda: self.listen(True))
        button(actions, "暂停", lambda: self.player.pause())
        self.commit_button = button(
            actions,
            "采纳整个组合",
            self.accept,
            True,
            side="right",
        )
        self.message = label(w, "", GOLD, 12, anchor="w")
        self.message.pack(side="bottom", fill="x", pady=(5, 0))
        body = tk.Frame(w, bg=BG)
        body.pack(expand=True, fill="both", pady=6)
        box = tk.Frame(body, bg=PANEL, padx=9, pady=6)
        box.pack(side="right", fill="y", padx=(8, 0))
        self.subset = tk.BooleanVar()
        tk.Checkbutton(
            box,
            text="仅采用列表中选定的音符",
            variable=self.subset,
            bg=PANEL,
            fg=MINT,
            activebackground=PANEL,
            activeforeground=MINT,
            selectcolor=SELECTED,
            font=("Segoe UI", -12),
        ).pack(anchor="w")
        label(box, "按 Ctrl 或 Shift 多选，点击列表自动启用", MUTED, 11).pack(
            anchor="w"
        )
        bar = ttk.Scrollbar(box)
        self.notes = tk.Listbox(
            box,
            selectmode="extended",
            exportselection=False,
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", -12),
            width=42,
            height=4,
            highlightthickness=0,
            relief="flat",
            selectbackground=SELECTED,
            selectforeground=MINT,
            yscrollcommand=bar.set,
        )
        self.notes.bind("<<ListboxSelect>>", lambda e: self.subset.set(True))
        bar.configure(command=self.notes.yview)
        bar.pack(side="right", fill="y")
        self.notes.pack(expand=True, fill="both")
        self.log = tk.Text(
            body,
            bg=PANEL,
            fg=TEXT,
            font=("Segoe UI", -12),
            padx=10,
            pady=8,
            spacing3=4,
            wrap="word",
            relief="flat",
            height=4,
            width=40,
        )
        self.log.pack(expand=True, fill="both")
        self.player = Audition(
            d,
            lambda s, t: self.message.configure(
                text=f"{s}   第 {int(t // 4) + 1} 小节"
            ),
        )
        self.set_source()
        self.refresh_log()

    @property
    def working(self):
        return self.steps[-1][0] if self.steps else self.target["score"]

    def source_score(self, key):
        return self.versions.state(key)["score"] if key else self.target["score"]

    def set_source(self):
        _, key = self.choices[self.source_menu.current()]
        self.source = self.source_score(key)
        self.source_id = key
        self.limit = common_length(self.working, self.source)
        self.sections = [
            p for p in self.source["sections"] if p["startQN"] < self.limit
        ]
        self.section_menu.configure(
            values=[
                f"{p['name']}  ·  {bars((p['startQN'], p['endQN']))}"
                for p in self.sections
            ]
        )
        self.section_menu.set("选择来源段落")
        notice = "仅采用音符，保留当前速度、音色与锁定。跨界长音保留目标版本。"
        if self.source["sections"] != self.working["sections"]:
            notice += f" 段落不同，按小节号对齐，限共同的前 {self.limit // 4} 小节。"
        self.hint.configure(text=notice)
        self.select(self.span if self.span[0] < self.limit else (0, self.limit))

    def set_tracks(self, tracks):
        for r, v in self.flags.items():
            v.set(r in tracks and r not in self.blocked)
        self.refresh_notes()

    def pick_section(self, e):
        p = self.sections[self.section_menu.current()]
        self.select((p["startQN"], p["endQN"]))

    def typed(self):
        try:
            a, b = (int(self.start.get()) - 1) * 4, int(self.end.get()) * 4
            if not 0 <= a < b <= self.limit:
                raise ValueError
            self.select((a, b))
            return True
        except ValueError:
            self.message.configure(
                text=f"请输入 1 到 {self.limit // 4} 之间的小节编号。"
            )

    def select(self, span, final=True):
        a, b = max(0, span[0]), min(self.limit, span[1])
        if a >= b:
            self.message.configure(text="这个版本不包含所选的时间区域。")
            return
        self.span = (a, b)
        self.start.set(str(int(a // 4) + 1))
        self.end.set(str(int((b - 0.25) // 4) + 1))
        self.paint()
        if final:
            self.refresh_notes()

    def scale(self):
        return max(1, self.plot.winfo_width() - 66) / self.limit

    def bar(self, e):
        return min(self.limit - 4, max(0, int((e.x - 56) / self.scale() // 4) * 4))

    def begin(self, e):
        self.anchor = self.bar(e)
        self.drag(e)

    def drag(self, e):
        other = self.bar(e)
        self.select((min(self.anchor, other), max(self.anchor, other) + 4), False)

    def paint(self):
        if not hasattr(self, "source"):
            return
        c = self.plot
        c.delete("all")
        scale = self.scale()
        a, b = self.span
        c.create_rectangle(
            56 + a * scale, 2, 56 + b * scale, 160, fill=SELECTED, outline=MINT
        )
        for beat in range(0, self.limit, 4):
            x = 56 + beat * scale
            c.create_line(x, 22, x, 158, fill="#39414a")
            if scale * 4 > 20 or beat % 8 == 0:
                c.create_text(
                    x + 2,
                    10,
                    text=str(beat // 4 + 1),
                    anchor="w",
                    fill=MUTED,
                    font=("Segoe UI", -10),
                )
        for i, r in enumerate(ROLES):
            chosen = self.flags[r].get()
            y = 31 + 22 * i
            c.create_text(
                6,
                y,
                text=LABELS[i],
                fill=MINT if chosen else MUTED,
                anchor="w",
                font=("Segoe UI", -11),
            )
            for n in self.source[r]:
                if n[1] >= self.limit:
                    break
                x = 56 + scale * n[1]
                pos = y - (n[3] % 12) * 0.65
                c.create_line(
                    x,
                    pos,
                    min(56 + self.limit * scale, x + max(2, n[2] * scale)),
                    pos,
                    fill=MINT if chosen and a <= n[1] and n[1] + n[2] <= b else MUTED,
                    width=2,
                )
            for n in self.working[r]:
                if n[1] < self.limit:
                    x = 56 + scale * n[1]
                    c.create_line(
                        x,
                        y + 6,
                        min(56 + self.limit * scale, x + max(2, n[2] * scale)),
                        y + 6,
                        fill="#a9aaff",
                        width=2,
                    )

    def refresh_notes(self):
        self.notes.delete(0, "end")
        self.ids = []
        a, b = self.span
        self.subset.set(False)
        for r, title in zip(ROLES, LABELS, strict=True):
            if self.flags[r].get():
                for ident, t, d, p, v, tie in self.source[r]:
                    if a <= t and t + d <= b + 1e-9:
                        self.ids.append(ident)
                        self.notes.insert(
                            "end",
                            f"{title}   第 {int(t // 4) + 1} 小节  第 {t % 4 + 1:g} 拍   音高 {p}   {d:g} 拍",
                        )
        self.paint()

    def refresh_log(self):
        self.commit_button.configure(
            state="normal" if self.steps and not self.jobs else "disabled"
        )
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert(
            "end",
            "绿色为来源，紫色为组合草稿。框选后点「生成片段预览」，可以继续叠加其他区域。\n",
        )
        for i, (_, meta, lines) in enumerate(self.steps):
            self.log.insert("end", f"{i + 1}   {meta['title']}   ·   {bars(meta['span'])}\n")
            self.log.insert("end", "\n".join(lines) + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.paint()

    def propose(self):
        if self.jobs:
            return
        self.player.pause()
        displayed = (
            str(int(self.span[0] // 4) + 1),
            str(int((self.span[1] - 0.25) // 4) + 1),
        )
        if (self.start.get(), self.end.get()) != displayed:
            if self.typed():
                self.message.configure(
                    text="已更新范围，请核对轨道和音符，再生成预览。"
                )
            return
        roles = tuple(r for r, v in self.flags.items() if v.get())
        ids = (
            {self.ids[i] for i in self.notes.curselection()}
            if self.subset.get()
            else None
        )
        if ids == set():
            self.message.configure(text="请先点选想要的音符。")
            return
        base = self.working
        meta = dict(title=self.choices[self.source_menu.current()][0],
                    source=self.source_id, span=self.span, roles=roles, note_ids=ids)
        try:
            score, intent, skipped = self.build(base, meta)
        except RequestIssue as err:
            self.message.configure(text=str(err))
            return
        lines = describe_splice(base, score, self.source, intent, skipped)

        def preview_ready(report):
            lines.extend(item.text for item in report.advice[:3])
            if not report.advice:
                lines.append("规则检查通过。")
            self.steps.append((score, meta, lines))
            self.message.configure(text="预览已就绪，请核对变化和衔接。当前工程尚未改变。")

        self.verify(lambda: check(base, score, intent), preview_ready)

    def build(self, base, meta):
        return merge(
            base, self.source_score(meta["source"]), meta["span"], meta["roles"],
            protected=self.blocked, note_ids=meta["note_ids"],
            bpm=self.target["bpm"], modern=self.target["modern"],
        )

    def verify(self, work, publish):
        self.jobs = future = self.d.pool.submit(work)
        self.refresh_log()
        self.message.configure(text="正在检查选区与声部…")

        def done():
            if self.closed or self.jobs is not future:
                return
            if not future.done():
                self.win.after(25, done)
                return
            self.jobs = None
            try:
                report = future.result()
                if not report.ok:
                    raise RequestIssue(report.errors[0])
                publish(report)
            except RequestIssue as exc:
                self.message.configure(text=str(exc))
            except Exception:
                self.message.configure(text="检查失败，已保留之前的组合。")
            if not self.closed:
                self.refresh_log()

        done()

    def undo(self):
        self.player.pause()
        if self.jobs:
            self.jobs.cancel()
            self.jobs = None
        elif self.steps:
            self.steps.pop()
        self.message.configure(text="已撤销上一步。")
        self.refresh_log()

    def listen(self, draft):
        if draft and not self.steps:
            self.message.configure(text="请先生成片段预览。")
            return
        state = dict(self.target, score=self.working) if draft else self.target
        self.player.start(
            state,
            "预览" if draft else "原稿",
            (self.span,),
            self.target["bpm"],
            self.span,
        )

    def close(self):
        self.closed = True
        if self.jobs:
            self.jobs.cancel()
        self.player.close()
        self.win.destroy()
        self.history.win.grab_set()

    def accept(self):
        if self.jobs or not self.steps:
            return
        draft = self.working
        if draft == self.target["score"]:
            self.message.configure(text="整体没有变化，未写入工程。")
            return
        self.player.pause()
        if not messagebox.askyesno(
            "采纳局部组合",
            f"复检并把预览中的 {len(self.steps)} 个步骤写入工作稿？可以一次撤销。",
            parent=self.win,
        ):
            return
        steps = tuple(self.steps)

        def recheck():
            base = self.target["score"]
            for expected, meta, _ in steps:
                score, intent, _ = self.build(base, meta)
                if score != expected:
                    raise RequestIssue("来源或预览已经变化，请重新预览。")
                report = check(base, score, intent)
                if not report.ok:
                    return report
                base = score
            return report

        def commit(report):
            if (self.d.versions is not self.versions or self.versions.token != self.revision
                    or self.d.snapshot() != self.target or not self.d.ready_for_file()):
                raise RequestIssue("工作稿或历史已改变，请关闭窗口后重新预览。")
            self.close()
            self.history.close()
            self.d.commit(draft, "已采纳局部组合，可以一次撤销。", version="局部组合")
            self.d.programs.pop(id(draft), None)

        self.verify(recheck, commit)
