"""Scrollable bilingual cards and a compact picture/score time ruler."""
import sys
import tkinter as tk
from tkinter import ttk

from music_ir import tracks, setting
from music_theory_catalog import CATALOG, LEVELS, SILENCES
from music_translator import switch
from performance import PPQ
from session import ROLES

BG, PANEL, UP = "#131417", "#1b1d21", "#272a31"
MINT, INK, MUTED, RED = "#7de3c2", "#edf0f6", "#aab1bd", "#ff8998"
GOLD, BLUE = "#f3c588", "#93baff"
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "Helvetica Neue"
NAMES = dict(zip(("all", *ROLES), ("全部声部", "主旋律", "副旋律", "和声 / 弦乐", "贝斯", "拨弦", "鼓组")))
FIELDS = dict(start="起点 / 秒", end="终点 / 秒", track="声部", density="音符密度", space="留白",
              light="明暗", timing="律动偏移", velocity="力度", pitch="MIDI 音高", duration="时值 / tick",
              interval="音程 / 半音", tension="张力", complexity="每拍音数", function="和声功能",
              register="音区", articulation="演奏法", instrument="配器偏好", legato="连奏", syncopation="切分")
SOURCE = dict(explicit="原文", rule="规则推荐", llm="模型推断", manual="手动修改", confirmed="已确认")


def label(parent, text, size=13, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    font=(FONT, -size, "bold" if bold else "normal"), **kw)


def button(parent, text, action, primary=False, **kwargs):
    return ttk.Button(parent, text=text, command=action, width=kwargs.pop("width", 0),
                      style="Keep.TButton" if primary else "Drop.TButton", **kwargs)


def checkbox(parent, var, text, action, size=13):
    return tk.Checkbutton(parent, variable=var, text=text, font=(FONT, -size, "bold"),
                          bg=parent["bg"], activebackground=parent["bg"], activeforeground=MINT,
                          fg=INK, selectcolor=UP, anchor="w", cursor="hand2", command=action,
                          highlightcolor=MINT, highlightbackground=parent["bg"])


class Cards:
    def rebuild(self):
        self.values, self.details, self.editors = {}, {}, {}
        for w in self.cards.winfo_children():
            w.destroy()
        self.invalid = set()
        if self.analysis is None:
            return
        self.log = label(self.cards, "", 13, MUTED, justify="left", wraplength=610)
        if self.show_log:
            self.log.pack(fill="x", pady=6)
        for e in self.ir.timeline_events:
            self.card(e)
        self.describe()

    def card(self, e):
        key = e["id"]
        concept = CATALOG[e["concept_id"]]
        opened = key in self.opened
        row = tk.Frame(self.cards, bg=PANEL, padx=12, pady=7)
        row.pack(fill="x", pady=(0, 6))
        head = tk.Frame(row, bg=PANEL)
        head.pack(fill="x")
        var = self.values[key] = tk.BooleanVar(self, key in self.ir.accepted_suggestions)

        def choose():
            self.ir.select(key, var.get())
            self.describe()

        check = checkbox(head, var, " " + e["label"], choose, 15)
        check.pack(side="left")
        if e["locked"]:
            check.configure(state="disabled", disabledforeground=MINT)
        button(head, "收起  −" if opened else "参数  ＋", lambda: self.toggle(key)).pack(side="right")
        if len(e["alternatives"]) > 1:
            btn = button(head, "换种方式", lambda: self.options(btn, e))
            btn.pack(side="right", padx=6)
            if e["locked"]:
                btn.state(["disabled"])
        level = e["execution_level"]
        color = GOLD if level in ("REFERENCE", "UNSUPPORTED", "APPROXIMATE") else MINT
        label(head, LEVELS[level], 12, color).pack(side="right", padx=6)
        if self.pro or opened:
            label(row, f"{concept['name_zh']}  ·  {concept['name_en']}     /     {concept['category']}",
                  13, MINT, wraplength=585, justify="left").pack(fill="x", padx=6, pady=(2, 0))
        details = self.details[key] = label(row, "", 13, MUTED, wraplength=580, justify="left")
        details.pack(fill="x", padx=6)
        if opened:
            label(row, f"{concept['explanation']}    ·    依据  {e['reason']}", 12, BLUE,
                  wraplength=580, justify="left").pack(fill="x", padx=6, pady=3)
            keys = list(e["parameters"])
            if concept["time_scope"] != "global":
                keys[:0] = ["start", "end"]
                if len(tracks(e["concept_id"])) > 1:
                    keys.insert(2, "track")
            for field in keys:
                self.control(row, e, field)
            if not keys:
                label(row, "固定规则，勾选即可应用。", 12, MUTED).pack(anchor="w")

    def toggle(self, key):
        if not self.can_rebuild():
            return
        self.opened.symmetric_difference_update([key])
        self.rebuild()
        self.update_idletasks()
        self.reveal(self.details[key].master, top=True)

    def options(self, btn, e):
        if not self.can_rebuild():
            return
        menu = tk.Menu(btn, tearoff=0, bg=UP, fg=INK, activebackground=MINT, activeforeground=BG)

        def use(cid):
            if cid != e["concept_id"]:
                switch(self.ir, e["id"], cid)
                self.rebuild()

        for i, cid in enumerate(e["alternatives"]):
            c = CATALOG[cid]
            mark = "✓ " if cid == e["concept_id"] else "   "
            name = f"{mark}{c['name_zh']} · {c['name_en']}   /   {c['audible_effect']}   [{LEVELS[c['execution_level']]}]"
            menu.add_command(label=name + ("  推荐" if not i else ""), command=lambda k=cid: use(k))
        menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())

    def control(self, parent, e, field):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", padx=6, pady=2)
        key, cid = e["id"], e["concept_id"]
        limits = CATALOG[cid]["valid_ranges"].get(field)
        locked = field in self.ir.locked_parameters.get(key, {})
        lock = tk.BooleanVar(row, locked)
        value = setting(e, field)
        label(row, FIELDS[field], 13, INK, width=13).pack(side="left")

        def update(val):
            if locked or self.generating:
                return
            self.ir.change(key, field, val)
            self.values[key].set(True)
            self.describe()

        def reset():
            self.invalid.discard((key, field))
            if self.can_rebuild():
                update(e["defaults"][field])
                self.rebuild()

        def pin():
            if self.can_rebuild():
                self.ir.lock(key, field, lock.get())
                self.rebuild()
            else:
                lock.set(locked)

        checkbox(row, lock, "锁定", pin).pack(side="right", padx=(8, 0))
        button(row, "恢复", reset, state="disabled" if locked else "normal").pack(side="right")
        if type(value) is bool:
            var = tk.BooleanVar(row, value)
            control = checkbox(row, var, "启用", lambda: update(var.get()))
        elif isinstance(value, str):
            options = tracks(cid) if field == "track" else limits
            titles = [NAMES.get(s, s) for s in options]
            control = ttk.Combobox(row, values=titles, state="readonly", width=17)
            control.current(options.index(value))
            control.bind("<<ComboboxSelected>>", lambda _: update(options[control.current()]))
        elif field in ("density", "light", "space", "velocity", "timing"):
            var = tk.IntVar(row, value)
            control = tk.Scale(row, from_=limits[0], to=limits[1], orient="horizontal", variable=var,
                               resolution=1, bg=PANEL, fg=MINT, troughcolor=UP, activebackground=MINT,
                               highlightthickness=0, length=230, width=10, sliderlength=16,
                               command=lambda v: update(int(v)))
        else:
            is_time = field in ("start", "end")
            var = tk.StringVar(row, f"{value:.6f}".rstrip("0").rstrip(".") if is_time else str(value))
            control = tk.Entry(row, textvariable=var, bg=UP, fg=INK, insertbackground=MINT,
                               font=(FONT, -14), relief="flat", width=14)
            hint = f"0 – {self.ir.seconds:.3f} s" if is_time else f"{limits[0]} – {limits[1]}"
            label(row, hint, 12, MUTED).pack(side="right", padx=10)

            def read(*_):
                try:
                    v = float(var.get()) if is_time else int(var.get())
                    if not (0 <= v <= self.ir.seconds + .000001 if is_time else limits[0] <= v <= limits[1]):
                        raise ValueError
                except ValueError:
                    self.invalid.add((key, field))
                    control.configure(fg=RED)
                    self.describe()
                    return
                self.invalid.discard((key, field))
                control.configure(fg=INK)
                update(v)
            var.trace_add("write", read)
        control.variable = var if not isinstance(value, str) else None
        if locked:
            control.configure(state="disabled")
        control.pack(side="left")
        self.editors[key, field] = control

    def can_rebuild(self):
        if self.invalid:
            self.info.configure(text="请先修正红色参数或恢复默认值", fg=RED)
        return not self.invalid and not self.generating

    def reveal(self, widget, top=False):
        if not str(widget).startswith(str(self.cards) + "."):
            return
        y = widget.winfo_rooty() - self.cards.winfo_rooty()
        offset = self.scroll.canvasy(0)
        if top or y < offset or y + widget.winfo_height() > offset + self.scroll.winfo_height():
            self.scroll.yview_moveto(max(0, y - 5) / max(1, self.cards.winfo_height()))


def ruler(canvas, ir, events, selected, cues):
    canvas.delete("all")
    w = canvas.winfo_width()
    if not ir or w < 200:
        return
    def x(t):
        return 68 + min(1, max(0, t / ir.seconds)) * (w - 92)

    def text(t, y, s, color=MUTED, anchor="w"):
        canvas.create_text(t, y, text=s, fill=color, anchor=anchor, font=(FONT, -12))

    step = max(1, round(ir.bars * 48 / (w-92)))
    text(10, 14, "小节")
    for i in range(ir.bars):
        xx = x(i * 240 / ir.bpm)
        canvas.create_line(xx, 24, xx, 92, fill="#343940")
        if i % step == 0:
            text(xx, 14, str(i+1))
    for name, y in (("画面", 34), ("音乐", 58), ("声部", 82)):
        text(10, y, name)
        canvas.create_line(68, y, w-24, y, fill=UP, width=14)
    for item in ir.narrative_events:
        if item.get("end") is not None:
            a, b = x(item["start"]), x(item["end"])
            canvas.create_rectangle(a, 26, b, 42, fill="#345176", outline="")
            if b-a >= 42:
                text(a+4, 34, "对白" if item["kind"] == "dialogue" else "情绪", INK)
    for e in events:
        a, b = x(e["start"]), x(e["end"])
        cid = e["concept_id"]
        if cid == "dialogue_underscoring":
            canvas.create_rectangle(a, 76, b, 88, fill="#304655", outline="")
            if b-a > 72:
                text(a+4, 82, f"力度 ≤ {e['parameters']['velocity']}", BLUE)
            continue
        color = GOLD if cid in SILENCES else MINT
        canvas.create_rectangle(a, 51, max(a+3, b), 65, fill=color, outline="")
        if b-a > 35:
            text(a+3, 58, CATALOG[cid]["name_zh"], BG)
        if cid == "hit_point":
            text(a+6, 34, "重音", MINT)
    for role, op, n in cues:
        if isinstance(n, int):
            text(x((n-1)*240/ir.bpm), 82, NAMES[role].split()[0] + {"enter":"进","exit":"退"}.get(op, "限"), BLUE, "center")
    for m in ir.time_markers:
        xx = x(m["target_seconds"])
        color = GOLD if m["target_seconds"] == selected else BLUE
        canvas.create_line(xx, 23, xx, 93, fill=color, width=2)
        text(xx, 101, f"{m['target_seconds']:g}s", color, "center")
    if not ir.time_markers:
        text(68, 101, "0 s")
        text(w-24, 101, f"{ir.seconds:.2f} s", MUTED, "e")
