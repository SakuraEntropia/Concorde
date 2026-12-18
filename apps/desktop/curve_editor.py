"""A normalized, project-local tension lane with single-stroke undo."""

import tkinter as tk
from tkinter import ttk
from copy import deepcopy
from dynamics import DEFAULT, PRESETS, clamp, sample

MINT = "#7de3c2"
BG = "#171a20"
DIM = "#94a2b7"


def values(shape):
    return shape.get("curve") or [
        sample([32, 52, 44, 78, 95, 36], i / 64) for i in range(65)
    ]


def point(x, y, box):
    a, b, w, h = box
    return clamp(round(64 * (x - a) / w), 0, 64), clamp(round(100 * (1 - (y - b) / h)))


def stroke(line, start, stop):
    i, v = start
    j, u = stop
    if i > j:
        i, j, v, u = j, i, u, v
    if i == j:
        line[i] = stop[1]
    else:
        for k in range(i, j + 1):
            line[k] = round(v + (u - v) * (k - i) / (j - i))


def plot(canvas, box, shape, active=None):
    x, y, w, h = box
    canvas.create_rectangle(x, y, x + w, y + h, fill="#11151b", outline="#323d49")
    arr = values(shape)
    coords = [(x + w * i / 64, y + h * (1 - v / 100)) for i, v in enumerate(arr)]
    canvas.create_polygon(
        [(x, y + h), *coords, (x + w, y + h)],
        fill="#1b3639" if shape.get("curve") else "#252b35",
    )
    for k in range(1, 8):
        a = x + w * k / 8
        canvas.create_line(a, y, a, y + h, fill="#35404b")
    canvas.create_line(x, y + h / 2, x + w, y + h / 2, fill="#47535e", dash=(2, 5))
    canvas.create_line(*coords, fill=MINT if shape.get("curve") else DIM, width=2)
    if active is not None:
        a, b = coords[active]
        canvas.create_oval(a - 4, b - 4, a + 4, b + 4, outline=BG, fill=MINT)


def apply(desk, shape):
    if desk.busy or desk.preview:
        return
    doc = deepcopy(desk.doc)
    if shape == DEFAULT:
        doc.pop("shape", None)
    else:
        doc["shape"] = deepcopy(shape)
    if desk.doc != doc:
        desk.message = "已记下起伏和写法，生成整首时生效。"
        desk.commit(doc, "已设置 · 下次生成生效")


class CurveLane:
    drawing = None

    def lane(self, s, width):
        shape = self.drawing or self.doc.get("shape", DEFAULT)
        self.curve_box = (s + 18, 197, width - 36, 42)
        active = self.drag[1][0] if self.drag and self.drag[0] == "curve" else None
        title = "张力 · 拖动画线" if not shape["curve"] else "自绘张力"
        if active is not None:
            title = f"进度 {round(active * 100 / 64)}%   张力 {shape['curve'][active]}"
        self.txt(s + 18, 180, title, MINT if shape["curve"] else DIM, 11, True)
        self.button(
            s + width - 170, 168, 72, 23, "换一版", self.another, "#292f38", MINT, 11
        )
        self.button(
            s + width - 92,
            168,
            74,
            23,
            "调节起伏",
            lambda: editor(self),
            "#292f38",
            MINT,
            11,
        )
        plot(self.c, self.curve_box, shape, active)

    def on_curve(self, e):
        if self.control or self.busy or self.preview or self.inline:
            return False
        x, y, w, h = self.curve_box
        return x <= e.x <= x + w and y <= e.y <= y + h

    def paint_curve(self, e):
        p = point(e.x, e.y, self.curve_box)
        if self.drawing is None:
            self.drawing = deepcopy(self.doc.get("shape", DEFAULT))
            self.drawing["curve"] = values(self.drawing)
            self.drag = ("curve", p)
        stroke(self.drawing["curve"], self.drag[1], p)
        self.drag = ("curve", p)
        self.draw()

    def another(self):
        if self.busy or self.preview:
            return
        shape = deepcopy(self.doc.get("shape", DEFAULT))
        shape["take"] = (shape["take"] + 1) % 10000
        self.send(shape=shape)


def editor(desk):
    if desk.preview or desk.busy:
        return
    win = tk.Toplevel(desk.root)
    win.title("音乐起伏与演奏")
    win.transient(desk.root)
    win.configure(bg=BG)
    win.resizable(False, False)
    win.grab_set()
    shape = deepcopy(desk.doc.get("shape", DEFAULT))
    canvas = tk.Canvas(
        win, width=620, height=230, bg=BG, highlightthickness=0, cursor="crosshair"
    )
    canvas.pack(padx=12, pady=6)
    box = (38, 44, 554, 151)
    last = None

    def show():
        canvas.delete("all")
        title = (
            "张力曲线 · 拖动绘制" if shape["curve"] else "自动跟随曲式 · 灰线为绘制参考"
        )
        if last:
            title += f"     {round(last[0] * 100 / 64)}%  /  {last[1]}"
        canvas.create_text(38, 21, text=title, anchor="w", fill=MINT)
        plot(canvas, box, shape, last[0] if last else None)
        for y, t in [(48, "强"), (192, "弱")]:
            canvas.create_text(19, y, text=t, fill=DIM)
        for j, t in enumerate(["开始", "25%", "50%", "75%", "结束"]):
            canvas.create_text(38 + 554 * j / 4, 214, text=t, fill=DIM)

    def drag(e, begin=False):
        nonlocal last
        p = point(e.x, e.y, box)
        shape["curve"] = values(shape)
        stroke(shape["curve"], p if begin else last or p, p)
        last = p
        show()

    def choose(line):
        nonlocal last
        last = None
        shape["curve"] = [sample(line, i / 64) for i in range(65)] if line else []
        show()

    canvas.bind("<Button-1>", lambda e: drag(e, True))
    canvas.bind("<B1-Motion>", drag)
    row = tk.Frame(win, bg=BG)
    row.pack()
    for name, line in {"自动": [], **PRESETS}.items():
        ttk.Button(row, text=name, width=10, command=lambda v=line: choose(v)).pack(
            side="left", padx=3
        )
    scales = {}
    for key, title in [
        ("density", "稀疏                    密集"),
        ("light", "暗淡                    明亮"),
        ("space", "紧凑                    留白"),
        ("timing", "规整              律动偏移"),
    ]:
        lane = tk.Frame(win, bg=BG)
        lane.pack(padx=22, pady=5, fill="x")
        tk.Label(lane, text=title, bg=BG, fg="#d6deed", width=20).pack(side="left")
        val = tk.IntVar(value=shape[key])
        scales[key] = val
        ttk.Scale(lane, from_=0, to=100, length=342, variable=val).pack(
            side="left", padx=12
        )
        tk.Label(lane, textvariable=val, width=4, bg=BG, fg=MINT).pack(side="left")
    tk.Label(
        win,
        text="时间从左到右，按新曲长度缩放。设置只在下次生成整首时应用。",
        bg=BG,
        fg=DIM,
    ).pack(pady=6)
    bottom = tk.Frame(win, bg=BG)
    bottom.pack(pady=(3, 15))

    def save():
        for k, v in scales.items():
            shape[k] = v.get()
        win.destroy()
        apply(desk, shape)

    def reset():
        choose([])
        shape["take"] = 0
        for k, v in scales.items():
            v.set(DEFAULT[k])

    for title, fn in (("全部重置", reset), ("取消", win.destroy), ("应用设置", save)):
        ttk.Button(bottom, text=title, command=fn, width=14).pack(side="left", padx=6)
    win.bind("<Escape>", lambda e: win.destroy())
    win.bind("<Return>", lambda e: save())
    show()
    return win
