"""Spotting sheet for a constant-tempo 4/4 score, relative to the cue start."""

import csv
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cloud_panel


def timestamp(beat, bpm):
    minutes, rest = divmod(round(beat * 60000 / bpm), 60000)
    seconds, millis = divmod(rest, 1000)
    return f"{minutes:02}:{seconds:02}.{millis:03}"


@dataclass(frozen=True)
class Cue:
    name: str
    start: int
    end: int

    def row(self, bpm):
        return (self.name, f"{self.start//4+1}–{self.end//4}",
                timestamp(self.start, bpm), timestamp(self.end, bpm),
                timestamp(self.end-self.start, bpm))


def sections(score):
    return [Cue(p["name"], p["startQN"], p["endQN"]) for p in score["sections"]]


COLUMNS = ("段落", "小节", "入点", "出点", "时长")


def export(path, score, bpm):
    with Path(path).open("w", newline="", encoding="utf-8-sig") as stream:
        write = csv.writer(stream).writerow
        write((*COLUMNS, "BPM"))
        for cue in sections(score):
            name, *values = cue.row(bpm)
            # Imported section names are text, including when opened in Excel.
            if name.lstrip().startswith(("=", "+", "-", "@")):
                name = "'" + name
            write((name, *values, bpm))


def locate(desk, cue):
    """Move the ruler, without authorizing automatic changes to any notes."""
    desk.stop()
    desk.pending_block = desk.sel = None
    desk.inline = False
    desk.span = (cue.start, cue.end)
    desk.head = cue.start
    desk.roll.pan(dx=cue.start-desk.roll.left)
    desk.status = f"{cue.name}  ·  {timestamp(cue.start, desk.bpm)}  ·  右键选区查看建议"
    desk.c.focus_set()
    desk.draw()


def show(desk):
    if desk.busy or desk.preview:
        desk.status = "请先结束当前生成或试听对比"
        desk.draw()
        return
    win, box = cloud_panel.dialog(desk.root, "Concorde  /  配乐时间表")
    source, bpm = desk.doc, desk.bpm
    cues = sections(source)
    ttk.Label(box, text=f"配乐时间表     {bpm} BPM     4/4     {timestamp(source['lengthQN'], bpm)}",
              font=("", 14, "bold")).grid(sticky="w")
    ttk.Label(box, text="时间从工程起点算起。双击段落定位到标尺，右键钢琴窗可查看改写建议。"
              ).grid(sticky="w", pady=(6, 12))
    table = ttk.Treeview(box, columns=COLUMNS, show="headings", selectmode="browse",
                         height=min(10, len(cues)))
    for key, width in zip(COLUMNS, (170, 74, 106, 106, 106)):
        table.heading(key, text=key)
        table.column(key, width=width, anchor="center")
    table.grid(sticky="ew")
    current = "0"
    for index, cue in enumerate(cues):
        table.insert("", "end", iid=str(index), values=cue.row(bpm))
        if cue.start <= desk.head < cue.end:
            current = str(index)
    table.selection_set(current)
    table.focus(current)
    table.see(current)

    def jump(event=None):
        if event is not None and event.type == tk.EventType.ButtonPress and not table.identify_row(event.y):
            return
        if not table.selection():
            return
        cue = cues[int(table.selection()[0])]
        win.destroy()
        if source is desk.doc and not desk.busy and not desk.preview and desk.bpm == bpm:
            locate(desk, cue)

    def save():
        path = filedialog.asksaveasfilename(parent=win, defaultextension=".csv",
                                            filetypes=[("配乐时间表", "*.csv")])
        if path:
            try:
                export(path, source, bpm)
            except OSError as exc:
                messagebox.showerror("导出失败", str(exc), parent=win)
            else:
                desk.status = "已导出 " + Path(path).name
                desk.draw()

    table.bind("<Double-1>", jump)
    table.bind("<Return>", jump)
    buttons = ttk.Frame(box)
    buttons.grid(sticky="ew", pady=(14, 0))
    ttk.Button(buttons, text="导出 CSV", command=save).pack(side="left")
    ttk.Button(buttons, text="定位段落", command=jump).pack(side="right")
    ttk.Button(buttons, text="关闭", command=win.destroy).pack(side="right", padx=8)
    cloud_panel.place(win, table)
