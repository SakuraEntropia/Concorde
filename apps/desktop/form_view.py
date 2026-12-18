"""A readable view of the phrase plan, without compiler diagnostics."""

import tkinter as tk
from tkinter import ttk
from phrase_plan import inspect
from orchestration import regions
from arrangement import LABELS
from session import ROLES

ACTIONS = {
    "statement": "引出旋律",
    "contrast": "换一条旋律",
    "answer": "回应上一句",
    "recall": "主题回来",
    "tonic_return": "副题回到主调",
    "sequence": "移高或移低",
    "variation": "保留开头，换结尾",
    "invert": "反向走",
    "diminish": "缩短节奏",
    "augment": "拉长节奏",
    "phase": "错开重复",
    "thin": "渐渐稀疏",
}


def show_form(desk):
    doc = desk.active()
    w = tk.Toplevel(desk.root)
    w.title("Concorde   /   听曲式")
    w.transient(desk.root)
    w.geometry("932x450")
    w.configure(bg="#1b1d21")
    tk.Label(
        w,
        text=f"{doc['genre']}    ·    {doc['lengthQN'] // 4} 小节       双击一行，从这里试听",
        bg="#1b1d21",
        fg="#7de3c2",
    ).pack(pady=12)
    f = tk.Frame(w)
    f.pack(expand=True, fill="both", padx=14, pady=(0, 14))
    columns = ("小节", "段落", "旋律怎么走", "来自", "句尾", "进入 / 退出")
    table = ttk.Treeview(f, columns=columns, show="headings", selectmode="browse")
    for c, width in zip(columns, [68, 122, 148, 85, 120, 330]):
        table.heading(c, text=c, anchor="w")
        table.column(c, width=width, minwidth=50)
    bar = ttk.Scrollbar(f, command=table.yview)
    table.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    phrases = inspect(doc)
    for i, q in enumerate(phrases):
        a, b = q["startQN"], q["endQN"]
        name = doc["sections"][q["section"]]["name"]
        origin = "—" if q["sourceQN"] is None else f"第 {q['sourceQN'] // 4 + 1} 小节"
        label = ACTIONS[q["action"]]
        if q["headRetained"] is False:
            label = "开头有变化"
        tail = {"": "—", "half": "停在半路", "authentic": "落稳"}[q["cadence"]]
        if q["cadenceMet"] is False:
            tail = "自由收尾"
        if desk.control and q["cadence"]:
            tail += f" · {q['key']} 大调"
        moves = []
        for r, label_name in zip(ROLES, LABELS):
            blocks = regions(doc[r], gap=3)
            if any(a <= start < b for start, _ in blocks):
                moves.append("+" + label_name)
            if any(a < end <= b for _, end in blocks):
                moves.append("−" + label_name)
        table.insert(
            "",
            "end",
            iid=str(i),
            values=(
                f"{a // 4 + 1}–{b // 4}",
                name,
                label,
                origin,
                tail,
                "  ".join(moves) or "延续",
            ),
        )

    def jump(event):
        selection = table.selection()
        if not selection or doc is not desk.active() or desk.busy:
            return
        q = phrases[int(selection[0])]
        desk.stop()
        desk.head = q["startQN"]
        desk.roll.pan(dx=desk.head - desk.roll.left)
        if not desk.preview:
            desk.span = (desk.head, q["endQN"])
        w.destroy()
        desk.play()

    table.bind("<Double-1>", jump)
    table.bind("<Return>", jump)
    return w
