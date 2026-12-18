"""Concorde desktop study. No web server, account, or network calls."""

import sys, time, tempfile, tkinter as tk
from tkinter import filedialog
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from copy import deepcopy
import audio
from session import NAMES, starter, make_proposal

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
        root.title("Concorde   /   First Light")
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
        self.buttons = []
        self.drag = None
        self.info = []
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
        self.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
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
            self.rect(x, 83, 1, 129, EDGE if i % 4 == 0 else "#202228")
            if not i % 4:
                self.txt(x + 5, 69, str(i // 4 + 1), INK, 11, True)
        for j, r in enumerate(NAMES):
            y = 83 + j * 64
            col = COLORS[j]
            ns = active[r]
            self.rect(0, y, L, 64, UP if j == self.role else PANEL)
            self.rect(0, y, 3, 64, col if j == self.role else PANEL)
            self.txt(13, y + 19, "0" + str(j + 1), col, 11, True, mono=True)
            self.txt(37, y + 19, TRACKS[j], INK, 13, True)
            self.button(
                12,
                y + 33,
                25,
                20,
                "M",
                lambda i=j: self.muting(i),
                col if self.mute[j] else EDGE,
                BG if self.mute[j] else INK,
                10,
            )
            self.txt(47, y + 43, ("Felt piano", "Glass keys")[j], MUTED, 11)
            for b in range(4):
                x = L + w * 4 * b
                self.rect(
                    x + 2,
                    y + 4,
                    w * 4 - 4,
                    56,
                    DARK[j] if not self.mute[j] else UP,
                    col if j == self.role else "",
                    5,
                )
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
                    y + 51 - 24 * (n[3] - lo) / max(1, high - lo),
                    w - 8,
                    3,
                    col if not self.mute[j] else MUTED,
                )
            self.rect(0, y + 63, S, 1, EDGE)
        self.rect(0, 211, S, 40, PANEL)
        self.txt(14, 231, "Piano Roll", INK, 14, True)
        self.txt(L, 231, TRACKS[self.role], color, 12, True)
        if self.sel:
            n = next((n for n in active[role] if n[0] == self.sel), None)
            if n:
                self.txt(L + 124, 231, pitch(n[3]) + " · v" + str(n[4]), MUTED, 11)
            self.button(
                S - 268,
                218,
                65,
                26,
                "解锁" if self.locked(self.sel) else "锁音高",
                self.toggle_lock,
            )
        self.button(S - 190, 218, 63, 26, "全选", self.all)
        self.button(S - 120, 218, 104, 26, MOD + "K   改写", self.focus, UP, MINT)
        self.rect(0, 251, S, 23, "#202227")
        self.txt(14, 262, "4 / 4    ·    1/4", MUTED, 11)
        for i in range(16):
            self.txt(
                L + i * w + 6,
                262,
                f"{i // 4 + 1}.{i % 4 + 1}",
                INK if i % 4 == 0 else MUTED,
                10,
                mono=True,
            )
        a, b = self.span
        for y in (55, 251):
            self.rect(L + a * w, y, (b - a) * w, 2, color)
        self.top = top = 274
        self.bottom = bot = H - 90
        ps = [n[3] for n in active[role] + self.doc[role]]
        self.hi = hi = min(84, max(70, max(ps) + 2))
        self.lo = lo = max(36, min(hi - 20, min(ps) - 2))
        self.rh = rh = (bot - top) / (hi - lo + 1)
        for p in range(lo, hi + 1):
            y = top + (hi - p) * rh
            black = p % 12 in [1, 3, 6, 8, 10]
            self.rect(0, y, L, rh - 0.6, "#252830" if black else "#393d46")
            if black:
                self.rect(0, y, 89, rh - 0.6, "#101115")
            if p % 12 == 0 or (not black and rh >= 14):
                self.txt(
                    L - 10,
                    y + rh / 2,
                    pitch(p),
                    INK if p % 12 == 0 else MUTED,
                    10,
                    anchor="e",
                )
            self.rect(L, y, S - L, rh - 0.6, "#17181c" if black else "#1e2025")
        for i in range(16):
            x = L + w * i
            if not a <= i < b:
                c.create_rectangle(
                    x, top, x + w, bot, stipple="gray50", fill="#0b0b0d", outline=""
                )
            self.rect(x, top, 1, bot - top, "#454852" if i % 4 == 0 else "#2b2e35")
        self.rect(0, bot, S, 66, PANEL)
        self.rect(0, bot, S, 1, EDGE)
        self.txt(15, bot + 31, "VELOCITY", MUTED, 10, True)
        for n in active[NAMES[1 - self.role]]:
            if lo <= n[3] <= hi:
                self.rect(
                    L + n[1] * w + 2,
                    top + (hi - n[3]) * rh + 2,
                    w - 4,
                    rh - 4,
                    "#3b414a",
                    r=2,
                )
        for n in self.doc[role]:
            if n not in active[role]:
                x = L + n[1] * w + 1
                y = top + (hi - n[3]) * rh
                self.rect(x, y + 1, w - 3, rh - 2, "#663942", r=2)
                self.rect(x, y + rh / 2, w - 3, 1, RED)
        for n in active[role]:
            x = L + n[1] * w + 1
            y = top + (hi - n[3]) * rh
            fc = MINT if n not in self.doc[role] else color
            self.rect(x, y + 1, w - 3, rh - 2, INK if self.sel == n[0] else fc, r=2)
            if rh >= 12:
                self.txt(x + 4, y + rh / 2, pitch(n[3]), BG, 10, True)
            if self.locked(n[0]):
                self.rect(x + w - 10, y + 4, 4, 4, BG)
            v = bot + 60 - n[4] * 0.43
            self.rect(x + 5, v, 2, bot + 60 - v, fc)
            c.create_oval(x + 3, v - 3, x + 9, v + 3, fill=fc, outline="")
        self.rect(S, 55, 295, H - 79, PANEL)
        self.rect(S, 55, 1, H - 79, EDGE)
        self.txt(S + 18, 79, "✦", MINT, 19)
        self.txt(S + 44, 78, "Composer", INK, 15, True)
        self.button(
            W - 101,
            65,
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
            self.txt(S + 18, 302, "RULE CHECK", MINT, 11, True)
            for i, n in enumerate(self.info[:2]):
                self.txt(S + 18, 323 + i * 57, n, INK, 12, anchor="nw", width=250)
            self.button(
                S + 18,
                H - 167,
                259,
                31,
                "试听改稿  B" if self.before else "试听原版  A",
                self.compare,
            )
            self.button(S + 18, H - 121, 102, 35, "放弃   Esc", self.cancel)
            self.button(
                S + 130, H - 121, 147, 35, "采纳   " + MOD + "↵", self.accept, MINT, BG
            )
            self.txt(S + 18, H - 57, "红色为移除音，绿色为新增音。", MUTED, 12)
        else:
            self.txt(S + 18, 192, "这段动机怎么发展？", INK, 16, True)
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
                RED if self.status == "未应用" else MINT,
                12,
                anchor="nw",
                width=254,
            )
        self.entry.place_forget()
        if not self.preview:
            x, y, boxw = (
                (L + 25, top + 33, min(470, S - L - 50))
                if self.inline
                else (S + 14, H - 137, 267)
            )
            self.rect(x, y, boxw, 94, UP, MINT if self.inline else "#484e57", 9)
            self.entry.place(x=x + 11, y=y + 10, width=boxw - 22, height=30)
            self.txt(x + 13, y + 67, "本地规则  ·  " + MOD + "K", MUTED, 11)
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
        self.cursor = c.create_line(L, 69, L, bot, fill="#f0f1f5", width=1)
        self.update_head()

    def position(self):
        return f"{int(self.head) // 4 + 1:02} . {int(self.head) % 4 + 1:02}"

    def update_head(self):
        x = self.left + self.head * self.w
        self.c.coords(self.cursor, x, 69, x, self.bottom)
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
        self.c.config(cursor="hand2" if self.hit(e) else "")

    def click(self, e):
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
        if 83 <= e.y < 211 and not self.preview:
            self.role = int((e.y - 83) // 64)
            self.sel = None
            self.draw()
            return
        if not self.left <= e.x < self.split:
            return
        t = int((e.x - self.left) / self.w)
        if 55 <= e.y < 83 or 251 <= e.y < 274:
            self.stop()
            self.head = t
            self.drag = ("area", t)
            self.draw()
            return
        if self.preview:
            return
        n = next((n for n in self.doc[NAMES[self.role]] if n[1] == t), None)
        if n and self.top <= e.y < self.height - 24:
            self.sel = n[0]
            self.drag = ("pitch" if e.y < self.bottom else "velocity", t)
            self.down_y = e.y
            self.draw()

    def motion(self, e):
        if self.drag and self.drag[0] == "area" and not self.preview:
            t = max(0, min(15, int((e.x - self.left) / self.w)))
            a = self.drag[1]
            self.span = (min(t, a), max(t, a) + 1)
            self.draw()

    def release(self, e):
        if (
            self.drag
            and self.drag[0] != "area"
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

    def commit(self, d):
        self.stop()
        self.past.append(self.doc)
        self.redos.clear()
        self.doc = d
        self.status = "已编辑"
        self.draw()

    def undo(self, redo=False):
        a, b = (self.redos, self.past) if redo else (self.past, self.redos)
        if a and not self.preview and not self.busy:
            self.stop()
            b.append(self.doc)
            self.doc = a.pop()
            self.status = "已重做" if redo else "已撤销"
            self.draw()

    def send(self, text=None):
        if self.preview or self.busy:
            return
        self.history = text or self.entry.get()
        self.inline = False
        self.c.focus_set()
        self.busy = True
        self.status = "规则检查中"
        self.message = ""
        self.draw()
        f = self.pool.submit(
            make_proposal,
            self.doc,
            self.history,
            NAMES[self.role],
            self.span,
            self.modern,
        )
        self.future = f

        def done():
            if self.future is not f:
                return
            if not f.done():
                self.root.after(40, done)
                return
            self.busy = False
            try:
                self.preview, r, self.message, report = f.result()
                self.role = NAMES.index(r)
                self.sel = None
                changed = {n[0] for n in self.preview[r] if n not in self.doc[r]}
                self.info = [
                    f"第 {n['atQN'] + 1:g} 拍  ·  " + n["why"]
                    for n in report["findings"]
                    if n["status"] == "warning" and n["id"] in changed
                ]
                if not self.info:
                    self.info = ["通过当前硬约束。试听后可保留有意的偏离。"]
                self.status = "预览中"
                self.stop()
                self.head = self.span[0]
            except Exception as ex:
                self.message = str(ex)[:86]
                self.status = "未应用"
            self.draw()

        done()

    def accept(self):
        if self.preview:
            d = self.preview
            self.preview = None
            self.before = False
            self.message = "已采纳，可撤销。"
            self.commit(d)

    def cancel(self):
        self.stop()
        self.future = None
        self.busy = self.inline = self.before = False
        self.preview = None
        self.message = ""
        self.status = "就绪"
        self.c.focus_set()
        self.draw()

    def compare(self):
        self.stop()
        self.before = not self.before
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
        self.player.stop()
        self.running = False
        self.head = int(self.head)
        if self.status == "播放中":
            self.status = "已暂停"
        if self.head >= 16:
            self.head = 0

    def play(self):
        if self.running:
            self.stop()
            self.draw()
            return
        start = int(self.head)
        self.status = "正在渲染"
        self.root.update_idletasks()
        path = Path(self.tmp.name) / "preview.wav"
        try:
            audio.render(path, self.active(), self.bpm, self.mute, start)
            self.player.start(path, False)
        except Exception as ex:
            self.status = str(ex)[:70]
            self.draw()
            return
        self.running = True
        self.status = "播放中"
        self.draw()
        stamp = time.monotonic()
        self.stamp = stamp

        def step():
            if not self.running or self.stamp != stamp:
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
        except Exception as ex:
            self.status = str(ex)[:70]
        self.draw()


if __name__ == "__main__":
    root = tk.Tk()
    Desk(root)
    root.mainloop()
