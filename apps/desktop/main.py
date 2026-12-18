"""Concorde desktop workstation. Optional local inference lives in assistant_engine."""

import sys
import time
import tempfile
import tkinter as tk
from tkinter import filedialog, ttk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from copy import deepcopy
import curve_editor
import onboarding
import automation
import audio
from app_icon import set_icon
from orchestration import regions
from form_view import show_form
import plugin_host as host
from plugin_panel import RackWindow
from song_form import AUTO, GENRES, ideas_for
from session import ROLES as NAMES, RequestIssue
from arrangement import demo, LABELS as TRACKS, scope
from file_menu import FileMenu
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
COLORS = ("#acbaff", "#74d7c2", "#c49aef", "#eead70", "#efd37c", "#eb8d9d")
DARK = ("#333952", "#20403d", "#403052", "#483526", "#454029", "#492f39")
MAC = sys.platform == "darwin"
FONT = "Helvetica Neue" if MAC else "Segoe UI"
MONO = "Menlo" if MAC else "Consolas"
MOD = "⌘" if MAC else "Ctrl+"


def pitch(p):
    return "C C♯ D D♯ E F F♯ G G♯ A A♯ B".split()[p % 12] + str(p // 12 - 1)


class Desk(FileMenu, curve_editor.CurveLane, automation.AutomationLane):
    def __init__(self, root):
        self.root = root
        root.title("Concorde 0.8   /   First Light")
        root.geometry(
            f"{min(1350, root.winfo_screenwidth() - 64)}x{min(830, root.winfo_screenheight() - 100)}"
        )
        root.minsize(1020, 650)
        root.configure(bg=BG)
        self.c = c = tk.Canvas(root, bg=BG, highlightthickness=0)
        c.pack(fill="both", expand=True)
        self.logo = tk.PhotoImage(
            file=str(Path(__file__).with_name("assets") / "concorde.png")
        )
        set_icon(root, self.logo)
        self.rack = {}
        self.panel = None
        self.host_pool = ThreadPoolExecutor(1)
        self.export_job = None
        self.doc = demo()
        self.genre = AUTO
        self.preview = None
        self.before = False
        self.role = 1
        self.span = (0, self.doc["lengthQN"])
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
        self.mute = [False] * len(NAMES)
        self.loop = False
        self.player = audio.Output()
        self.tmp = tempfile.TemporaryDirectory()
        self.pool = ThreadPoolExecutor(1)
        self.render_pool = ThreadPoolExecutor(1)
        self.render_job = None
        self.stamp = None
        self.buttons = []
        self.drag = None
        self.control = 0
        self.proposal = None
        self.roll = Roll(length=self.doc["lengthQN"])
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
        self.entry = tk.Text(
            root,
            font=(FONT, -16),
            wrap="char",
            spacing2=6,
            spacing3=4,
            undo=True,
            fg=INK,
            bg=UP,
            insertbackground=MINT,
            relief="flat",
            highlightthickness=0,
            selectbackground="#425272",
        )
        self.entry.insert("1.0", "写一首电影配乐，像从云层飞向大海")
        self.entry.bind("<Return>", lambda e: (self.send(), "break")[1])
        self.entry.bind(
            "<Shift-Return>",
            lambda e: (self.entry.insert("insert", chr(10)), "break")[1],
        )
        c.bind("<Configure>", self.draw)
        c.bind("<ButtonPress-1>", self.click)
        c.bind("<B1-Motion>", self.motion)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Motion>", self.hover)
        for seq in ("<Button-2>", "<Button-3>", "<Control-Button-1>"):
            c.bind(seq, self.delete_point)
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
        self.init_files(mod, MOD)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def close(self):
        if self.export_job:
            self.status = "请等待音频导出完成"
            self.draw()
            return
        if not self.may_leave():
            return
        self.closed = True
        self.future = None
        self.stop()
        self.host_pool.shutdown(wait=False, cancel_futures=True)
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.render_pool.shutdown(wait=True, cancel_futures=True)
        self.tmp.cleanup()
        self.root.destroy()

    def plugins(self, track=None):
        track = self.role if track is None else track
        if self.panel:
            self.panel.track.current(track)
            self.panel.refresh()
            self.panel.win.deiconify()
            self.panel.win.lift()
        else:
            self.panel = RackWindow(self, track)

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
        self.sidebar = P = min(460, max(305, min(W - 710, round(W * 0.32))))
        self.split = S = W - P
        self.slider_width = P - 48
        half = (P - 44) / 2
        self.left = L = 145
        self.w = w = (S - L) / self.doc["lengthQN"]
        self.height = H
        active = self.active()
        role = NAMES[self.role]
        color = COLORS[self.role]
        self.rect(0, 0, W, 55, PANEL)
        self.rect(0, 54, W, 1, EDGE)
        c.create_image(29, 27, image=self.logo)
        self.txt(55, 26, "Concorde", INK, 17, True)
        mark = " ●" if self.dirty else ""
        self.root.title(f"Concorde 0.8   /   {self.title}{mark}")
        self.button(145, 12, 66, 30, "文件 ▾", self.file_menu)
        self.button(
            216, 12, 52, 30, "保存", self.save_file, UP, MINT if self.dirty else INK
        )
        x = S - 404
        tx = 282
        if x >= 495:
            self.button(273, 12, 52, 30, "新建", self.new_file)
            self.button(330, 12, 52, 30, "打开", self.open_file)
            tx = 396
        if x - tx > 95:
            limit = int((x - tx - 28) / 14)
            title = self.title if len(self.title) <= limit else self.title[:limit] + "…"
            self.txt(tx, 27, title + mark, MUTED, 12)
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
            "循环" if not self.control else "LOOP",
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
        self.txt(10, 69, "音轨" if not self.control else "TRACKS", MUTED, 11, True)
        self.button(68, 58, 72, 21, "插件  +", self.plugins, UP, MINT, 11)
        for i, part in enumerate(active["sections"]):
            x = L + part["startQN"] * w
            width = (part["endQN"] - part["startQN"]) * w
            name = part["name"]
            if width > len(name) * 12 + 40:
                name = f"{part['startQN'] // 4 + 1:02}  {name}"
            if len(name) * 11 > width - 6:
                name = name[: max(1, int((width - 8) / 11))] if width >= 20 else ""
            self.txt(x + 4, 68, name, INK, 11, True)
            self.rect(x, 55, 1, self.divider - 55, EDGE)
        for j, r in enumerate(NAMES):
            h = self.lane_height
            y = 83 + j * h
            col = COLORS[j]
            ns = active[r]
            self.rect(0, y, L, h, UP if j == self.role else PANEL)
            self.rect(0, y, 3, h, col if j == self.role else PANEL)
            self.txt(12, y + h / 2, f"{j + 1:02}", col, 10, True, mono=True)
            label = (
                TRACKS[j]
                if self.control
                else ("主旋律", "回应", "和弦", "低音", "拨弦", "鼓点")[j]
            )
            self.txt(32, y + h / 2, label, INK, 12, True)
            loaded = self.rack.get(r, {})
            self.button(
                78,
                y + h / 2 - 9,
                25,
                18,
                "♫" if loaded else "+",
                lambda j=j: self.plugins(j),
                DARK[j] if loaded else EDGE,
                col if loaded else MUTED,
                12,
            )
            self.button(
                108,
                y + h / 2 - 9,
                25,
                18,
                "M",
                lambda i=j: self.muting(i),
                col if self.mute[j] else EDGE,
                BG if self.mute[j] else INK,
                10,
            )
            for start, end in regions(ns):
                x = L + w * start
                self.rect(
                    x,
                    y + 3,
                    max(1, w * (end - start)),
                    h - 6,
                    DARK[j] if not self.mute[j] else UP,
                    col if j == self.role else "",
                    2,
                )
            for k in range(4, active["lengthQN"], 4):
                self.rect(L + w * k, y + 3, 1, h - 6, "#272931")
            high = max((n[3] for n in ns), default=0)
            lo = min((n[3] for n in ns), default=0)
            for n in ns:
                self.rect(
                    L + n[1] * w + 1,
                    y + h - 7 - (h - 12) * (n[3] - lo) / max(1, high - lo),
                    max(1, n[2] * w - 1),
                    2,
                    col if not self.mute[j] else MUTED,
                )
            self.rect(0, y + h - 1, S, 1, EDGE)
        self.draw_automation()
        self.draw_roll(active, role, color, W, H)
        a, b = self.span
        top, bot = self.top, self.bottom
        self.rect(S, 55, P, H - 79, PANEL)
        self.rect(S, 55, 1, H - 79, EDGE)
        self.txt(S + 18, 79, "✦", MINT, 19)
        self.txt(
            S + 43, 78, "一起写歌" if not self.control else "Composer", INK, 15, True
        )
        if not self.control:
            self.button(
                W - 156,
                63,
                138,
                30,
                "类型 · " + self.genre + " ▾",
                self.choose_genre,
                UP,
                MINT,
                12,
            )
        else:
            self.button(
                W - 108,
                65,
                90,
                26,
                "现代音乐" if self.modern else "基础四项",
                self.style,
                UP,
                MINT,
                11,
            )
        self.rect(S, 101, P, 1, EDGE)
        self.txt(S + 18, 122, "普通", MUTED if self.control else MINT, 12, True)
        self.txt(
            W - 18, 122, "专业", MINT if self.control == 100 else MUTED, 12, True, "e"
        )
        self.txt(
            S + P / 2,
            122,
            f"我来决定  {self.control}%" if self.control else "自动写完整首",
            INK,
            12,
            True,
            "center",
        )
        sx = S + 24
        self.rect(sx, 148, self.slider_width, 4, EDGE, r=2)
        self.rect(sx, 148, self.control * self.slider_width / 100, 4, MINT)
        for tick in range(6):
            x = sx + tick * self.slider_width / 5
            radius = 8 if self.control == tick * 20 else 3
            c.create_oval(
                x - radius,
                150 - radius,
                x + radius,
                150 + radius,
                fill=MINT if self.control >= tick * 20 else MUTED,
                outline="",
            )
        if self.preview:
            self.txt(S + 18, 185, "逐轨采纳  ·  点击切换原版 / 改稿", INK, 13, True)
            self.txt(S + 18, 208, self.message, MUTED, 11, anchor="nw", width=P - 36)
            for j, r in enumerate(NAMES):
                y = 245 + j * 31
                changed = self.proposal[r] != self.doc[r]
                chosen = self.preview[r] != self.doc[r]
                label = TRACKS[j]
                if changed:
                    old = set(map(tuple, self.doc[r]))
                    new = set(map(tuple, self.proposal[r]))
                    label += f"   ·   {max(len(new - old), len(old - new))} 音"
                self.button(
                    S + 18,
                    y,
                    half,
                    26,
                    label,
                    lambda j=j: self.select_track(j),
                    DARK[j] if self.role == j else UP,
                    COLORS[j],
                )
                if changed:
                    self.button(
                        S + 26 + half,
                        y,
                        half,
                        26,
                        "✓  采用改稿" if chosen else "保留原版",
                        lambda r=r: self.toggle_part(r),
                        DARK[1] if chosen else UP,
                        MINT if chosen else INK,
                        11,
                    )
                else:
                    self.txt(
                        S + 26 + half * 1.5,
                        y + 13,
                        "未改动",
                        MUTED,
                        11,
                        False,
                        "center",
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
                    S + 18 + (half + 8) * j,
                    H - 181,
                    half,
                    32,
                    title,
                    lambda original=original: self.compare(original),
                    DARK[1] if on else UP,
                    MINT if on else INK,
                )
            self.drop.place(x=S + 18, y=H - 128, width=half, height=38)
            self.keep.place(x=S + 26 + half, y=H - 128, width=half, height=38)
            self.drop.lift()
            self.keep.lift()
            self.txt(
                S + 18, H - 63, "Esc 放弃    ·    " + MOD + "↵ 采纳 B 版", MUTED, 11
            )
        else:
            self.keep.place_forget()
            self.drop.place_forget()
            if not self.control:
                self.lane(S, P)
                ideas = ideas_for(self.genre)
                for i, (label, prompt) in enumerate(ideas):
                    self.button(
                        S + 18 + (i % 2) * (half + 8),
                        250 + (i // 2) * 43,
                        half,
                        35,
                        label,
                        lambda t=prompt: self.prompt(t),
                        UP,
                        INK,
                        13,
                    )
                by = 345
            else:
                names = scope(self.control, role)
                self.txt(
                    S + 18, 185, f"可修改 {len(names)} 轨  ·  试听后采纳", INK, 15, True
                )
                self.txt(
                    S + 18,
                    210,
                    "、".join(TRACKS[i] for i, r in enumerate(NAMES) if r in names),
                    MINT,
                    11,
                )
                self.txt(
                    S + 18,
                    235,
                    f"{TRACKS[self.role]}  /  第 {a + 1}–{b} 拍  ·  框选标尺调整",
                    MUTED,
                    12,
                )
                presets = [
                    "电影编曲，加入倒影复调",
                    "抒情钢琴编配",
                    "电子舞曲编配",
                    "轻快流行编配",
                ]
                if self.control == 100:
                    presets = (
                        ["晚一拍模仿", "把低声部改为倒影", "最高点只碰一次小二度"]
                        if self.role == 1
                        else ["生成电影编配", "生成电子编配", "上移 2 半音"]
                    ) + ["将当前声部逆行"]
                for i, title in enumerate(presets):
                    self.button(
                        S + 18,
                        253 + i * 30,
                        P - 36,
                        26,
                        title,
                        lambda t=title: self.prompt(t),
                        UP,
                        INK,
                        12,
                    )
                by = 381
            if self.message:
                self.txt(
                    S + 18,
                    by,
                    self.message,
                    RED if self.status == "原稿已保留" else MINT,
                    13,
                    anchor="nw",
                    width=P - 36,
                )
            if self.history and H > 748:
                self.txt(
                    S + 18,
                    by + 49,
                    "你  ·  " + self.history.replace(chr(10), " ")[:38],
                    MUTED,
                    12,
                    anchor="nw",
                    width=P - 36,
                )
        if self.preview:
            self.entry.place_forget()
        elif self.busy:
            self.entry.place_forget()
            self.button(S + 18, H - 103, P - 36, 35, "取消生成   Esc", self.cancel)
        else:
            x, y, boxw, boxh = S + 14, by + 52, P - 28, H - 40 - (by + 52)
            if self.history and H > 748:
                y += 53
                boxh -= 53
            if self.inline:
                x, y, boxw, boxh = (
                    L + 25,
                    top + 20,
                    min(500, S - L - 50),
                    min(176, H - top - 64),
                )
            self.rect(x, y, boxw, boxh, UP, MINT if self.inline else "#484e57", 10)
            self.entry.place(x=x + 13, y=y + 14, width=boxw - 26, height=boxh - 76)
            self.txt(x + 13, y + boxh - 30, "Shift + Enter 换行", MUTED, 11)
            self.button(
                x + boxw - 109,
                y + boxh - 48,
                96,
                35,
                "生成整首  ↑" if not self.control else "生成改稿  ↑",
                self.send,
                MINT,
                BG,
                13,
            )
        self.rect(0, H - 24, W, 24, "#202328")
        self.txt(12, H - 12, "●   " + self.status, MINT, 11)
        self.txt(
            W - 14,
            H - 12,
            f"{active['genre']}  ·  {active['lengthQN'] // 4} 小节     空格 播放 / 暂停"
            if not self.control
            else f"{active['genre']}   /   {active['lengthQN'] // 4} BARS   /   LOCAL ENGINE",
            MUTED,
            10,
            anchor="e",
            mono=True,
        )
        self.button(
            S - 75, H - 23, 73, 21, "看结构", lambda: show_form(self), UP, MINT, 11
        )
        self.button(
            S - 135, H - 23, 56, 21, "教程", lambda: onboarding.show(self), UP, INK, 11
        )
        onboarding.highlight(self)
        self.cursor = c.create_line(L, 69, L, self.divider, fill="#f0f1f5", width=1)
        self.roll_cursor = c.create_line(
            L, self.top - 23, L, bot, fill="#f0f1f5", width=1
        )
        self.update_head()

    @property
    def lane_height(self):
        return (198 - self.splitter) / 6

    @property
    def track_end(self):
        return 281 - self.splitter

    @property
    def divider(self):
        return self.track_end + (88 if self.auto_open else 30)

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
        self.txt(
            12, bar + 23, "音符" if not self.control else "Piano Roll", INK, 13, True
        )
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
        self.txt(
            12, bot + 15, "力度" if not self.control else "VELOCITY", MUTED, 10, True
        )
        self.button(8, bot + 29, 29, 24, "↓", lambda: self.pan(dy=-2))
        self.button(105, bot + 29, 29, 24, "↑", lambda: self.pan(dy=2))
        self.txt(
            71, bot + 41, pitch(v.low) + "–" + pitch(v.high), MUTED, 10, False, "center"
        )

        def visible(notes):
            for n in notes:
                if n[1] < v.right and n[1] + n[2] > v.left and v.low <= n[3] <= v.high:
                    start = max(n[1], v.left)
                    width = max(1, (min(n[1] + n[2], v.right) - start) * w - 2)
                    yield (
                        n,
                        L + (start - v.left) * w + 1,
                        top + (v.high - n[3]) * rh,
                        width,
                    )

        if self.role < 2:
            for n, x, y, width in visible(active[NAMES[1 - self.role]]):
                self.rect(x, y + 1, width, max(1, rh - 2), "#3b414a", r=1)
        if active is not self.doc:
            for n, x, y, width in visible(self.doc[role]):
                if n not in active[role]:
                    self.rect(x, y + 1, width, max(1, rh - 2), "#663942", r=1)
                    self.rect(x, y + rh / 2, width, 1, RED)
        if role == "upper" and automation.enabled(active, "motif"):
            project_note = automation.note_transform(active, role)
            for _, x, y, width in visible(
                project_note(n) for n in active[role] if project_note(n)[3] != n[3]
            ):
                self.rect(x, y + rh / 2, width, 2, "#c7afff")
        for n, x, y, width in visible(active[role]):
            fc = MINT if active is not self.doc and n not in self.doc[role] else color
            self.rect(
                x, y + 1, width, max(1, rh - 2), INK if self.sel == n[0] else fc, r=1
            )
            if rh >= 12 and width > 31:
                self.txt(x + 4, y + rh / 2, pitch(n[3]), BG, 10, True)
            if self.locked(n[0]):
                self.rect(x + width - 6, y + 2, 4, 4, BG)
        for n in active[role]:
            if not v.left <= n[1] < v.right:
                continue
            x = L + (n[1] - v.left) * w + 4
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
        cursor = "hand2" if self.hit(e) else "crosshair" if self.inside_lane(e) else ""
        if (
            self.split + 14 <= e.x <= self.split + self.sidebar - 14
            and 137 <= e.y <= 163
        ):
            cursor = "hand2"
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
        if (
            self.split + 14 <= e.x <= self.split + self.sidebar - 14
            and 137 <= e.y <= 163
        ):
            if self.preview or self.busy:
                self.status = "请先采纳、放弃或取消改稿"
                self.draw()
                return
            self.drag = ("control",)
            self.slide(e.x)
            return
        if self.inside_lane(e):
            self.edit_automation(e, True)
            return
        if e.x >= self.split or self.busy:
            return
        if self.divider - 2 <= e.y < self.divider + 5:
            self.drag = ("resize", e.y, self.splitter)
            return
        if 83 <= e.y < self.track_end:
            self.select_track(int((e.y - 83) // self.lane_height))
            if e.x >= self.left:
                beat = int((e.x - self.left) / self.w)
                self.roll.pan(dx=beat - self.roll.left - self.roll.beats // 2)
                self.draw()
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
        if not self.top <= e.y < self.height - 24:
            return
        at = self.roll.left + (e.x - self.left) / self.cell
        notes = self.doc[NAMES[self.role]]
        if e.y < self.bottom:
            p = self.hi - int((e.y - self.top) / self.rh)
            n = next((n for n in notes if n[1] <= at < n[1] + n[2] and n[3] == p), None)
        else:
            candidates = [n for n in notes if abs((n[1] - at) * self.cell + 4) <= 7]
            n = min(
                candidates,
                key=lambda n: (
                    n[0] != self.sel,
                    abs(self.bottom + 60 - n[4] * 0.43 - e.y),
                ),
                default=None,
            )
        if n:
            self.sel = n[0]
            self.drag = ("pitch" if e.y < self.bottom else "velocity", t)
            self.down_y = e.y
            self.draw()

    def motion(self, e):
        if not self.drag:
            return
        kind = self.drag[0]
        if kind == "automation":
            self.edit_automation(e)
        elif kind == "control":
            self.slide(e.x)
        elif kind == "resize":
            self.splitter = 2 * (clamp(self.drag[2] + self.drag[1] - e.y, 0, 64) // 2)
            self.draw()
        elif kind in ("area", "overview") and not self.preview:
            t = (
                self.beat_at(e.x)
                if kind == "area"
                else clamp(int((e.x - self.left) / self.w), 0, self.doc["lengthQN"] - 1)
            )
            a = self.drag[1]
            self.span = (min(t, a), max(t, a) + 1)
            self.draw()

    def release(self, e):
        if self.drag and self.drag[0] == "automation":
            if self.pencil_mode:
                self.edit_automation(e)
            self.finish_automation()
            self.draw()
            return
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
            self.span = (0, self.doc["lengthQN"])
            self.draw()

    def focus(self):
        if not self.preview and not self.busy:
            self.inline = True
            self.draw()
            self.entry.focus_set()
            self.entry.tag_add("sel", "1.0", "end-1c")

    def choose_genre(self):
        if self.busy or self.preview:
            return
        menu = tk.Menu(self.root, tearoff=False)
        for g in GENRES:
            menu.add_command(
                label=("✓  " if self.genre == g else "    ") + g,
                command=lambda g=g: self.change_genre(g),
            )
        if hasattr(self, "genre_menu"):
            self.genre_menu.destroy()
        self.genre_menu = menu
        menu.tk_popup(
            self.c.winfo_rootx() + self.c.winfo_width() - 156, self.c.winfo_rooty() + 95
        )

    def change_genre(self, genre):
        self.genre = genre
        self.message = "下次生成 · " + genre + "。也可以用 → 写下段落顺序。"
        self.draw()

    def sync_length(self):
        length = self.doc["lengthQN"]
        if length != self.roll.length:
            self.roll.length = length
            self.head = 0
            self.span = (0, length)
            self.roll.pan()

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
        self.sync_length()
        self.status = status
        self.draw()

    def undo(self, redo=False):
        a, b = (self.redos, self.past) if redo else (self.past, self.redos)
        if a and not self.preview and not self.busy:
            self.stop()
            b.append(self.doc)
            self.doc = a.pop()
            self.sync_length()
            self.sel = None
            self.fit(False)
            self.message = ""
            self.status = "已重做" if redo else "已撤销"
            self.draw()

    def slide(self, x):
        level = 20 * clamp(round((x - self.split - 24) * 5 / self.slider_width), 0, 5)
        if self.control == level:
            return
        self.control = level
        self.status = (
            "自动写完整首，可撤销" if not level else "改稿需确认 · 可逐轨保留原版"
        )
        self.message = ""
        self.draw()

    def select_track(self, j):
        if self.busy:
            return
        left = self.roll.left
        beats = self.roll.beats
        self.role = j
        self.sel = None
        self.fit(False)
        self.roll.left, self.roll.beats = left, beats
        self.draw()

    def toggle_part(self, role):
        if not self.preview:
            return
        self.stop()
        source = self.proposal if self.preview[role] == self.doc[role] else self.doc
        self.preview[role] = source[role]
        if role == "keys":
            self.preview["harmony"] = source["harmony"]
        self.before = False
        self.select_track(NAMES.index(role))
        self.status = "已更新 B 版"
        self.draw()

    def prompt(self, text):
        if self.preview or self.busy:
            return
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", text)
        self.send(text)

    def send(self, text=None, *, shape=None):
        if self.preview or self.busy:
            return
        self.history = text or self.entry.get("1.0", "end-1c").strip()
        if (
            not self.control
            and not self.history
            and (shape or self.doc.get("shape") or self.doc.get("automation"))
        ):
            self.history = self.doc["genre"] if self.genre == AUTO else self.genre
        self.inline = False
        self.c.focus_set()
        self.busy = True
        self.status = "正在写歌…" if not self.control else "正在改写…"
        self.message = ""
        self.draw()
        original = self.doc
        f = self.pool.submit(
            compose,
            original if shape is None else dict(original, shape=shape),
            self.history,
            NAMES[self.role],
            self.span,
            self.modern,
            bool(self.control),
            control=self.control,
            genre=self.genre,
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
                self.proposal = edit.score
                self.preview = edit.score.copy()
                self.message = edit.summary
                self.head = self.span[0] if self.control else 0
                if not self.control:
                    self.span = (0, self.doc["lengthQN"])
                    self.role = 1
                    self.fit(False)
                    self.accept()
                    return
                first = next(
                    (n for n in edit.score[edit.role] if n not in original[edit.role]),
                    None,
                )
                if first:
                    self.roll.reveal(first[1], first[3])
                self.status = "改稿待确认"
            self.draw()

        done()

    def accept(self):
        if not self.preview:
            return
        candidate = self.preview
        self.preview = self.proposal = self.previous_view = None
        self.before = False
        self.c.focus_set()
        if candidate == self.doc:
            self.stop()
            self.status = self.message = "已保留所有原轨"
            self.draw()
            return
        self.message = (
            "已采纳所选轨道，可撤销。"
            if self.control
            else f"写好了，共 {candidate['lengthQN'] // 4} 小节。按空格听听。"
        )
        self.head = self.span[0]
        self.commit(candidate, self.message)

    def cancel(self):
        if self.pending_lane is not None:
            self.pending_lane = self.drag = None
            self.draw()
            return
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
        self.preview = self.proposal = None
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
        if self.head >= self.doc["lengthQN"]:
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
            host.render,
            path,
            self.active(),
            self.bpm,
            self.mute.copy(),
            start,
            self.rack,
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
            except Exception as exc:
                self.running = False
                self.status = (
                    str(exc)[:68]
                    if isinstance(exc, host.PluginError)
                    else "无法播放，请检查音频设备。"
                )
                self.draw()
                return
            self.status = "播放中"
            self.draw()
            stamp = self.stamp = time.monotonic()

            def step():
                if self.closed or self.stamp != stamp:
                    return
                self.head = start + (time.monotonic() - stamp) * self.bpm / 60
                if self.head >= self.doc["lengthQN"]:
                    self.rewind()
                    if self.loop:
                        self.play()
                    return
                if self.head >= self.roll.right or self.head < self.roll.left:
                    self.roll.pan(dx=int(self.head) - self.roll.left)
                    self.draw()
                self.update_head()
                self.root.after(25, step)

            step()

        ready()

    def export(self, kind):
        if self.export_job:
            self.status = "正在导出，请稍候"
            self.draw()
            return
        dest = filedialog.asksaveasfilename(
            defaultextension="." + kind,
            initialfile=self.title + "." + kind,
            filetypes=[(kind.upper(), "*." + kind)],
        )
        if not dest:
            return
        try:
            if kind == "mid":
                audio.midi(Path(dest), self.active(), self.bpm)
            else:
                self.export_job = self.render_pool.submit(
                    host.render,
                    Path(dest),
                    self.active(),
                    self.bpm,
                    self.mute.copy(),
                    0,
                    self.rack,
                )
                self.status = "正在导出 WAV…"

                def finish():
                    if not self.export_job.done():
                        self.root.after(80, finish)
                        return
                    err = self.export_job.exception()
                    self.export_job = None
                    self.status = (
                        ("导出失败 · " + str(err)[:65])
                        if err
                        else "已导出 " + Path(dest).name
                    )
                    self.draw()

                self.draw()
                finish()
                return
            self.status = "已导出 " + Path(dest).name
        except Exception:
            self.status = "导出失败，请检查保存位置。"
        self.draw()


if __name__ == "__main__":
    root = tk.Tk()
    desk = Desk(root)
    root.after(240, lambda: onboarding.first_run(desk))
    root.mainloop()
