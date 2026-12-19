"""Offline scene scoring panel for whole-song arrangement."""
from dataclasses import replace
import sys
import tkinter as tk
from tkinter import ttk

from scene_suggestions import analyze, apply
from session import RequestIssue


EXAMPLES = {
    "纪录片": "海岸纪录片，16小节，80 BPM，第12秒开始旁白，第5至8小节主旋律留白，第24秒进鼓。",
    "短剧": "短剧配乐，16小节，108 BPM，前10秒有台词，第14秒突然反转，结尾留悬念。",
    "漫剧": "漫剧配乐，12小节，120 BPM，前6秒有对白，0:08爆发，追逐时紧张。",
    "广告": "广告配乐，8小节，120 BPM，前4秒有旁白，第6秒进鼓，产品特写。",
    "游戏 PV": "游戏PV配乐，16小节，144 BPM，紧张追逐，第10秒进入高潮。",
}
BG, PANEL, UP = "#131417", "#1b1d21", "#272a31"
MINT, INK, MUTED, RED = "#7de3c2", "#edf0f6", "#9ba2af", "#ff8998"
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "Helvetica Neue"


def label(parent, text, size=13, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    font=(FONT, -size, "bold" if bold else "normal"), **kw)


class SceneWindow(tk.Toplevel):
    def __init__(self, desk):
        super().__init__(desk.root, bg=BG)
        self.withdraw()
        self.desk = desk
        self.title("Concorde  /  卡点配乐")
        self.transient(desk.root)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.hide)
        self.bind("<Escape>", lambda _: self.hide())
        self.bind("<Control-Return>", lambda _: self.generate("full"))
        self.analysis = None
        self.values = {}
        self.last_prompt = ""
        self.generating = False
        body = tk.Frame(self, bg=BG, padx=24, pady=18)
        body.pack(fill="both", expand=True)
        top = tk.Frame(body, bg=BG)
        top.pack(fill="x")
        label(top, "卡点配乐", 22, INK, True).pack(side="left")
        label(top, "纯规则编配    /    4 拍一小节", 12, MINT).pack(side="right")
        tabs = tk.Frame(body, bg=BG)
        tabs.pack(fill="x", pady=(12, 8))
        self.tabs = {}
        for name, prompt in EXAMPLES.items():
            button = ttk.Button(tabs, text=name, style="Drop.TButton",
                                command=lambda p=prompt: self.fill(p))
            button.pack(side="left", expand=True, fill="x", padx=2)
            self.tabs[name] = button
        self.input = tk.Text(body, bg=UP, fg=INK, relief="flat", insertbackground=MINT,
                             font=(FONT, -15), wrap="char", height=3, width=62,
                             padx=12, pady=9, spacing2=3, undo=True)
        self.input.pack(fill="x")
        self.input.bind("<<Modified>>", self.changed)
        self.tags = label(body, "", 13, MINT, wraplength=554, justify="left")
        self.tags.pack(fill="x", pady=(10, 2))
        self.hit = label(body, "", 13, MUTED)
        self.hit.pack(fill="x")
        label(body, "选择编配建议", 15, INK, True).pack(fill="x", pady=(12, 4))
        self.cards = tk.Frame(body, bg=BG)
        self.cards.pack(fill="x")
        self.params = label(body, "", 13, MINT, wraplength=554, justify="left")
        self.params.pack(fill="x", pady=(9, 3))
        self.info = label(body, "", 12, MUTED, wraplength=554, justify="left")
        self.info.pack(fill="x", pady=(0, 12))
        actions = tk.Frame(body, bg=BG)
        actions.pack(fill="x")
        self.buttons = {}
        for key, text in (("write", "生成到工作台"), ("hit", "试听卡点"), ("full", "生成并试听全曲")):
            button = ttk.Button(actions, text=text, command=lambda k=key: self.generate(k),
                                style="Keep.TButton" if key == "full" else "Drop.TButton")
            button.pack(side="left", expand=True, fill="x", padx=2, ipady=4)
            self.buttons[key] = button

    def show(self):
        d = self.desk
        current = d.entry.get("1.0", "end-1c").strip()
        if self.analysis is None or current and current != self.last_prompt:
            self.fill(current or EXAMPLES["纪录片"])
        else:
            self.refresh()
        self.update_idletasks()
        x = d.root.winfo_rootx() + (d.root.winfo_width() - self.winfo_reqwidth()) // 2
        y = d.root.winfo_rooty() + (d.root.winfo_height() - self.winfo_reqheight()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.deiconify()
        self.lift()
        self.grab_set()
        self.input.focus_set()

    def hide(self):
        if not self.generating:
            self.grab_release()
            self.withdraw()
            self.desk.root.lift()
            self.desk.c.focus_set()

    def fill(self, text):
        self.input.delete("1.0", "end")
        self.input.insert("1.0", text)
        self.input.edit_modified(False)
        self.refresh(reset=True)

    def changed(self, event):
        if self.input.edit_modified():
            self.input.edit_modified(False)
            self.refresh()

    def refresh(self, reset=False):
        text = self.input.get("1.0", "end-1c").strip()
        old = {} if reset else {k: v.get() for k, v in self.values.items()}
        for widget in self.cards.winfo_children():
            widget.destroy()
        self.values = {}
        for key, button in self.tabs.items():
            button.configure(style="Keep.TButton" if EXAMPLES[key] == text else "Drop.TButton")
        try:
            a = analyze(text, "配乐", self.desk.bpm)
        except RequestIssue as exc:
            self.analysis = None
            self.tags.configure(text="请写下画面、时间和情绪")
            self.hit.configure(text="")
            self.params.configure(text="")
            self.info.configure(text=str(exc), fg=RED)
            for button in self.buttons.values():
                button.configure(state="disabled")
            return
        self.analysis = a
        self.tags.configure(text="    ·    ".join(a.summary_tags[:6]))
        for card in a.suggestions:
            var = self.values[card.id] = tk.BooleanVar(self, old.get(card.id, card.default_selected))
            row = tk.Frame(self.cards, bg=PANEL, padx=10, pady=6)
            row.pack(fill="x", pady=2)
            check = tk.Checkbutton(row, variable=var, text="  " + card.label, font=(FONT, -14),
                                   command=self.describe, bg=PANEL, fg=INK, selectcolor=UP,
                                   activebackground=PANEL, activeforeground=MINT, anchor="w",
                                   highlightthickness=0, cursor="hand2")
            check.pack(side="left", fill="x", expand=True)
            tag = label(row, card.theory_tag, 12, MUTED, cursor="hand2")
            tag.pack(side="right")
            tag.bind("<Button-1>", lambda _, c=check: c.invoke())
        self.describe()

    def selected(self):
        return {k for k, var in self.values.items() if var.get()}

    def describe(self):
        a = self.analysis
        try:
            score_intent, _ = apply(a, self.selected())
        except RequestIssue as exc:
            self.info.configure(text=str(exc), fg=RED)
            for button in self.buttons.values():
                button.configure(state="disabled")
            return
        bar = next((n for r, op, n in score_intent.cues if (r, op) == ("drums", "enter")), None)
        self.focus_bar = bar or (a.time_markers[0][1] if a.time_markers else None)
        hit = "按小节对齐，输入“第 8 秒进鼓”可指定入点"
        if bar:
            hit = f"鼓组首次进入    第 {bar} 小节   /   小节起点 {(bar - 1) * 240 / a.bpm:.2f} 秒"
        elif "drums" in score_intent.forbidden:
            hit = "全曲禁鼓"
        self.hit.configure(text=hit)
        summary = [f"{name} {value}" for name, value in (
            ("密度", score_intent.density), ("留白", score_intent.space),
            ("明暗", score_intent.light), ("律动", score_intent.timing)) if value is not None]
        summary.extend(filter(None, [score_intent.tension, *score_intent.techniques,
                                     "切分" if score_intent.syncopation else "",
                                     "保留主旋律" if score_intent.keepLead else ""]))
        self.params.configure(text="   ·   ".join(summary) or "沿用原始编配参数")
        self.info.configure(text="整曲生成，可撤销。试听卡点从前两小节开始，按空格暂停，F8 返回。", fg=MUTED)
        for key, button in self.buttons.items():
            disabled = self.generating or (key == "hit" and not self.focus_bar)
            button.configure(state="disabled" if disabled else "normal")

    def generate(self, mode):
        d = self.desk
        if not self.analysis or self.generating or d.busy or d.preview:
            return
        if d.pending_block or d.control:
            self.info.configure(text="请先回到整曲。", fg=RED)
            return
        try:
            chosen, note = apply(self.analysis, self.selected())
        except RequestIssue as exc:
            self.info.configure(text=str(exc), fg=RED)
            return
        d.stop()
        self.generating = True
        self.describe()
        self.info.configure(text="正在生成六轨乐谱…")
        self.input.configure(state="disabled")
        for button in self.tabs.values():
            button.configure(state="disabled")
        for row in self.cards.winfo_children():
            row.winfo_children()[0].configure(state="disabled")
        self.last_prompt = self.analysis.raw_text
        d.entry.delete("1.0", "end")
        d.entry.insert("1.0", self.last_prompt)
        before = d.last_run
        d.send(self.last_prompt, intent=replace(chosen, bpm=self.analysis.bpm), rules_only=True)

        def finish():
            if d.busy:
                self.after(40, finish)
                return
            self.generating = False
            self.input.configure(state="normal")
            self.refresh()
            if before is d.last_run or d.preview:
                self.info.configure(text=d.message or d.status, fg=RED)
                if d.preview:
                    self.hide()
                return
            self.hide()
            d.genre = chosen.genre
            d.message = note or "按原始要求生成"
            d.head = max(0, (self.focus_bar - 3) * 4) if mode == "hit" else 0
            d.head = min(d.head, max(0, d.doc["lengthQN"] - 4))
            d.draw()
            if mode != "write":
                d.play()

        self.after(40, finish)
