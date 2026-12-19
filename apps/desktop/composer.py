"""Whole-song keyword draft for the existing Tk Composer."""

from dataclasses import replace
import tkinter as tk
from tkinter import ttk

import cloud_panel
import intent_panel
import music_keywords as kw
import semantic_intent as sem
from session import RequestIssue

GROUPS = (
    ("我的要求", ("explicit", "manual", "legacy")),
    ("推断", ("inferred",)),
    ("可选建议 · 本地规则", ("ai",)),
    ("待确认", ("unresolved",)),
)
STATUS = {"accepted": "采纳", "pending": "待选", "rejected": "拒绝"}
PANEL, UP, TEXT, MUTED, MINT, RED = (
    "#1b1d21", "#272a31", "#edf0f6", "#b6bdc9", "#7de3c2", "#ff8998"
)


def analyze(raw, previous=None, genre=kw.AUTO):
    """Keep project locks even if their original clause disappears."""
    concepts = {h.id for h in kw.scan(raw) if not h.negated}
    suggest = "scene.rain" in concepts and "texture.arpeggio" not in concepts
    doc = sem.analyze(raw, previous=previous, suggestions=("分解和弦",) if suggest else ())
    if previous:
        refs = {i.ref for i in doc.items}
        keep = tuple(i for i in previous.items if i.decision.locked and i.ref not in refs)
        doc = replace(doc, items=doc.items + keep)
    if genre not in (kw.AUTO, kw.FREE) and not any(
        "genre" in i.value.parameters and (i.source != "inferred" or i.decision.locked)
        for i in doc.items
    ):
        doc = doc.with_values({"genre": genre})
    return doc


def search(query, category=None):
    term = kw.spelling(query)
    return [word for word in kw.lookup(category=category)
            if any(term in kw.spelling(name) for name in (word.id, *word.names))]


def support(value):
    if value.support == kw.REFERENCE:
        return "仅供模型参考" if not value.parameters else "部分执行 · 其余仅供模型参考"
    return value.support


def templates(word):
    """Editable examples use the same grammar as the semantic parser."""
    field = word.mapping[0] if word.mapping else None
    name = word.zh
    if field == "cues":
        return (name, f"第2小节加入{name}", f"第4小节{name}退出",
                f"前2小节无{name}", f"第3小节无{name}", f"必须出现{name}",
                f"前2小节只有{name}", f"{name}只在副歌出现", f"禁用{name}")
    if field in kw.SWITCHES:
        return (name, "不要" + name)
    if field == "sections":
        return (f"{name}4小节→尾声4小节",)
    return ({"bars": "8小节", "bpm": "速度108", "preserveFirstBars": "保留前2小节",
             "density": "密度50", "light": "明暗50", "space": "留白50",
             "timing": "律动偏移50"}.get(field, name),)


def edit_text(value):
    """Edit a single parameter even when several share one source clause."""
    params = value.parameters
    if len(params) != 1:
        return value.text
    key, number = next(iter(params.items()))
    if key in ("genre", "tension"):
        return number
    if key in kw.SWITCHES:
        return ("" if number else "不要") + intent_panel.FIELDS[key]
    if key == "bars":
        return f"{number}小节"
    if key in kw.RANGES:
        return ("速度" if key == "bpm" else intent_panel.FIELDS[key]) + str(number)
    return value.text


def keyword_dialog(parent, doc, item, apply):
    w, box = cloud_panel.dialog(parent, "Concorde  /  修改要求" if item else "Concorde  /  添加关键词")
    category = ttk.Combobox(box, values=("全部类别", *kw.CATEGORIES.values()),
                            state="readonly", width=12, name="category")
    category.current(0)
    category.grid(row=0, column=0, sticky="w")
    query = ttk.Entry(box, width=30, name="search")
    query.grid(row=0, column=1, sticky="ew", padx=(8, 0))
    results = tk.Listbox(box, height=7, exportselection=False, name="results")
    results.grid(row=1, column=0, columnspan=2, sticky="ew", pady=6)
    scroll = ttk.Scrollbar(box, command=results.yview)
    scroll.grid(row=1, column=2, sticky="ns", pady=6)
    results.configure(yscrollcommand=scroll.set)
    help_text = ttk.Label(box, wraplength=400, width=49)
    help_text.grid(row=2, column=0, columnspan=2, sticky="ew")
    ttk.Label(box, text="参数与范围可改写，例如「速度95」「第3小节加入钢琴」").grid(
        row=3, column=0, columnspan=2, sticky="w", pady=(10, 4))
    phrase = ttk.Combobox(box, name="phrase")
    phrase.grid(row=4, column=0, columnspan=2, sticky="ew")
    preview = ttk.Label(box, wraplength=400, width=49)
    preview.grid(row=5, column=0, columnspan=2, sticky="ew", pady=8)
    words = []

    def changed():
        text = phrase.get().strip()
        if item:
            return doc.decide(item.ref, "edit", text)
        new = doc.add(text)
        if len(new.items) == len(doc.items):
            raise RequestIssue("已有这项手动要求，请在列表中修改或恢复。")
        return new

    def show(*_):
        try:
            new = changed()
            items = ([i for i in new.items if i.ref == item.ref] if item
                     else new.items[len(doc.items):])
            preview.configure(text="、".join(
                (intent_panel.describe(i.value.controls) or i.value.text) +
                " · " + support(i.value) for i in items))
        except RequestIssue as exc:
            preview.configure(text=str(exc))

    def select(*_):
        if results.curselection():
            word = words[results.curselection()[0]]
            examples = templates(word)
            help_text.configure(text=word.explanation)
            phrase.configure(values=examples)
            phrase.set(examples[0])
            show()

    def refresh(*_):
        words[:] = search(query.get(), category.get() if category.current() else None)
        results.delete(0, "end")
        for word in words:
            results.insert("end", f"{kw.CATEGORIES[word.category]}    {word.zh}    {word.en}")
        if words:
            results.selection_set(0)
            results.activate(0)
            select()
        else:
            help_text.configure(text="未找到匹配词条。可在下方输入自定义要求。")
            phrase.configure(values=())
            phrase.set(query.get())
            show()

    def submit(*_):
        try:
            new = changed()
        except RequestIssue as exc:
            preview.configure(text=str(exc))
            return
        w.destroy()
        apply(new, item.ref if item else new.items[-1].ref)

    query.variable = tk.StringVar(w)
    query.configure(textvariable=query.variable)
    trace = query.variable.trace_add("write", refresh)
    query.bind("<Destroy>", lambda e: query.variable.trace_remove("write", trace))
    category.bind("<<ComboboxSelected>>", refresh)
    results.bind("<<ListboxSelect>>", select)
    results.bind("<Double-Button-1>", submit)
    phrase.bind("<KeyRelease>", show)
    phrase.bind("<<ComboboxSelected>>", show)
    for widget in (query, results, phrase):
        widget.bind("<Return>", submit)
    ttk.Button(box, text="取消", command=w.destroy).grid(row=6, column=0, sticky="w")
    ttk.Button(box, text="修改并采纳" if item else "添加并采纳",
               command=submit, name="apply").grid(row=6, column=1, sticky="e")
    word = kw.BY_ID.get(item.value.concept) if item else None
    query.variable.set(word.zh if word else item.value.text if item else "")
    if item:
        phrase.set(edit_text(item.value))
        show()
    cloud_panel.place(w, phrase if item else query)


class Composer:
    def __init__(self, desk):
        self.desk = desk
        self.doc = None
        self.visible = False
        self.rows = {}
        self.open_button = ttk.Button(desk.root, style="Drop.TButton", command=self.open)
        self.open_button.bind("<Return>", lambda e: self.open())
        self.frame = f = tk.Frame(desk.root, bg=PANEL, padx=12, pady=8)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(3, weight=1)

        def row(n):
            bar = tk.Frame(f, bg=PANEL)
            bar.grid(row=n, column=0, sticky="ew", pady=3)
            return bar

        def button(parent, text, command, style="Drop"):
            b = ttk.Button(parent, text=text, width=1, command=command, style=style + ".TButton")
            b.pack(side="left", fill="x", expand=True, padx=2, ipady=2)
            b.bind("<Return>", lambda e: (b.invoke(), "break")[1])
            return b

        head = row(0)
        tk.Label(head, text="意图草稿", font=("", -15, "bold"), bg=PANEL, fg=MINT).pack(
            side="left", padx=(0, 8))
        button(head, "取消草稿", self.cancel)
        button(head, "收起", self.hide)
        self.input_area = row(1)
        self.input_area.configure(height=58)
        tools = row(2)
        button(tools, "重新分析 · 本地", self.analyze)
        button(tools, "＋ 添加关键词", lambda: self.edit(False))
        table = row(3)
        table.grid_configure(sticky="nsew")
        style = ttk.Style(f)
        style.configure("Draft.Treeview", background=UP, fieldbackground=UP,
                        foreground=TEXT, font=("", -13), rowheight=25, indent=10,
                        borderwidth=0)
        style.map("Draft.Treeview", background=[("selected", "#315459")],
                  foreground=[("selected", TEXT)])
        self.tree = tree = ttk.Treeview(table, columns=("choice", "support"), height=3,
                                        show="tree", selectmode="browse", style="Draft.Treeview")
        tree.column("#0", width=120, minwidth=90)
        for key, size in (("choice", 50), ("support", 58)):
            tree.column(key, width=size, minwidth=size, stretch=False, anchor="center")
        tree.tag_configure("group", foreground=MINT, font=("", -13, "bold"))
        tree.tag_configure("rejected", foreground=MUTED)
        scroll = ttk.Scrollbar(table, command=tree.yview)
        scroll.pack(side="right", fill="y")
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(fill="both", expand=True)
        tree.bind("<<TreeviewSelect>>", self.selected)
        tree.bind("<FocusIn>", self.selected)
        tree.bind("<Motion>", lambda e: self.explain(tree.identify_row(e.y)))
        tree.bind("<Leave>", self.selected)
        tree.bind("<Return>", lambda e: (self.edit(True), "break")[1])
        tree.bind("<Delete>", lambda e: (self.act("delete"), "break")[1])
        self.help = tk.Label(f, bg=PANEL, fg=MUTED, justify="left", anchor="w",
                             font=("", -12), height=3, width=1)
        self.help.grid(row=4, column=0, sticky="ew")
        actions = row(5)
        self.buttons = {}
        for key, name in (("accept", "采纳"), ("reject", "拒绝"), ("restore", "恢复"),
                          ("edit", "修改"), ("lock", "锁定"), ("delete", "删除")):
            self.buttons[key] = button(actions, name, lambda k=key: self.act(k))
        summary = row(6)
        self.summary = tk.Text(summary, bg=UP, fg=TEXT, font=("", -13), height=4, width=1,
                               wrap="char", padx=6, pady=5, relief="flat", cursor="arrow")
        scroll = ttk.Scrollbar(summary, command=self.summary.yview)
        scroll.pack(side="right", fill="y")
        self.summary.configure(yscrollcommand=scroll.set)
        self.summary.pack(fill="x", expand=True)
        footer = row(7)
        button(footer, "12 项参数", self.parameters)
        self.confirm = button(footer, "按确认意图生成", self.generate, "Keep")
        self.reset()

    @property
    def locked(self):
        return bool(self.doc and any(i.decision.locked for i in self.doc.items))

    @property
    def raw(self):
        return self.desk.entry.get("1.0", "end-1c").strip()

    def layout(self, x, width, height):
        self.open_button.place_forget()
        d = self.desk
        if d.busy or d.preview or d.control or d.pending_block:
            self.visible = False
        if not self.visible:
            self.frame.place_forget()
            return False
        for w in (d.seed_button, d.example_button, d.transcript, d.scroll_chat, d.submit):
            w.place_forget()
        self.frame.place(x=x+1, y=55, width=width-1, height=height-79)
        self.frame.lift()
        self.help.configure(wraplength=width-30)
        d.entry.place(in_=self.input_area, x=0, y=0, relwidth=1, width=-18, height=58)
        d.scroll_input.place(in_=self.input_area, relx=1, x=-14, y=0, width=14, height=58)
        d.entry.lift()
        d.scroll_input.lift()
        return True

    def open(self):
        if self.desk.busy or self.desk.preview or self.desk.control or self.desk.pending_block:
            return
        self.visible = True
        self.desk.draw()
        if self.doc and not self.raw:
            self.desk.entry.insert("1.0", self.doc.raw)
        if not self.doc or self.raw != self.doc.raw:
            self.analyze()
        else:
            self.update(self.doc)

    def hide(self):
        self.visible = False
        self.desk.entry.focus_set()
        self.desk.draw()

    def reset(self):
        self.doc = None
        self.visible = False
        self.rows.clear()
        self.tree.delete(*self.tree.get_children())
        self.selected()
        self.confirm.state(["disabled"])
        self.report("")

    def cancel(self):
        locks = tuple(i for i in self.doc.items if i.decision.locked) if self.doc else ()
        self.reset()
        if locks:
            self.doc = sem.Document("", locks)
            self.desk.status = "已取消草稿，保留锁定要求。可在草稿中解锁。"
        else:
            self.desk.status = "已取消草稿"
        self.hide()

    def analyze(self):
        try:
            doc = analyze(self.raw, self.doc, self.desk.genre)
        except RequestIssue as exc:
            self.report(str(exc), True)
            self.desk.entry.focus_set()
            return
        self.update(doc)

    def report(self, text, error=False):
        self.summary.configure(state="normal", fg=RED if error else TEXT)
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", text)
        self.summary.configure(state="disabled")

    def update(self, doc, ref=None):
        self.doc = doc
        tree = self.tree
        ref = ref or tree.focus()
        self.rows = {i.ref: i for i in doc.items}
        tree.delete(*tree.get_children())
        for title, sources in GROUPS:
            items = [i for i in doc.items if i.source in sources]
            group = tree.insert("", "end", text=title, open=True, tags=("group",),
                                values=("", len(items)))
            for i in items:
                v, d = i.value, i.decision
                kind = {kw.DIRECT: "参数", kw.UNSUPPORTED: "不支持",
                        kw.REFERENCE: "部分" if v.parameters else "仅参考"}[v.support]
                label = v.text
                if v.support == kw.DIRECT and v.scope != "opening":
                    label = intent_panel.describe(v.controls)
                    if v.controls.cues or v.controls.forbidden:
                        word = kw.BY_ID.get(v.concept)
                        if word:
                            label = word.zh + " · " + label
                tree.insert(group, "end", iid=i.ref, text=label, tags=(d.status,),
                            values=("已锁" if d.locked else STATUS[d.status], kind))
        if self.rows:
            if ref not in self.rows:
                ref = next(iter(self.rows))
            tree.focus(ref)
            tree.selection_set(ref)
            tree.see(ref)
        self.selected()
        tree.focus_set()
        try:
            result = doc.compile()
        except RequestIssue as exc:
            self.report("要求冲突或无效 · " + str(exc), True)
            self.confirm.state(["disabled"])
        else:
            self.confirm.state(["!disabled"])
            params = intent_panel.describe(result.intent) or "沿用默认设置"
            text = "生成参数　" + params
            if any(i.decision.status == "accepted" and i.value.support == kw.REFERENCE
                   for i in doc.items):
                text += "\n仅供模型参考　" + result.request
            self.report(text)

    def selected(self, event=None):
        ref = self.tree.focus()
        item = self.rows.get(ref)
        for key, button in self.buttons.items():
            enabled = item and (not item.decision.locked or key == "lock")
            if item and key == "lock":
                button.configure(text="解锁" if item.decision.locked else "锁定")
                enabled = item.decision.status == "accepted"
            button.state(["!disabled" if enabled else "disabled"])
        self.explain(ref)

    def explain(self, ref):
        item = self.rows.get(ref)
        if not item:
            self.help.configure(text="待选、拒绝与暂未支持的内容不参与生成。")
            return
        v = item.value
        word = kw.BY_ID.get(v.concept)
        meaning = word.explanation if word else intent_panel.describe(v.controls) or "未识别的描述"
        if v.support == kw.REFERENCE and v.parameters:
            meaning = "仅保证和声轨出现，渐入时间和方式供模型参考。"
        evidence = "手动添加" if item.source == "manual" else "依据"
        self.help.configure(text=f"{support(v)} · {meaning}\n{evidence}　{item.evidence}")

    def act(self, action):
        item = self.rows.get(self.tree.focus())
        if not item:
            return
        if action == "edit":
            self.edit(True)
            return
        if action == "lock" and item.decision.locked:
            action = "unlock"
        try:
            if action == "delete":
                if item.decision.locked:
                    raise RequestIssue("请先解锁该项。")
                doc = replace(self.doc, items=tuple(i for i in self.doc.items if i != item))
            else:
                doc = self.doc.decide(item.ref, action)
            self.update(doc)
        except RequestIssue as exc:
            self.report(str(exc), True)

    def edit(self, existing):
        item = self.rows.get(self.tree.focus()) if existing else None
        if existing and (not item or item.decision.locked):
            return
        keyword_dialog(self.desk.root, self.doc or sem.Document("", ()), item, self.update)

    def ready(self):
        if not self.doc or self.doc.raw != self.raw:
            self.report("输入已更改，请重新分析后再确认。", True)
            return False
        try:
            self.doc.compile()
        except RequestIssue as exc:
            self.report(str(exc), True)
            return False
        return True

    def parameters(self):
        if not self.visible:
            self.open()
        if self.ready():
            intent_panel.edit(self.desk, self.doc)

    def generate(self):
        if self.ready():
            self.desk.send(self.raw, intent=self.doc)
