"""Per-track instrument and insert controls. Only explicit user actions load code."""

from copy import deepcopy
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from arrangement import LABELS
from session import ROLES
import plugin_host as host
import orchestra

BG = "#1b1d21"
INK = "#edf0f6"
MINT = "#7de3c2"


class RackWindow:
    def __init__(self, desk, track):
        self.desk = desk
        self.job = None
        self.extra = []
        self.win = w = tk.Toplevel(desk.root)
        w.title("Concorde   /   乐器和效果器")
        w.configure(bg=BG)
        w.geometry("624x525")
        w.minsize(590, 490)
        w.transient(desk.root)
        w.protocol("WM_DELETE_WINDOW", self.close)

        def row():
            f = tk.Frame(w, bg=BG)
            f.pack(fill="x", padx=15, pady=5)
            return f

        def label(parent, text):
            tk.Label(parent, text=text, bg=BG, fg=INK).pack(side="left", padx=4)

        def button(parent, text, fn):
            ttk.Button(parent, text=text, command=fn, width=len(text) + 3).pack(
                side="right", padx=2
            )

        header = row()
        label(header, "轨道")
        self.track = ttk.Combobox(header, values=LABELS, state="readonly", width=10)
        self.track.pack(side="left")
        self.track.current(track)
        self.track.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        button(header, "添加目录", self.folder)
        button(header, "重新扫描", self.scan)
        self.bank = tk.Menubutton(
            header,
            text="管弦乐 ▾",
            bg=BG,
            fg=MINT,
            activeforeground=MINT,
            activebackground=BG,
            relief="flat",
        )
        self.bank.pack(side="left", padx=6)
        menu = tk.Menu(self.bank, tearoff=False)
        self.bank.configure(menu=menu)
        for family, choices in orchestra.GROUPS.items():
            sub = tk.Menu(menu, tearoff=False)
            for number, patch_name in choices.items():
                sub.add_command(
                    label=patch_name, command=lambda n=number: self.orchestral(n)
                )
            menu.add_cascade(label=family, menu=sub)
        self.slots = {}
        for kind, title in zip(host.KINDS, ("乐器", "FX")):
            f = row()
            label(f, title)
            v = tk.StringVar()
            self.slots[kind] = v
            tk.Label(f, textvariable=v, bg=BG, fg=MINT, anchor="w", width=22).pack(
                side="left", padx=6
            )
            for caption, fn in [
                ("移除", self.remove),
                ("旁通", self.bypass),
                ("编辑", self.editor),
                ("载入所选", self.attach),
            ]:
                button(f, caption, lambda k=kind, fn=fn: fn(k))
        tools = row()
        label(tools, "搜索")
        self.query = tk.StringVar()
        ttk.Entry(tools, textvariable=self.query).pack(
            side="left", fill="x", expand=True
        )
        self.query.trace_add("write", lambda *_: self.filter())
        self.status = tk.StringVar(
            value="从「管弦乐」选择内置 VST3 音色，或在下方选择本机插件。"
        )
        tk.Label(
            w,
            textvariable=self.status,
            bg=BG,
            fg=MINT,
            wraplength=570,
            justify="left",
            anchor="w",
        ).pack(side="bottom", fill="x", padx=18, pady=10)
        f = tk.Frame(w, bg=BG)
        f.pack(fill="both", expand=True, padx=18, pady=4)
        self.list = ttk.Treeview(
            f,
            columns=("format", "name", "source"),
            show="headings",
            selectmode="browse",
        )
        for col, name, width in (
            ("format", "格式", 65),
            ("name", "插件", 240),
            ("source", "位置", 230),
        ):
            self.list.heading(col, text=name, anchor="w")
            self.list.column(col, width=width, minwidth=55)
        bar = ttk.Scrollbar(f, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(fill="both", expand=True)
        self.scan()
        self.refresh()

    @property
    def role(self):
        return ROLES[self.track.current()]

    def close(self):
        if self.job:
            self.status.set("请先关闭插件编辑器或等待载入完成。")
            return
        self.desk.panel = None
        self.win.destroy()

    def folder(self):
        folder = filedialog.askdirectory(parent=self.win, title="选择插件所在目录")
        if folder:
            self.extra.append(Path(folder))
            self.scan()

    def scan(self):
        self.paths = host.catalog([*host.roots(), *self.extra])
        self.filter()

    def filter(self):
        self.list.delete(*self.list.get_children())
        for i, p in enumerate(self.paths):
            fmt = "AU" if p.suffix.lower() == ".component" else "VST3"
            if self.query.get().casefold() in (fmt + " " + p.stem).casefold():
                self.list.insert(
                    "", "end", iid=str(i), values=(fmt, p.stem, str(p.parent))
                )

    def refresh(self):
        for kind, v in self.slots.items():
            s = self.desk.rack.get(self.role, {}).get(kind)
            v.set(
                ("旁通 · " if s["bypass"] else "") + s["name"]
                if s
                else ("内置音色" if kind == "instrument" else "无效果器")
            )

    def update(self, role, kind, slot):
        self.desk.stop()
        rack = deepcopy(self.desk.rack)
        if slot:
            rack.setdefault(role, {})[kind] = slot
        else:
            rack[role].pop(kind)
            if not rack[role]:
                del rack[role]
        self.desk.rack = rack
        self.desk.status = "已更新插件 · " + LABELS[ROLES.index(role)]
        self.status.set("已更新。按空格试听，保存工程可保留插件状态。")
        self.refresh()
        self.desk.draw()

    def remove(self, kind):
        if not self.job and kind in self.desk.rack.get(self.role, {}):
            self.update(self.role, kind, None)

    def bypass(self, kind):
        slot = self.desk.rack.get(self.role, {}).get(kind)
        if slot and not self.job:
            self.update(self.role, kind, dict(slot, bypass=not slot["bypass"]))

    def editor(self, kind):
        slot = self.desk.rack.get(self.role, {}).get(kind)
        if slot:
            self.start("editor", self.role, kind, slot)
        else:
            self.status.set("请先载入插件。")

    def orchestral(self, number):
        if not orchestra.PATH.exists():
            self.status.set("未找到本平台的管弦 VST3。请先构建 Concorde Orchestra。")
            return
        self.start("inspect", self.role, "instrument", orchestra.slot(number))

    def attach(self, kind):
        if not self.list.selection():
            self.status.set("请先在下方选择一个插件。")
            return
        path = self.paths[int(self.list.selection()[0])]
        self.start("inspect", self.role, kind, dict(path=str(path)))

    def start(self, action, role, kind, slot):
        if self.job:
            return
        self.desk.stop()
        self.status.set(
            "关闭原生编辑器后应用新音色。"
            if action == "editor"
            else "正在独立进程中载入插件…"
        )
        self.job = self.desk.host_pool.submit(host.run, action, slot=slot, kind=kind)

        def finish():
            if not self.job.done():
                self.win.after(80, finish)
                return
            job, self.job = self.job, None
            try:
                result = job.result()
            except Exception as ex:
                self.status.set(str(ex)[:160])
                return
            if "choices" in result:
                self.status.set("这个文件含多个入口，请选择对应的乐器或效果器。")
                menu = tk.Menu(self.win, tearoff=False)
                for name in result["choices"]:
                    menu.add_command(
                        label=name,
                        command=lambda n=name: self.start(
                            action, role, kind, dict(slot, name=n)
                        ),
                    )
                menu.tk_popup(
                    self.win.winfo_rootx() + 190, self.win.winfo_rooty() + 122
                )
            else:
                self.update(role, kind, result["slot"])

        finish()


def confirm_rack(root, rack):
    # Loading a project never silently executes native code or restores opaque blobs.
    paths = sorted(
        {
            v["path"]
            for slots in rack.values()
            for v in slots.values()
            if orchestra.patch_number(v) is None
        }
    )
    if not paths:
        return True
    return messagebox.askyesnocancel(
        "工程包含外部插件",
        "是否信任此工程和以下本机插件？\n选择“否”将移除这些插槽，仅打开乐谱。\n\n"
        + "\n".join(paths),
        parent=root,
    )
