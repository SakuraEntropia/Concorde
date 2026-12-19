"""Piano roll context menu and reviewable, selection-scoped agent actions."""

import json
import tkinter as tk
from tkinter import ttk

from arrangement import LABELS
import cloud_panel
import score_agent
from cue_sheet import timestamp
from session import ROLES, RequestIssue


def selection_menu(desk, event):
    if desk.busy or desk.preview:
        return "break"
    keyboard = event.keysym == "F10"
    if not keyboard and desk.inside_lane(event):
        return desk.erase_event(event)
    if not keyboard and not (desk.left <= event.x < desk.split and desk.top <= event.y < desk.bottom):
        return
    role = ROLES[desk.role]
    a, b = desk.span
    at = desk.piano_beat(event.x) if not keyboard else a
    note = next((n for n in desk.doc[role] if (
        n[0] == desk.sel if keyboard else
        n[1] <= at < n[1]+n[2] and n[3] == desk.piano_pitch(event.y))), None)
    only = None
    if desk.pending_block and (keyboard or desk.pending_block[1][0] <= at < desk.pending_block[1][1]):
        only, (a, b) = desk.pending_block
    elif not (a <= at < b and (a, b) != (0, desk.doc["lengthQN"])):
        if note:
            a, b = note[1], note[1] + note[2]
            only = {note[0]} if not desk.locked(note[0]) and not note[5] and role not in desk.protected else set()
        elif not keyboard:
            a = int(at)
            b = min(a+1, desk.doc["lengthQN"])
    try:
        region = score_agent.select(desk.doc, role, (a, b), desk.protected, only)
    except RequestIssue as exc:
        desk.status = str(exc)
        desk.draw()
        return "break"

    def activate():
        desk.inline = False
        desk.pending_block = None
        desk.sel = None
        desk.span = region.span
        desk.draw()

    def command(fn):
        def run():
            activate()
            fn()
        return run

    def on_note(fn):
        def run():
            desk.sel = note[0]
            fn()
        return command(run)

    if hasattr(desk, "popup"):
        desk.popup.destroy()
    desk.popup = menu = tk.Menu(desk.root, tearoff=False)
    scope = f"{LABELS[desk.role]}  ·  {a:g}–{b:g} 拍（从 0 起）  ·  可改 {len(region.ids)} 音"
    menu.add_command(label=scope, state="disabled")
    menu.add_separator()
    if region.writable:
        for label, advise in (("下一步建议…", True), ("描述这段怎么改…" if region.ids else "写入这段空白…", False)):
            menu.add_command(label=label, command=command(lambda suggest=advise: open_plan(desk, region, suggest)))
    else:
        menu.add_command(label="受保护、连音或跨界 · 只读", state="disabled")
    menu.add_command(label="试听选区与前后文", command=command(lambda: desk.play(True)))
    menu.add_command(label="查看乐谱代码…", command=command(lambda: cloud_panel.score_code(desk)))
    if note:
        menu.add_separator()
        locked = desk.locked(note[0])
        menu.add_command(label="解锁音高" if locked else "锁定音高", command=on_note(desk.toggle_lock))
        menu.add_command(label="删除音符", accelerator="Delete", command=on_note(desk.erase_event),
                         state="disabled" if locked or role in desk.protected or note[5] else "normal")
    menu.add_separator()
    menu.add_command(label="模型设置 · 本地 / API…", command=lambda: cloud_panel.settings(desk))
    try:
        x, y = desk.c.winfo_pointerxy() if keyboard else (event.x_root, event.y_root)
        menu.tk_popup(x, y)
    finally:
        menu.grab_release()
    return "break"


def open_plan(desk, region, suggest=True):
    source = desk.doc
    a, b = region.span
    w, box = cloud_panel.dialog(desk.root, "Concorde  /  选区创作")
    ttk.Label(box, text=f"{LABELS[desk.role]}    {a:g} → {b:g} 拍（从 0 起）",
              font=("", 15, "bold")).grid(sticky="w")
    ttk.Label(box, text=f"配乐时间   {timestamp(a, desk.bpm)}  →  {timestamp(b, desk.bpm)}").grid(sticky="w")
    mode = f"替换 {len(region.ids)} 个音" if region.ids else "在空白处写入"
    ttk.Label(box, text=f"只在这条轨道{mode}，保留其余声部及 {region.blocked} 个受保护或未选音。"
              ).grid(sticky="w", pady=(4, 12))
    ideas = score_agent.suggestions(source, region, local_midi=desk.local_model)
    choice = ttk.Combobox(box, values=[i[0] for i in ideas], state="readonly")
    choice.grid(sticky="ew")
    reason = ttk.Label(box, wraplength=490)
    reason.grid(sticky="w", pady=6)
    ttk.Label(box, text="修改指令 · 可写入场景、同步拍和需要保留的特征").grid(sticky="w")
    prompt = tk.Text(box, height=4, width=52, wrap="char", undo=True, padx=8, pady=6,
                     bg="#22272e", fg="#edf0f6", insertbackground="#7de3c2", font=("", 11))
    prompt.grid(sticky="ew", pady=6)
    status = ttk.Label(box, wraplength=490)
    status.grid(sticky="w")
    actions = ttk.Frame(box)
    actions.grid(sticky="ew", pady=(14, 0))

    def fill(*_):
        _, why, text = ideas[choice.current()]
        reason.configure(text=why)
        prompt.delete("1.0", "end")
        prompt.insert("1.0", text)

    def current():
        if (desk.doc is not source or desk.busy or desk.preview or desk.span != region.span
                or ROLES[desk.role] != region.role or region.role in desk.protected):
            status.configure(text="工程或选区已变化，请关闭后重新框选。")
            return False
        return True

    def refresh():
        connected = bool(desk.cloud and not desk.offline)
        ask.configure(state="normal" if connected and not desk.local_model else "disabled")
        generate.configure(state="normal" if connected and (
            not desk.local_model or desk.cloud.ready()) else "disabled")
        if desk.local_model:
            status.configure(text=(desk.cloud.model + " · 只在本机生成。文字建议需连接云端。"
                                   if desk.cloud.ready() else desk.cloud.setup_hint()))
            return
        status.configure(text=(
            "DeepSeek · 请求建议只发送选区音符、速度与指令，计费一次。生成会发送整谱、指令及最近六轮采纳对话，"
            + ("含独立评论最多五次请求。" if desk.critic else "最多四次请求。")
            if connected else "本地建议可直接查看。云端建议及生成需先连接自己的 API Key。"))

    def connect():
        previous = desk.local_model
        cloud_panel.settings(desk, w)
        if w.winfo_exists():
            w.grab_set()
            if previous != desk.local_model:
                selected = choice.current()
                # Refresh built-in examples, never overwrite a user's own edit.
                unchanged = (selected >= 0
                             and prompt.get("1.0", "end-1c") == ideas[selected][2])
                ideas[:] = score_agent.suggestions(source, region, local_midi=desk.local_model)
                choice.configure(values=[i[0] for i in ideas])
                if unchanged:
                    choice.current(0)
                    fill()
                else:
                    choice.set("")
                    reason.configure(text="已保留手写指令，也可选择当前引擎的建议。")
            refresh()

    def request():
        if not current() or not desk.cloud or desk.local_model:
            return
        text = prompt.get("1.0", "end-1c").strip()
        if len(text) > 1000:
            status.configure(text="请将指令缩短至 1000 字以内。")
            return
        client = desk.cloud
        payload = score_agent.advice_request(client.model, source, region, text, desk.bpm)
        job = desk.pool.submit(client.call, payload)
        for button in (ask, generate, settings):
            button.configure(state="disabled")
        status.configure(text="正在分析选区… 关闭窗口可忽略结果，已发出的请求可能计费。")

        def done():
            if not job.done():
                w.after(60, done)
                return
            settings.configure(state="normal")
            refresh()
            if not current() or client is not desk.cloud or text != prompt.get("1.0", "end-1c").strip():
                status.configure(text="选区、模型或指令已变更，已忽略建议。")
                return
            try:
                suggestion = score_agent.read_advice(job.result())
            except Exception:
                status.configure(text="未收到可用建议，原指令已保留。")
                return
            why, proposal = suggestion
            ideas.append((f"Agent 建议 · {len(ideas)+1}", why,
                          f"{text}\n参考改法：{proposal}" if text else proposal))
            choice.configure(values=[i[0] for i in ideas])
            choice.current(len(ideas)-1)
            fill()

        w.after(60, done)

    def submit():
        if not current() or not desk.cloud:
            return
        text = prompt.get("1.0", "end-1c").strip()
        if not 1 <= len(text) <= 1000:
            status.configure(text="请填写 1 到 1000 字的修改指令。")
            return
        w.destroy()
        desk.composer.hide()
        desk.send(text, block=region.block())

    choice.bind("<<ComboboxSelected>>", fill)
    if suggest:
        choice.current(0)
        fill()
    else:
        reason.configure(text="可手写要求，或从上方选择一种改法。")
    settings = ttk.Button(actions, text="模型设置", command=connect)
    settings.pack(side="left")
    ask = ttk.Button(actions, text="请 Agent 建议", command=request)
    ask.pack(side="left", padx=6)
    generate = ttk.Button(actions, text="生成选区预览", command=submit)
    generate.pack(side="right")
    ttk.Button(actions, text="取消", command=w.destroy).pack(side="right", padx=6)
    refresh()
    cloud_panel.place(w, prompt)
