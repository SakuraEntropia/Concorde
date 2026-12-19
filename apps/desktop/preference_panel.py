"""Consent, review and explicit feedback for the Composer's local suggestions."""

from tkinter import messagebox, ttk
import tkinter as tk

import cloud_panel
import preferences
import suggestions


def describe(event):
    action, key, *other = event
    name = preferences.WORDS[key]
    if action == "prefer":
        return f"更喜欢「{name}」胜过「{preferences.WORDS[other[0]]}」"
    return ("采纳" if action == "accept" else "拒绝") + f"「{name}」"


def confirm_choice(panel, item, action):
    store = panel.preferences
    if not preferences.eligible(item) or not store.read().enabled:
        return
    event = (action, item.value.concept)
    if not messagebox.askyesno(
        "本地偏好", f"已{describe(event)}。也将这次选择用于今后的本地建议排序吗？",
        detail="选“否”只更改草稿。可在「偏好」中暂停或删除记录。",
        default="no", parent=panel.frame,
    ):
        return
    try:
        if store.record(*event):
            return
    except (OSError, ValueError):
        pass
    messagebox.showwarning("本地偏好", "未能记录偏好，草稿决定已保留。", parent=panel.frame)


def open_settings(panel):
    window, box = cloud_panel.dialog(panel.desk.root, "Concorde  /  本地偏好")
    store = panel.preferences
    doc = panel.doc
    status = ttk.Label(box, font=("", 13, "bold"))
    status.grid(sticky="w")
    ttk.Label(box, wraplength=480, justify="left", text=(
        "默认关闭。开启后，仅在这台设备上跨工程调整本地关键词建议顺序。"
        "只存你再次确认的单项采纳、拒绝和主动比较的关键词编号与结果，"
        f"最多保留最近 {preferences.LIMIT} 条。不记录浏览、试听、提示词、乐谱、音频或密钥，不上传。"
        "\n每个词至少 3 票且净差至少 2 票才调整。每次最多优先一项、后移一项。"
        "暂停后停止记录并恢复基础排序。"
    )).grid(sticky="ew", pady=(8, 12))
    controls = ttk.Frame(box)
    controls.grid(sticky="w")
    log = tk.Listbox(box, height=6, width=48, exportselection=False)
    log.grid(row=3, column=0, sticky="ew", pady=10)
    scroll = ttk.Scrollbar(box, command=log.yview)
    scroll.grid(row=3, column=1, sticky="ns", pady=10)
    log.configure(yscrollcommand=scroll.set)

    candidates = {}
    if doc and doc.raw == panel.raw:
        for item in suggestions.pending(doc):
            if preferences.eligible(item) and suggestions.compatible(doc, item):
                candidates[item.value.concept] = preferences.WORDS[item.value.concept]
    keys = tuple(candidates)
    pair = ttk.LabelFrame(box, text="比较当前待选词 · 只影响排序，不修改草稿", padding=8)
    pair.grid(row=4, column=0, sticky="ew")
    selectors = []
    for n, label in enumerate(("更喜欢", "相比于")):
        ttk.Label(pair, text=label).grid(row=0, column=2*n, padx=4)
        field = ttk.Combobox(pair, state="readonly", width=12, values=tuple(candidates.values()))
        field.grid(row=0, column=2*n+1)
        selectors.append(field)
    notice = ttk.Label(box, wraplength=480)
    notice.grid(row=5, column=0, sticky="w", pady=8)

    def refresh(message=""):
        profile = store.read()
        mode = "已开启" if profile.enabled else "已暂停" if profile.events else "已关闭"
        status.configure(text=f"本地偏好 · {mode}　{len(profile.events)} 条记录")
        toggle.configure(text="暂停学习" if profile.enabled else "开启学习",
                         state="disabled" if profile.unreadable else "normal",
                         command=lambda: change(lambda: store.set_enabled(not profile.enabled)))
        log.delete(0, "end")
        for event in reversed(profile.events):
            log.insert("end", describe(event))
        active = profile.enabled and len(keys) >= 2
        for field in selectors:
            field.set("")
            field.configure(state="readonly" if active else "disabled")
        compare.configure(state="normal" if active else "disabled")
        if profile.unreadable:
            message = "无法读取偏好，已停用。可检查文件或删除本地数据。"
        elif profile.enabled and not active and not message:
            message = "请先在草稿中分析出至少两个可比较的本地关键词。"
        notice.configure(text=message or "记录按从新到旧排列。每次比较给左侧一票支持、右侧一票反对。")

    def change(operation, question=None):
        if question and not messagebox.askyesno("本地偏好", question, default="no", parent=window):
            return
        try:
            result = operation()
        except (OSError, ValueError):
            refresh("无法保存更改，请检查本地文件权限。")
            return
        refresh("未记录，请检查当前开关。" if result is False else "已更新本地偏好。")
        if panel.doc:
            panel.refresh_rows()

    def vote():
        a, b = (field.current() for field in selectors)
        if a < 0 or b < 0 or a == b:
            notice.configure(text="请明确选择两个不同的关键词。")
        elif doc is not panel.doc or doc.raw != panel.raw:
            notice.configure(text="草稿已变化，请关闭后重新打开偏好。")
        else:
            change(lambda: store.record("prefer", keys[a], keys[b]))

    toggle = ttk.Button(controls)
    toggle.pack(side="left")
    ttk.Button(controls, text="重置记录", command=lambda: change(
        store.reset, "清空全部偏好记录并保留当前开关？")).pack(side="left", padx=8)
    ttk.Button(controls, text="删除本地数据", command=lambda: change(
        store.delete, "删除偏好文件、清空记录并关闭学习？")).pack(side="left")
    compare = ttk.Button(pair, text="记录比较", command=vote)
    compare.grid(row=0, column=4, padx=8)
    close = ttk.Button(box, text="关闭", command=window.destroy)
    close.grid(row=6, column=0, sticky="e")
    refresh()
    cloud_panel.place(window, close)
