"""Inspect, audition and adopt a whole-song program without invoking a provider."""

from copy import deepcopy
import json
import tkinter as tk
from tkinter import filedialog, ttk

import cloud_panel
import music_program as mp
from session import RequestIssue, ROLES

FILTER = [("Music Program", "*.json")]

LABELS = {
    "create_motif": "创建动机", "place": "放置", "repeat": "重复", "transpose": "移调",
    "invert": "倒影", "retrograde": "逆行", "augment": "时值扩张", "diminish": "时值缩减",
    "imitate": "模仿", "fragment": "动机截取", "velocity_curve": "力度曲线",
    "rhythm_variation": "节奏变奏",
}


def describe(result):
    """Show actual emitted notes, not the keyword audition examples."""
    events = {n[0]: n for role in ROLES for n in result.score[role]}
    lines = ["执行记录 · 每四分音符 12 格 · 音高 / 时值 / 力度"]
    for row in result.trace:
        op = row["op"]
        source = row["input"] or "音符"
        lines.append(f"{row['step']}. {LABELS[op]} · {source} → {row['output']} · 检查通过")
        ids = row["events"]
        if not ids:
            lines.append(f"   动机 {len(row['params']['notes'])} 音，尚未放置")
            continue
        notes = [events[key] for key in ids[:5]]
        preview = "  ".join(f"{p}/{round(d * mp.GRID)}/{v}" for _, _, d, p, v, _ in notes)
        lines.append(f"   {row['track']} 起点 {row['start']} 格，{len(ids)} 音 · " +
                     preview + (" …" if len(ids) > len(notes) else ""))
    return "\n".join(lines)


def open_program(panel):
    desk = panel.desk
    panel.stop_request()
    player = panel.listener
    player.stop()
    w, box = cloud_panel.dialog(desk.root, "Concorde  /  音乐程序")
    ttk.Label(box, text="本地整曲 · 示例要求「8小节，速度96，钢琴开头，全程无鼓」\n"
              "加载将使用文件内的意图。采纳会替换整曲，保留工程锁，可撤销。").grid(sticky="w")
    area = tk.Text(box, name="program", width=76, height=18, wrap="char", state="disabled",
                   bg="#1b1d21", fg="#edf0f6", padx=8, pady=6)
    area.grid(row=1, column=0, sticky="ew", pady=8)
    scroll = ttk.Scrollbar(box, command=area.yview)
    scroll.grid(row=1, column=1, sticky="ns", pady=8)
    area.configure(yscrollcommand=scroll.set)
    status = ttk.Label(box, name="report", wraplength=560, width=70,
                       text="请先编译确认意图，或加载已有的程序 JSON。")
    status.grid(row=2, sticky="w")
    bar = ttk.Frame(box)
    bar.grid(row=3, sticky="ew", pady=(12, 0))
    program = result = original = timer = None

    def notify(text, playing=False):
        status.configure(text=text[:300])
        listen.configure(text="停止试听" if playing else "试听乐谱")

    def reset():
        nonlocal result, program
        player.stop()
        program = result = None
        for button in (again, export, listen, accept):
            button.state(["disabled"])
        area.configure(state="normal")
        area.delete("1.0", "end")
        area.configure(state="disabled")

    def run(packet):
        nonlocal original, timer
        reset()
        original = deepcopy(desk.doc)
        notify("正在本地执行和校验…")
        for button in (build, load):
            button.state(["disabled"])
        job = desk.pool.submit(mp.execute, packet, original)

        def done():
            nonlocal program, result, timer
            timer = None
            if not job.done():
                timer = w.after(25, done)
                return
            for button in (build, load):
                button.state(["!disabled"])
            try:
                candidate = job.result()
                if panel.locked:
                    confirmed = panel.doc.compile()
                    if (panel.raw != panel.doc.raw or confirmed.references
                            or confirmed.intent != mp.Intent.from_packet(packet["input"]["intent"])):
                        raise RequestIssue("程序与已锁定草稿不一致，请重新编译或先解锁。")
            except RequestIssue as exc:
                notify(str(exc))
                return
            program, result = packet, candidate
            # Keep the exact parameters and event IDs available below the summary.
            lines = [f"{i}. {json.dumps(step, ensure_ascii=False)}"
                     for i, step in enumerate(program["operations"], 1)]
            info = {k: v for k, v in program.items() if k != "operations"}
            area.configure(state="normal")
            area.insert("1.0", describe(result) + "\n\n程序步骤\n" + "\n".join(lines)
                        + "\n\n" + json.dumps(info, ensure_ascii=False, indent=2)
                        + "\n\n逐步检查与事件 ID\n" + json.dumps(result.trace, ensure_ascii=False, indent=2))
            area.configure(state="disabled")
            for button in (again, export, listen, accept):
                button.state(["!disabled"])
            song = result.score
            notify(f"已校验 · {song['lengthQN'] // 4} 小节 · {result.bpm} BPM · "
                   f"{sum(len(song[r]) for r in ROLES)} 音 · {sum(c.strict for c in result.checks)} 项硬约束通过。"
                   "试听使用内置音色。")

        timer = w.after(25, done)

    def compile_draft():
        reset()
        if not panel.doc or panel.raw != panel.doc.raw:
            notify("请先关闭窗口，重新分析并确认意图。")
            return
        try:
            run(mp.compile_program(panel.doc, desk.doc, bpm=desk.bpm, modern=desk.modern))
        except RequestIssue as exc:
            notify(str(exc))

    def load_file():
        name = filedialog.askopenfilename(parent=w, filetypes=FILTER)
        if name:
            reset()
            try:
                run(mp.read(name))
            except (OSError, RequestIssue) as exc:
                notify(str(exc))

    def save_file():
        player.stop()
        name = filedialog.asksaveasfilename(parent=w, filetypes=FILTER, defaultextension=".json",
                                            initialfile="music.program.json")
        if name:
            try:
                mp.save(name, program)
                notify("已导出程序，含意图、锁定音和曲线快照。")
            except (OSError, ValueError) as exc:
                notify(str(exc))

    def audition():
        if player.job:
            player.stop()
        else:
            player.play_score(result.score, result.bpm, notify)

    def adopt():
        if desk.doc != original or desk.busy or desk.preview:
            notify("工程已更改，请再次执行。")
            return
        w.destroy()
        panel.visible = False
        desk.c.focus_set()
        desk.checks = result.checks
        desk.last_run = None
        desk.role = next(i for i, r in enumerate(ROLES) if result.score[r])
        desk.sel = None
        desk.span = (0, result.score["lengthQN"])
        desk.head = 0
        desk.message = "已采纳音乐程序 · 可撤销，按空格试听"
        desk.commit(result.score, desk.message, bpm=result.bpm, version="音乐程序")
        desk.fit()

    def button(label, command):
        b = ttk.Button(bar, text=label, command=command)
        b.pack(side="left", padx=2)
        return b

    build = button("按确认意图编译", compile_draft)
    load = button("加载并执行", load_file)
    again = button("再次执行", lambda: run(program))
    export = button("导出程序", save_file)
    listen = button("试听乐谱", audition)
    accept = button("采纳整曲", adopt)
    button("关闭", w.destroy)

    def close(event):
        if event.widget == w:
            if timer is not None:
                w.after_cancel(timer)
            player.notify = None
            player.stop()

    reset()
    w.bind("<Destroy>", close)
    cloud_panel.place(w, build)
