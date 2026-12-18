"""Sidebar shortcuts and performance settings for the arrangement."""

import automation
import tkinter as tk
from tkinter import ttk
from copy import deepcopy
from dynamics import DEFAULT, PRESETS

MINT = "#7de3c2"
BG = "#171a20"
DIM = "#94a2b7"


class CurveLane:
    def lane(self, s, width):
        self.txt(s + 18, 180, "这次怎么写？", "#edf0f6", 14, True)
        self.button(
            s + width - 170, 168, 72, 23, "换一版", self.another, "#292f38", MINT, 11
        )
        self.button(
            s + width - 92,
            168,
            74,
            23,
            "演奏设置",
            lambda: editor(self),
            "#292f38",
            MINT,
            11,
        )
        for j, key in enumerate(automation.LANES):
            item = automation.lane(self.doc, key)
            state = (
                ("旁通" if not item["enabled"] else f"{len(item['points'])} 点")
                if item["points"]
                else "自动"
            )
            label = automation.LANES[key] + "   ·   " + state + "   ↙"
            w = (width - 44) / 2
            self.button(
                s + 18 + j * (w + 8),
                200,
                w,
                36,
                label,
                lambda k=key: self.choose_lane(k),
                "#252c36",
                automation.COLORS[key],
                12,
            )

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
    preset = None
    tk.Label(win, text="张力预设", bg=BG, fg=MINT).pack(pady=(16, 4))
    info = tk.StringVar(value="保留当前自动化")
    tk.Label(win, textvariable=info, bg=BG, fg=DIM).pack(pady=(0, 8))

    def choose(name):
        nonlocal preset
        preset = name
        info.set("应用后将替换张力轨 · " + name)

    row = tk.Frame(win, bg=BG)
    row.pack()
    for name in ["自动", *PRESETS]:
        ttk.Button(row, text=name, width=10, command=lambda v=name: choose(v)).pack(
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
        text="张力轨影响下次播放。疏密、明暗、留白和律动在生成整首时生效。",
        bg=BG,
        fg=DIM,
    ).pack(pady=6)
    bottom = tk.Frame(win, bg=BG)
    bottom.pack(pady=(3, 15))

    def save():
        for k, v in scales.items():
            shape[k] = v.get()
        win.destroy()
        d = deepcopy(desk.doc)
        if shape != DEFAULT:
            d["shape"] = shape
        else:
            d.pop("shape", None)
        if preset is not None:
            arr = PRESETS.get(preset, [])
            d = automation.save_lane(
                d,
                "tension",
                {
                    "enabled": True,
                    "points": [[i / (len(arr) - 1), v] for i, v in enumerate(arr)],
                },
            )
        if d != desk.doc:
            desk.commit(d, "已更新设置 · 重新生成时应用写作参数")

    def reset():
        choose("自动")
        shape["take"] = 0
        for k, v in scales.items():
            v.set(DEFAULT[k])

    for title, fn in (("重置本页", reset), ("取消", win.destroy), ("应用设置", save)):
        ttk.Button(bottom, text=title, command=fn, width=14).pack(side="left", padx=6)
    win.bind("<Escape>", lambda e: win.destroy())
    win.bind("<Return>", lambda e: save())
    return win
