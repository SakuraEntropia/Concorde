"""Inspect, audition and adopt a whole-song program without invoking a provider."""

from copy import deepcopy
import json
import tkinter as tk
from tkinter import filedialog, ttk

import cloud_panel
import music_program as mp
import program_repair as repair
from score_checks import TRACK_NAMES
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


def describe_patch(patch):
    stats = patch.run.stats
    scope = patch.selection
    lines = [f"局部差异 · {TRACK_NAMES[scope.track]} · 第 {scope.span[0]+1:g}–{scope.span[1]:g} 拍",
             f"命中 {len(stats.hits)} 步 · 重算 {len(stats.recomputed)} 步 · "
             f"{stats.affected} 个事件 · 算子 {stats.steps_ms:.2f} ms · 总计 {stats.total_ms:.1f} ms",
             "复用 " + "、".join(stats.hits), "重算 " + "、".join(stats.recomputed)]
    if stats.fallback:
        lines.append("全量回退 · " + stats.fallback)
    for name, role, begin, end in stats.windows:
        lines.append(f"  {name} · {TRACK_NAMES[role]} [{begin}, {end}) 格")
    lines.append("\n事件 · 起点拍 / 时值 / 音高 / 力度（起点从 0 计）")

    def note(event):
        if not event:
            return "无"
        _, t, d, p, v, _ = event[1]
        return f"{t:g}/{d:g}/{p}/{v}"

    for key, (old, new) in patch.changes.items():
        lines.append(f"{key}    {note(old)} → {note(new)}")
    return "\n".join(lines)


def open_program(panel):
    desk = panel.desk
    panel.stop_request()
    player = panel.listener
    player.stop()
    w, box = cloud_panel.dialog(desk.root, "Concorde  /  音乐程序")
    ttk.Label(box, text="本地整曲 · 示例要求「8小节，速度96，钢琴开头，全程无鼓」\n"
              "整曲采纳后可对选区预览局部修复。两种采纳都可撤销。").grid(sticky="w")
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
    project = desk.program_project
    base = desk.programs.get(id(desk.doc))
    program = result = original = timer = patch = revision = None

    def selection():
        return repair.Selection(ROLES[desk.role], desk.span, desk.sel)

    def notify(text, playing=False):
        status.configure(text=text[:300])
        listen.configure(text="停止试听" if playing else "试听乐谱")

    def reset():
        nonlocal result, program, patch, revision
        player.stop()
        program = result = patch = revision = None
        accept.configure(text="采纳整曲")
        for button in (again, export, listen, accept):
            button.state(["disabled"])
        area.configure(state="normal")
        area.delete("1.0", "end")
        area.configure(state="disabled")

    def run(packet, local=False):
        nonlocal original, timer
        reset()
        original = deepcopy(desk.doc)
        notify("正在本地执行和校验…")
        for button in inputs:
            button.state(["disabled"])
        if local:
            job = desk.pool.submit(repair.preview, base, packet, original, project=project,
                                   selection=selection(), bpm=desk.bpm, modern=desk.modern)
        else:
            job = desk.pool.submit(repair.execute, packet, project=project, doc=original)

        def done():
            nonlocal program, result, timer, patch, revision
            timer = None
            if not job.done():
                timer = w.after(25, done)
                return
            for button in inputs:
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
            program = packet
            if local:
                patch = candidate
                result = patch.result()
                revision = patch.run.revision
                accept.configure(text="采纳修复")
            else:
                result = candidate.result
                revision = candidate.revision
            # Keep the exact parameters and event IDs available below the summary.
            lines = [f"{i}. {json.dumps(step, ensure_ascii=False)}"
                     for i, step in enumerate(program["operations"], 1)]
            info = {k: v for k, v in program.items() if k != "operations"}
            area.configure(state="normal")
            summary = describe_patch(patch) if local else describe(result)
            area.insert("1.0", summary + "\n\n程序步骤\n" + "\n".join(lines)
                        + "\n\n" + json.dumps(info, ensure_ascii=False, indent=2)
                        + "\n\n逐步检查与事件 ID\n" + json.dumps(result.trace, ensure_ascii=False, indent=2))
            area.configure(state="disabled")
            for button in (export, listen, accept):
                button.state(["!disabled"])
            if local:
                if not patch.changes:
                    accept.state(["disabled"])
                notify(f"已预览 · {len(patch.changes)} 个事件变化 · 核对后采纳修复，关闭即放弃。")
                return
            again.state(["!disabled"])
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

    def load_file(local=False):
        name = filedialog.askopenfilename(parent=w, filetypes=FILTER)
        if name:
            reset()
            try:
                run(mp.read(name), local)
            except (OSError, RequestIssue) as exc:
                notify(str(exc))

    def density():
        reset()
        try:
            run(repair.density(base.packet(), selection(), int(amount.get())), True)
        except RequestIssue as exc:
            notify(str(exc))

    def save_file():
        player.stop()
        name = filedialog.asksaveasfilename(parent=w, filetypes=FILTER, defaultextension=".json",
                                            initialfile="music.program.json")
        if name:
            try:
                mp.save(name, program)
                notify("已导出程序和编译时的快照。后续手改与锁请另存工程。")
            except (OSError, ValueError) as exc:
                notify(str(exc))

    def audition():
        if player.job:
            player.stop()
        else:
            player.play_score(result.score, result.bpm, notify)

    def adopt():
        if desk.doc != original or desk.busy or desk.preview or desk.program_project is not project:
            notify("工程已更改，请再次执行。")
            return
        if patch:
            try:
                approved = patch.adopt(desk.doc, project=project, selection=selection(),
                                       bpm=desk.bpm, modern=desk.modern)
            except RequestIssue as exc:
                notify(str(exc))
                return
        else:
            approved = result
        w.destroy()
        panel.visible = False
        desk.c.focus_set()
        desk.checks = approved.checks
        desk.last_run = None
        desk.sel = None
        if patch:
            desk.message = "已采纳局部修复 · 可撤销"
        else:
            desk.role = next(i for i, r in enumerate(ROLES) if approved.score[r])
            desk.span = (0, approved.score["lengthQN"])
            desk.head = 0
            desk.message = "已采纳音乐程序 · 可撤销，按空格试听"
        desk.commit(approved.score, desk.message, bpm=approved.bpm, version="音乐程序")
        desk.programs[id(desk.doc)] = revision
        if not patch:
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
    inputs = [build, load]
    if base:
        notify("局部修复请用下方预览按钮。「加载并执行」用于替换整曲。")
        bar = ttk.Frame(box)
        bar.grid(row=4, sticky="ew", pady=(8, 0))
        scope = selection()
        ttk.Label(bar, text=f"{TRACK_NAMES[scope.track]} · 第 {scope.span[0]+1:g}–{scope.span[1]:g} 拍"
                  "   每小节音数 ").pack(side="left")
        amount = ttk.Combobox(bar, name="density", width=3, state="readonly", values=(1, 2, 4, 8))
        amount.current(2)
        amount.pack(side="left")
        inputs.extend([button("预览伴奏密度", density),
                       button("预览程序差异", lambda: load_file(True))])

    def close(event):
        if event.widget == w:
            if timer is not None:
                w.after_cancel(timer)
            player.notify = None
            player.stop()

    reset()
    w.bind("<Destroy>", close)
    cloud_panel.place(w, build)
