"""Concorde desktop study. No web server, account, or network calls."""

import os, sys, time, tempfile, tkinter as tk
from tkinter import filedialog, ttk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from copy import deepcopy
import audio
from session import NAMES, starter, RequestIssue
from assistant_engine import compose
from viewport import Roll, clamp

BG = "#131417"
PANEL = "#1b1d21"
UP = "#272a31"
EDGE = "#34373f"
INK = "#edf0f6"
MUTED = "#9ba2af"
MINT = "#7de3c2"
RED = "#ff8998"
COLORS = ("#acbaff", "#74d7c2")
DARK = ("#333952", "#20403d")
MAC = sys.platform == "darwin"
FONT = "Helvetica Neue" if MAC else "Segoe UI"
MONO = "Menlo" if MAC else "Consolas"
MOD = "⌘" if MAC else "Ctrl+"
TRACKS = ("Motif", "Counterpoint")


def pitch(p):
    return "C C♯ D D♯ E F F♯ G G♯ A A♯ B".split()[p % 12] + str(p // 12 - 1)


class Desk:
    def __init__(self, root):
        self.root = root
        root.title("Concorde 0.3   /   First Light")
        root.geometry(
            f"{min(1350, root.winfo_screenwidth() - 64)}x{min(830, root.winfo_screenheight() - 100)}"
        )
        root.minsize(1020, 650)
        root.configure(bg=BG)
        self.c = c = tk.Canvas(root, bg=BG, highlightthickness=0)
        c.pack(fill="both", expand=True)
        self.doc = starter()
        self.preview = None
        self.before = False
        self.role = 1
        self.span = (0, 16)
        self.sel = None
        self.past = []
        self.redos = []
        self.status = "就绪"
        self.message = ""
        self.inline = False
        self.modern = True
        self.busy = False
        self.bpm = 108
        self.head = 0
        self.running = False
        self.mute = [False, False]
        self.loop = False
        self.player = audio.Output()
        self.tmp = tempfile.TemporaryDirectory()
        self.pool = ThreadPoolExecutor(1)
        self.render_pool = ThreadPoolExecutor(1)
        self.render_job = None
        self.stamp = None
        self.buttons = []
        self.drag = None
        self.pro = False
        self.roll = Roll()
        self.fit(redraw=False)
        self.future = None
        self.previous_view = None
        self.splitter = 0
        # Dedicated widgets have native hit-testing, focus and keyboard activation.
        style = ttk.Style(root)
        style.theme_use("clam")
        for key, base, hover, foreground in [
            ("Keep", MINT, "#a0ead5", BG),
            ("Drop", UP, "#393e49", INK),
        ]:
            style.configure(
                key + ".TButton",
                font=(FONT, -13, "bold"),
                foreground=foreground,
                background=base,
                bordercolor=base,
                lightcolor=base,
                darkcolor=base,
                focuscolor=foreground,
            )
            style.map(
                key + ".TButton", background=[("pressed", hover), ("active", hover)]
            )
        self.keep = ttk.Button(
            root, text="采纳改稿", style="Keep.TButton", command=self.accept
        )
        self.drop = ttk.Button(
            root, text="放弃改稿", style="Drop.TButton", command=self.cancel
        )
        for widget in [self.keep, self.drop]:
            widget.bind("<Return>", lambda e: (e.widget.invoke(), "break")[1])
        self.closed = False
        self.history = ""
        self.entry = tk.Entry(
            root,
            font=(FONT, -14),
            fg=INK,
            bg=UP,
            insertbackground=MINT,
            relief="flat",
            highlightthickness=0,
            selectbackground="#425272",
        )
        self.entry.insert(0, "让低声部晚一拍进入，做倒影")
        self.entry.bind("<Return>", lambda e: self.send())
        c.bind("<Configure>", self.draw)
        c.bind("<ButtonPress-1>", self.click)
        c.bind("<B1-Motion>", self.motion)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Motion>", self.hover)
        root.bind("<Escape>", lambda e: self.cancel())
        c.bind("<MouseWheel>", self.wheel)
        c.bind("<Shift-MouseWheel>", lambda e: self.wheel(e, "pan"))
        c.bind("<Alt-MouseWheel>", lambda e: self.wheel(e, "pitch"))
        for mod in ["Control", "Command"] if MAC else ["Control"]:
            c.bind("<" + mod + "-MouseWheel>", lambda e: self.wheel(e, "time"))
        mod = "Command" if MAC else "Control"
        for key, change in [("equal", 1), ("plus", 1), ("minus", -1), ("0", 0)]:
            root.bind(
                "<" + mod + "-" + key + ">",
                lambda e, d=change: self.zoom("time", d) if d else self.fit(),
            )
        root.bind("<" + mod + "-Shift-Z>", lambda e: self.undo(True))
        root.bind("<space>", lambda e: self.play() if e.widget != self.entry else None)
        root.bind(
            "<Up>", lambda e: self.transpose(1) if e.widget != self.entry else None
        )
        root.bind(
            "<Down>", lambda e: self.transpose(-1) if e.widget != self.entry else None
        )
        for key, fn in [
            ("k", self.focus),
            ("z", self.undo),
            ("y", lambda: self.undo(True)),
            ("Return", self.accept),
            ("e", lambda: self.export("mid")),
        ]:
            root.bind(
                "<" + ("Command" if MAC else "Control") + "-" + key + ">",
                lambda e, f=fn: f(),
            )
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def close(self):
        self.closed = True
        self.future = None
        self.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.render_pool.shutdown(wait=True, cancel_futures=True)
        self.tmp.cleanup()
        self.root.destroy()

    def active(self):
        return self.preview if self.preview and not self.before else self.doc

    def rect(self, x, y, w, h, color, stroke="", r=0):
        if r:
            self.c.create_polygon(
                x + r,
                y,
                x + w - r,
                y,
                x + w,
                y,
                x + w,
                y + r,
                x + w,
                y + h - r,
                x + w,
                y + h,
                x + w - r,
                y + h,
                x + r,
                y + h,
                x,
                y + h,
                x,
                y + h - r,
                x,
                y + r,
                x,
                y,
                smooth=True,
                splinesteps=12,
                fill=color,
                outline=stroke,
            )
        else:
            self.c.create_rectangle(x, y, x + w, y + h, fill=color, outline=stroke)

    def txt(
        self, x, y, s, color=INK, size=12, bold=False, anchor="w", mono=False, width=0
    ):
        return self.c.create_text(
            x,
            y,
            text=s,
            fill=color,
            anchor=anchor,
            width=width,
            font=(MONO if mono else FONT, -size, "bold" if bold else "normal"),
        )

    def button(self, x, y, w, h, title, fn, fill=UP, fg=INK, size=12):
        self.rect(x, y, w, h, fill, r=5)
        self.txt(x + w / 2, y + h / 2, title, fg, size, True, "center")
        self.buttons.append((x, y, x + w, y + h, fn))

    def draw(self, event=None):
        c = self.c
        c.delete("all")
        self.buttons = []
        W, H = c.winfo_width(), c.winfo_height()
        if W < 800:
            return
        self.split = S = W - 295
        self.left = L = 145
        self.w = w = (S - L) / 16
        self.height = H
        active = self.active()
        role = NAMES[self.role]
        color = COLORS[self.role]
        self.rect(0, 0, W, 55, PANEL)
        self.rect(0, 54, W, 1, EDGE)
        for j, h in enumerate([7, 15, 24, 16, 9, 17, 6]):
            self.rect(17 + j * 4, 27 - h / 2, 2, h, MINT)
        self.txt(55, 26, "Concorde", INK, 17, True)
        if W > 1120:
            self.txt(155, 27, "/   First Light", MUTED, 13)
        x = (S - 362) / 2 + 55
        self.button(x, 12, 35, 30, "|◀", self.rewind)
        self.button(
            x + 40, 12, 46, 30, "Ⅱ" if self.running else "▶", self.play, MINT, BG, 15
        )
        self.button(x + 91, 12, 35, 30, "■", self.rewind)
        self.button(
            x + 131,
            12,
            55,
            30,
            "LOOP",
            self.toggle_loop,
            UP,
            MINT if self.loop else MUTED,
            10,
        )
        self.rect(x + 198, 10, 193, 34, BG, r=5)
        self.clock = self.txt(x + 209, 27, self.position(), INK, 13, True, mono=True)
        self.button(x + 279, 15, 20, 24, "−", lambda: self.tempo(-4), BG, MUTED)
        self.txt(x + 301, 27, str(self.bpm) + " BPM", MINT, 11, True, mono=True)
        self.button(x + 369, 15, 20, 24, "+", lambda: self.tempo(4), BG, MUTED)
        self.button(
            W - 280, 13, 55, 28, "撤销", self.undo, UP, INK if self.past else MUTED
        )
        self.button(
            W - 220,
            13,
            55,
            28,
            "重做",
            lambda: self.undo(True),
            UP,
            INK if self.redos else MUTED,
        )
        self.button(W - 149, 13, 62, 28, "MIDI ↓", lambda: self.export("mid"))
        self.button(W - 81, 13, 62, 28, "WAV ↓", lambda: self.export("wav"))
        self.rect(0, 55, S, 28, PANEL)
        self.txt(15, 69, "TRACKS    02", MUTED, 11, True)
        for i in range(16):
            x = L + i * w
            self.rect(x, 83, 1, 128, EDGE if i % 4 == 0 else "#202228")
            if not i % 4:
                self.txt(x + 5, 69, str(i // 4 + 1), INK, 11, True)
        for j, r in enumerate(NAMES):
            h = 64 - self.splitter // 2
            y = 83 + j * h
            col = COLORS[j]
            ns = active[r]
            self.rect(0, y, L, h, UP if j == self.role else PANEL)
            self.rect(0, y, 3, h, col if j == self.role else PANEL)
            if h >= 55:
                self.txt(13, y + 19, "0" + str(j + 1), col, 11, True, mono=True)
            self.txt(37, y + 19, TRACKS[j], INK, 13, True)
            self.button(
                12,
                y + (33 if h >= 55 else 7),
                25,
                20,
                "M",
                lambda i=j: self.muting(i),
                col if self.mute[j] else EDGE,
                BG if self.mute[j] else INK,
                10,
            )
            if h >= 55:
                self.txt(47, y + 43, ("Felt piano", "Glass keys")[j], MUTED, 11)
            for b in range(4):
                x = L + w * 4 * b
                self.rect(
                    x + 2,
                    y + 4,
                    w * 4 - 4,
                    h - 8,
                    DARK[j] if not self.mute[j] else UP,
                    col if j == self.role else "",
                    5,
                )
                if h >= 55:
                    self.txt(
                        x + 10,
                        y + 16,
                        ("Theme", "Answer")[j] + f"  /  0{b + 1}",
                        col,
                        10,
                        True,
                    )
            high = max(n[3] for n in ns)
            lo = min(n[3] for n in ns)
            for n in ns:
                self.rect(
                    L + n[1] * w + 4,
                    y
                    + h
                    - 11
                    - (h - (38 if h >= 55 else 20)) * (n[3] - lo) / max(1, high - lo),
                    w - 8,
                    3,
                    col if not self.mute[j] else MUTED,
                )
            self.rect(0, y + h - 1, S, 1, EDGE)
        self.draw_roll(active, role, color, W, H)
        a, b = self.span
        top, bot = self.top, self.bottom
        self.rect(S, 55, 295, H - 79, PANEL)
        self.rect(S, 55, 1, H - 79, EDGE)
        self.txt(S + 18, 79, "✦", MINT, 19)
        self.txt(S + 43, 78, "Composer", INK, 14, True)
        for j, name in enumerate(["普通", "专业"]):
            on = self.pro == bool(j)
            self.button(
                S + 138 + j * 69,
                64,
                66,
                29,
                name,
                lambda j=j: self.set_mode(bool(j)),
                MINT if on else UP,
                BG if on else MUTED,
                12,
            )
        self.button(
            W - 101,
            114,
            83,
            26,
            "现代音乐" if self.modern else "基础四项",
            self.style,
            UP,
            MINT,
            11,
        )
        self.rect(S, 101, 295, 1, EDGE)
        self.txt(S + 18, 128, "CONTEXT", MUTED, 10, True)
        self.txt(
            S + 18, 153, TRACKS[self.role] + f"   /   Beat {a + 1}–{b}", color, 14, True
        )
        if self.preview:
            self.txt(S + 18, 190, self.history[:16], INK, 14, True, width=254)
            self.txt(S + 18, 222, self.message, MUTED, 13, anchor="nw", width=254)
            changed = [
                (n, old)
                for n, old in zip(self.preview[role], self.doc[role])
                if n != old
            ]
            self.txt(S + 18, 293, f"改动  ·  {len(changed)} 个音符", color, 12, True)
            for i, (n, old) in enumerate(changed[: min(4, (H - 495) // 28)]):
                self.txt(S + 18, 322 + i * 28, f"第 {n[1] + 1} 拍", MUTED, 12)
                self.txt(
                    S + 120,
                    322 + i * 28,
                    f"{pitch(old[3])}   →   {pitch(n[3])}",
                    INK,
                    13,
                    True,
                )
            self.txt(
                S + 18,
                H - 204,
                "当前试听  ·  " + ("A 原版" if self.before else "B 改稿"),
                MUTED,
                12,
            )
            for j, (title, original) in enumerate(
                [("A  原版", True), ("B  改稿", False)]
            ):
                on = self.before == original
                self.button(
                    S + 18 + 132 * j,
                    H - 181,
                    126,
                    32,
                    title,
                    lambda original=original: self.compare(original),
                    DARK[1] if on else UP,
                    MINT if on else INK,
                )
            self.drop.place(x=S + 18, y=H - 128, width=119, height=38)
            self.keep.place(x=S + 146, y=H - 128, width=131, height=38)
            self.drop.lift()
            self.keep.lift()
            self.txt(
                S + 18, H - 63, "Esc 放弃    ·    " + MOD + "↵ 采纳 B 版", MUTED, 11
            )
        else:
            self.keep.place_forget()
            self.drop.place_forget()
            self.txt(
                S + 18,
                192,
                "先试听，再采纳" if self.pro else "一次改写，直接应用",
                INK,
                16,
                True,
            )
            self.txt(
                S + 18,
                219,
                "拖动标尺框选拍位，或拖动音符改音高。\n选中后用上下键微调。",
                MUTED,
                12,
                anchor="nw",
            )
            self.txt(S + 18, 281, "QUICK EDITS", MUTED, 10, True)
            for i, title in enumerate(
                [
                    "晚一拍模仿",
                    "把低声部改为倒影",
                    "最高点只碰一次小二度",
                    "将当前声部逆行",
                ]
            ):
                self.button(
                    S + 18,
                    297 + i * 35,
                    259,
                    29,
                    "↗   " + title,
                    lambda t=title: self.send(t),
                    "#25282e",
                    INK,
                    12,
                )
            self.txt(
                S + 18,
                453,
                self.message,
                RED if self.status == "原稿已保留" else MINT,
                12,
                anchor="nw",
                width=254,
            )
        if self.preview:
            self.entry.place_forget()
        elif self.busy:
            self.entry.place_forget()
            self.button(S + 18, H - 103, 259, 35, "取消改写   Esc", self.cancel)
        else:
            x, y, boxw = (
                (L + 25, top + 33, min(470, S - L - 50))
                if self.inline
                else (S + 14, H - 137, 267)
            )
            self.rect(x, y, boxw, 94, UP, MINT if self.inline else "#484e57", 9)
            self.entry.place(x=x + 11, y=y + 10, width=boxw - 22, height=30)
            self.txt(
                x + 13,
                y + 67,
                ("本地模型" if os.getenv("CONCORDE_OLLAMA_MODEL") else "本地规则")
                + "  ·  "
                + MOD
                + "K",
                MUTED,
                11,
            )
            self.button(
                x + boxw - 54,
                y + 52,
                41,
                29,
                "…" if self.busy else "↑",
                self.send,
                MINT,
                BG,
                17,
            )
        self.rect(0, H - 24, W, 24, "#202328")
        self.txt(12, H - 12, "●   " + self.status, MINT, 11)
        self.txt(
            W - 14,
            H - 12,
            "C MAJOR     /     4 BARS     /     LOCAL ENGINE",
            MUTED,
            10,
            anchor="e",
            mono=True,
        )
        self.cursor = c.create_line(L, 69, L, 211, fill="#f0f1f5", width=1)
        self.roll_cursor = c.create_line(
            L, self.top - 23, L, bot, fill="#f0f1f5", width=1
        )
        self.update_head()

    @property
    def divider(self):
        return 211 - self.splitter

    def fit(self, redraw=True):
        pitches = [
            n[3] for d in (self.doc, self.preview) if d for n in d[NAMES[self.role]]
        ]
        self.roll.fit(pitches)
        if redraw:
            self.draw()

    def beat_at(self, x):
        return self.roll.left + clamp(
            int((x - self.left) / self.cell), 0, self.roll.beats - 1
        )

    def pan(self, dx=0, dy=0):
        self.roll.pan(dx, dy)
        self.draw()

    def zoom(self, axis, step, at=None):
        if at is None:
            note = next(
                (n for n in self.active()[NAMES[self.role]] if n[0] == self.sel), None
            )
            at = 0.5
            if note:
                at = (
                    (note[1] + 0.5 - self.roll.left) / self.roll.beats
                    if axis == "time"
                    else (self.roll.high - note[3] + 0.5) / self.roll.rows
                )
        self.roll.zoom(axis, step, at)
        self.draw()

    def wheel(self, e, kind="scroll"):
        if (
            not self.top - 23 <= e.y < self.height - 24
            or e.x >= self.split
            or not e.delta
        ):
            return
        direction = 1 if e.delta > 0 else -1
        if kind == "time":
            self.zoom("time", direction, (e.x - self.left) / (self.split - self.left))
        elif kind == "pitch":
            self.zoom("pitch", direction, (e.y - self.top) / (self.bottom - self.top))
        elif kind == "pan":
            self.pan(dx=-direction)
        else:
            self.pan(dy=direction)
        return "break"

    def draw_roll(self, active, role, color, W, H):
        S, L = self.split, self.left
        c = self.c
        v = self.roll
        self.cell = w = (S - L) / v.beats
        bar = self.divider
        self.top = top = bar + 66
        self.bottom = bot = H - 90
        self.rh = rh = (bot - top) / v.rows
        self.lo, self.hi = v.low, v.high
        # The thin strip above the arrangement shows the time window.
        self.rect(L, 79, S - L, 3, EDGE)
        self.rect(L + v.left * self.w, 79, v.beats * self.w, 3, color)
        self.rect(0, bar, S, 43, PANEL)
        self.rect(S / 2 - 25, bar + 1, 50, 3, "#565c68", r=1)
        self.txt(12, bar + 23, "Piano Roll", INK, 13, True)
        self.button(94, bar + 10, 42, 26, "适配", self.fit)
        for i, (axis, text) in enumerate(
            [("time", f"时间 {v.beats} 拍"), ("pitch", f"音高 {v.rows} 键")]
        ):
            x = L + i * 143
            self.button(x, bar + 10, 24, 26, "−", lambda k=axis: self.zoom(k, -1))
            self.txt(x + 67, bar + 23, text, MUTED, 11, True, "center")
            self.button(x + 109, bar + 10, 24, 26, "+", lambda k=axis: self.zoom(k, 1))
        if self.sel:
            self.button(
                S - 262,
                bar + 10,
                62,
                26,
                "解锁" if self.locked(self.sel) else "锁音高",
                self.toggle_lock,
            )
        self.button(S - 192, bar + 10, 60, 26, "全选", self.all)
        self.button(S - 123, bar + 10, 109, 26, MOD + "K   改写", self.focus, UP, MINT)
        self.rect(0, top - 23, S, 23, "#202227")
        self.button(7, top - 22, 26, 21, "‹", lambda: self.pan(dx=-1), UP, INK, 15)
        self.button(110, top - 22, 26, 21, "›", lambda: self.pan(dx=1), UP, INK, 15)
        self.txt(72, top - 12, f"{v.left + 1}–{v.right} 拍", color, 11, False, "center")
        for p in range(v.low, v.high + 1):
            y = top + (v.high - p) * rh
            black = p % 12 in (1, 3, 6, 8, 10)
            self.rect(0, y, L, rh - 0.6, "#252830" if black else "#393d46")
            if black:
                self.rect(0, y, 89, rh - 0.6, "#101115")
            if p % 12 == 0 or rh >= 16 or (not black and rh >= 11):
                self.txt(
                    L - 10,
                    y + rh / 2,
                    pitch(p),
                    INK if p % 12 == 0 else MUTED,
                    10,
                    anchor="e",
                )
            self.rect(L, y, S - L, rh - 0.6, "#17181c" if black else "#1e2025")
        for i in range(v.left, v.right):
            x = L + (i - v.left) * w
            self.txt(
                x + 6,
                top - 12,
                f"{i // 4 + 1}.{i % 4 + 1}",
                INK if i % 4 == 0 else MUTED,
                10,
                mono=True,
            )
            if self.span[0] <= i < self.span[1]:
                self.rect(x, top - 23, w, 2, color)
            else:
                c.create_rectangle(
                    x, top, x + w, bot, stipple="gray50", fill="#0b0b0d", outline=""
                )
            self.rect(x, top, 1, bot - top, "#454852" if i % 4 == 0 else "#2b2e35")
            if v.beats <= 8:
                for j in (1, 2, 3):
                    self.rect(x + j * w / 4, top, 1, bot - top, "#24262c")
        self.rect(0, bot, S, 66, PANEL)
        self.rect(0, bot, S, 1, EDGE)
        self.txt(12, bot + 15, "VELOCITY", MUTED, 10, True)
        self.button(8, bot + 29, 29, 24, "↓", lambda: self.pan(dy=-2))
        self.button(105, bot + 29, 29, 24, "↑", lambda: self.pan(dy=2))
        self.txt(
            71, bot + 41, pitch(v.low) + "–" + pitch(v.high), MUTED, 10, False, "center"
        )

        def visible(notes):
            for n in notes:
                if v.left <= n[1] < v.right and v.low <= n[3] <= v.high:
                    yield n, L + (n[1] - v.left) * w + 1, top + (v.high - n[3]) * rh

        for n, x, y in visible(active[NAMES[1 - self.role]]):
            self.rect(x + 1, y + 2, w - 4, rh - 4, "#3b414a", r=2)
        for n, x, y in visible(self.doc[role]):
            if n not in active[role]:
                self.rect(x, y + 1, w - 3, rh - 2, "#663942", r=2)
                self.rect(x, y + rh / 2, w - 3, 1, RED)
        for n, x, y in visible(active[role]):
            fc = MINT if n not in self.doc[role] else color
            self.rect(x, y + 1, w - 3, rh - 2, INK if self.sel == n[0] else fc, r=2)
            if rh >= 12:
                self.txt(x + 4, y + rh / 2, pitch(n[3]), BG, 10, True)
            if self.locked(n[0]):
                self.rect(x + w - 10, y + 4, 4, 4, BG)
        for n in active[role]:
            if not v.left <= n[1] < v.right:
                continue
            x = L + (n[1] - v.left) * w + 6
            y = bot + 60 - n[4] * 0.43
            self.rect(x - 1, y, 2, bot + 60 - y, color)
            c.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline="")
            if n[0] == self.sel and w > 36:
                self.txt(x + 6, bot + 15, str(n[4]), INK, 10)

    def position(self):
        return f"{int(self.head) // 4 + 1:02} . {int(self.head) % 4 + 1:02}"

    def update_head(self):
        x = self.left + self.head * self.w
        self.c.coords(self.cursor, x, 69, x, self.divider)
        x = self.left + (self.head - self.roll.left) * self.cell
        self.c.coords(self.roll_cursor, x, self.top - 23, x, self.bottom)
        self.c.itemconfigure(
            self.roll_cursor,
            state="normal" if self.left <= x < self.split else "hidden",
        )
        self.c.itemconfig(self.clock, text=self.position())

    def hit(self, e):
        return next(
            (
                f
                for x, y, r, b, f in reversed(self.buttons)
                if x <= e.x < r and y <= e.y < b
            ),
            None,
        )

    def hover(self, e):
        cursor = "hand2" if self.hit(e) else ""
        if e.x < self.split and self.divider - 2 <= e.y < self.divider + 5:
            cursor = "sb_v_double_arrow"
        self.c.config(cursor=cursor)

    def click(self, e):
        self.drag = None
        fn = self.hit(e)
        if fn:
            fn()
            return
        self.c.focus_set()
        if self.inline:
            self.inline = False
            self.draw()
            return
        if e.x >= self.split or self.busy:
            return
        if self.divider - 2 <= e.y < self.divider + 5:
            self.drag = ("resize", e.y, self.splitter)
            return
        if 83 <= e.y < self.divider - 2:
            if not self.preview:
                self.role = int((e.y - 83) // (64 - self.splitter // 2))
                self.sel = None
                self.fit()
            return
        if self.left <= e.x < self.split and 55 <= e.y < 83:
            self.stop()
            t = int((e.x - self.left) / self.w)
            self.head = t
            self.roll.pan(dx=t - self.roll.left - self.roll.beats // 2)
            self.drag = ("overview", t)
            self.draw()
            return
        if not self.left <= e.x < self.split:
            return
        t = self.beat_at(e.x)
        if self.top - 23 <= e.y < self.top:
            self.stop()
            self.head = t
            self.drag = ("area", t)
            self.draw()
            return
        if self.preview:
            return
        n = next((n for n in self.doc[NAMES[self.role]] if n[1] == t), None)
        if n and self.top <= e.y < self.height - 24:
            if e.y < self.bottom and not self.lo <= n[3] <= self.hi:
                return
            self.sel = n[0]
            self.drag = ("pitch" if e.y < self.bottom else "velocity", t)
            self.down_y = e.y
            self.draw()

    def motion(self, e):
        if not self.drag:
            return
        kind = self.drag[0]
        if kind == "resize":
            self.splitter = 2 * (clamp(self.drag[2] + self.drag[1] - e.y, 0, 64) // 2)
            self.draw()
        elif kind in ("area", "overview") and not self.preview:
            t = (
                self.beat_at(e.x)
                if kind == "area"
                else clamp(int((e.x - self.left) / self.w), 0, 15)
            )
            a = self.drag[1]
            self.span = (min(t, a), max(t, a) + 1)
            self.draw()

    def release(self, e):
        if (
            self.drag
            and self.drag[0] in ("pitch", "velocity")
            and (self.drag[0] == "velocity" or abs(e.y - self.down_y) > 3)
        ):
            if self.drag[0] == "pitch":
                self.edit(
                    3,
                    max(
                        self.lo, min(self.hi, self.hi - int((e.y - self.top) / self.rh))
                    ),
                )
            else:
                self.edit(4, max(1, min(127, round((self.bottom + 60 - e.y) / 0.43))))
        self.drag = None

    def all(self):
        if not self.preview and not self.busy:
            self.span = (0, 16)
            self.draw()

    def focus(self):
        if not self.preview and not self.busy:
            self.inline = True
            self.draw()
            self.entry.focus_set()
            self.entry.selection_range(0, "end")

    def style(self):
        if not self.preview and not self.busy:
            self.modern = not self.modern
            self.draw()

    def locked(self, ident):
        return any(
            x["id"] == ident and x["field"] == "pitch" for x in self.doc["locks"]
        )

    def toggle_lock(self):
        if not self.sel or self.preview or self.busy:
            return
        d = deepcopy(self.doc)
        if self.locked(self.sel):
            d["locks"] = [
                x for x in d["locks"] if x["field"] != "pitch" or x["id"] != self.sel
            ]
        else:
            d["locks"].append(
                {
                    "id": self.sel,
                    "field": "pitch",
                    "value": next(
                        n[3] for n in d[NAMES[self.role]] if n[0] == self.sel
                    ),
                }
            )
        self.commit(d)

    def transpose(self, k):
        for n in self.doc[NAMES[self.role]]:
            if self.sel == n[0]:
                self.edit(3, max(36, min(84, n[3] + k)))
                break

    def edit(self, index, value):
        if self.preview or self.busy:
            return
        if any(
            x["id"] == self.sel
            and x["field"] == ("pitch" if index == 3 else "velocity")
            for x in self.doc["locks"]
        ):
            self.status = "字段已锁定"
            self.draw()
            return
        d = deepcopy(self.doc)
        for n in d[NAMES[self.role]]:
            if n[0] == self.sel:
                n[index] = value
        if d != self.doc:
            self.commit(d)

    def commit(self, d, status="已编辑"):
        self.stop()
        self.past.append(self.doc)
        self.redos.clear()
        self.doc = d
        self.status = status
        self.draw()

    def undo(self, redo=False):
        a, b = (self.redos, self.past) if redo else (self.past, self.redos)
        if a and not self.preview and not self.busy:
            self.stop()
            b.append(self.doc)
            self.doc = a.pop()
            self.message = ""
            self.status = "已重做" if redo else "已撤销"
            self.draw()

    def set_mode(self, pro):
        if pro == self.pro:
            return
        if self.preview or self.busy:
            self.status = (
                "请先采纳或放弃改稿" if self.preview else "请等待改写或按 Esc 取消"
            )
        else:
            self.pro = pro
            self.status = (
                "专业模式 · 先试听后采纳" if pro else "普通模式 · 直接应用，可撤销"
            )
            self.message = ""
        self.draw()

    def send(self, text=None):
        if self.preview or self.busy:
            return
        self.history = text or self.entry.get()
        self.inline = False
        self.c.focus_set()
        self.busy = True
        self.status = "正在改写…"
        self.message = ""
        self.draw()
        original = self.doc
        f = self.pool.submit(
            compose,
            original,
            self.history,
            NAMES[self.role],
            self.span,
            self.modern,
            self.pro,
        )
        self.future = f

        def done():
            if self.closed or self.future is not f:
                return
            if not f.done():
                self.root.after(40, done)
                return
            self.busy = False
            self.future = None
            try:
                edit = f.result()
            except RequestIssue as ex:
                self.message = str(ex)
                self.status = "原稿已保留"
            except Exception:
                self.message = "暂时无法完成这次改写。请稍后重试。"
                self.status = "原稿已保留"
            else:
                if original != self.doc:
                    self.status = "乐谱已更改，请重新提交"
                    self.draw()
                    return
                self.stop()
                self.previous_view = (
                    self.role,
                    self.sel,
                    self.head,
                    deepcopy(self.roll),
                )
                self.role = NAMES.index(edit.role)
                self.sel = None
                self.before = False
                self.preview = edit.score
                self.message = edit.summary
                self.head = self.span[0]
                first = next(
                    n for n in edit.score[edit.role] if n not in original[edit.role]
                )
                self.roll.reveal(first[1], first[3])
                if not self.pro:
                    self.accept()
                    return
                self.status = "改稿待确认"
            self.draw()

        done()

    def accept(self):
        if not self.preview:
            return
        candidate = self.preview
        self.preview = self.previous_view = None
        self.before = False
        self.c.focus_set()
        self.message = "已采纳改稿，可撤销。" if self.pro else "已应用，可撤销。"
        self.head = self.span[0]
        self.commit(candidate, self.message)

    def cancel(self):
        if self.inline:
            self.inline = False
            self.c.focus_set()
            self.draw()
            return
        if not self.busy and self.preview is None:
            return
        if self.future:
            self.future.cancel()
        self.future = None
        self.busy = self.before = False
        self.preview = None
        if self.previous_view:
            self.stop()
            self.role, self.sel, self.head, self.roll = self.previous_view
            self.previous_view = None
        self.status = "已放弃改稿，保留原版"
        self.message = self.status
        self.c.focus_set()
        self.draw()

    def compare(self, original):
        if not self.preview:
            return
        self.stop()
        self.before = original
        self.head = self.span[0]
        self.play()

    def tempo(self, k):
        self.stop()
        self.bpm = max(50, min(190, self.bpm + k))
        self.draw()

    def muting(self, i):
        self.stop()
        self.mute[i] = not self.mute[i]
        self.draw()

    def toggle_loop(self):
        self.loop = not self.loop
        self.draw()

    def rewind(self):
        self.stop()
        self.head = 0
        self.draw()

    def stop(self):
        self.stamp = None
        if self.render_job:
            self.render_job.cancel()
        self.render_job = None
        try:
            self.player.stop()
        except (OSError, RuntimeError, TimeoutError):
            pass
        self.running = False
        self.head = int(self.head)
        if self.status in ("播放中", "准备试听…"):
            self.status = "已暂停"
        if self.head >= 16:
            self.head = 0

    def play(self):
        if self.running:
            self.stop()
            self.draw()
            return
        start = int(self.head)
        self.status = "准备试听…"
        self.running = True
        self.draw()
        path = Path(self.tmp.name) / "preview.wav"
        f = self.render_pool.submit(
            audio.render, path, self.active(), self.bpm, self.mute.copy(), start
        )
        self.render_job = f

        def ready():
            if self.closed or self.render_job is not f:
                return
            if not f.done():
                self.root.after(20, ready)
                return
            self.render_job = None
            try:
                f.result()
                self.player.start(path, False)
            except Exception:
                self.running = False
                self.status = "无法播放，请检查音频设备。"
                self.draw()
                return
            self.status = "播放中"
            self.draw()
            stamp = self.stamp = time.monotonic()

            def step():
                if self.closed or self.stamp != stamp:
                    return
                self.head = start + (time.monotonic() - stamp) * self.bpm / 60
                if self.head >= 16:
                    self.rewind()
                    if self.loop:
                        self.play()
                    return
                self.update_head()
                self.root.after(25, step)

            step()

        ready()

    def export(self, kind):
        dest = filedialog.asksaveasfilename(
            defaultextension="." + kind,
            initialfile="First Light." + kind,
            filetypes=[(kind.upper(), "*." + kind)],
        )
        if not dest:
            return
        try:
            if kind == "mid":
                audio.midi(Path(dest), self.active(), self.bpm)
            else:
                audio.render(Path(dest), self.active(), self.bpm, self.mute)
            self.status = "已导出 " + Path(dest).name
        except Exception:
            self.status = "导出失败，请检查保存位置。"
        self.draw()


if __name__ == "__main__":
    root = tk.Tk()
    Desk(root)
    root.mainloop()
