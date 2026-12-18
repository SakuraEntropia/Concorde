"""Dark, modal history browser and evidence cards. The main desk remains read only."""

import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import projects
from arrangement import LABELS
from music_comparison import Audition, Comparison
from preview_panel import BG, COLORS, MINT, MUTED, SELECTED, TEXT, UP
from recommendation_engine import recommendations
from session import ROLES
from version_manager import encode, normalized

PANEL = "#1b1d21"
FONT = "Segoe UI"
GOLD = "#ffda78"


def frame(parent, **pack):
    row = tk.Frame(parent, bg=parent["bg"])
    row.pack(fill="x", **pack)
    return row


def label(parent, text, color=TEXT, size=12, **options):
    return tk.Label(
        parent,
        text=text,
        fg=color,
        bg=parent["bg"],
        font=(FONT, -size, "bold" if size > 13 else "normal"),
        **options,
    )


def button(parent, text, action, primary=False, *, side="left", expand=False):
    item = tk.Button(
        parent,
        text=text,
        command=action,
        fg=BG if primary else TEXT,
        bg=MINT if primary else UP,
        activebackground="#407168",
        activeforeground=TEXT,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        cursor="hand2",
        padx=9,
        pady=6,
        font=(FONT, -12, "bold"),
    )
    item.pack(side=side, padx=2, fill="x" if expand else "none", expand=expand)
    return item


def window(parent, title, w, h):
    win = tk.Toplevel(parent)
    win.title("Concorde   /   " + title)
    w = min(w, parent.winfo_screenwidth() - 50)
    h = min(h, parent.winfo_screenheight() - 90)
    win.geometry(f"{w}x{h}+{(parent.winfo_screenwidth() - w) // 2}+28")
    win.configure(bg=BG, padx=14, pady=12)
    win.transient(parent)
    win.grab_set()
    return win


def recommend(d):
    win = window(d.root, "帮我选", 620, 570)
    label(win, "听听这些差别", MINT, 20).pack(anchor="w")
    label(win, "按本轮指令和实际音符比较。点击试听，工程保持原样。", MUTED).pack(
        anchor="w", pady=(3, 10)
    )

    def play(k):
        win.destroy()
        d.listen(k)

    pins = {}
    for k, facts in recommendations(d.manager).items():
        card = tk.Frame(win, bg=PANEL, padx=12, pady=8)
        card.pack(fill="x", pady=4)
        row = frame(card)
        label(row, k + "    " + d.take(k).name, MINT, 15).pack(side="left")
        button(row, "▶  试听 " + k, lambda key=k: play(key), side="right")

        def pin(key=k):
            d.pin_take(d.take(key))
            if any(
                n["params"].get("uid") == d.take(key).uid
                for n in d.versions.nodes.values()
            ):
                pins[key].configure(text="★ 已留在历史", fg=GOLD)

        pins[k] = button(row, "☆ 留在历史", pin, side="right")
        for tag, why in facts[:4]:
            label(card, tag + "    ·    " + why, TEXT, 12).pack(anchor="w")
    button(frame(win, pady=5), "回到候选", win.destroy, side="right")
    win.bind("<Escape>", lambda e: win.destroy())


class HistoryPanel:
    def __init__(self, d):
        self.d = d
        self.graph = g = d.versions
        self.pin = None
        self.tree_mode = True
        self.only_stars = False
        self.win = w = window(d.root, "创作历史", 1060, 722)
        w.minsize(910, 600)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        top = frame(w, pady=(0, 10))
        label(top, "创作历史", TEXT, 21).pack(side="left")
        self.size = label(top, "", MUTED)
        self.size.pack(side="left", padx=12)
        button(top, "完成", self.close, side="right")
        button(top, "＋ 保存当前快照", self.capture, True, side="right")
        bottom = frame(w, side="bottom", pady=(10, 0))
        self.transport = label(bottom, "选择一份作品，听听当时的样子。", MINT)
        self.transport.pack(side="left")
        button(bottom, "从这里继续创作", self.restore, True, side="right")
        button(bottom, "选用片段…", self.regions, side="right")
        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=PANEL, padx=10, pady=10, width=352)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = tk.Frame(body, bg=PANEL, padx=14, pady=10)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        buttons = frame(left)
        self.branch = button(buttons, "创作分支", lambda: self.mode(True), expand=True)
        self.time = button(buttons, "时间顺序", lambda: self.mode(False), expand=True)
        self.stars = button(buttons, "☆ 收藏", self.filter, expand=True)
        hint = label(left, "●  当前方向       ★  收藏       双击单听", MUTED, 11)
        hint.pack(anchor="w", pady=8)
        style = ttk.Style(w)
        style.configure(
            "Album.Treeview",
            background=PANEL,
            foreground=TEXT,
            fieldbackground=PANEL,
            rowheight=36,
            font=(FONT, -12),
            borderwidth=0,
            indent=15,
        )
        style.map(
            "Album.Treeview",
            background=[("selected", SELECTED)],
            foreground=[("selected", MINT)],
        )
        area = tk.Frame(left, bg=PANEL)
        area.pack(fill="both", expand=True)
        self.tree = t = ttk.Treeview(
            area, style="Album.Treeview", show="tree", selectmode="browse"
        )
        t.column("#0", width=292, minwidth=190, stretch=True)
        t.tag_configure("current", foreground=MINT)
        t.tag_configure("star", foreground=GOLD)
        scroll = ttk.Scrollbar(area, command=t.yview)
        horizontal = ttk.Scrollbar(area, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        scroll.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        t.bind("<<TreeviewSelect>>", lambda e: self.select())
        t.bind("<Double-1>", lambda e: self.listen("solo"))
        buttons = frame(left, pady=(10, 0))
        button(buttons, "重命名", lambda: self.edit("name"), expand=True)
        button(buttons, "备注", lambda: self.edit("memo"), expand=True)
        self.star = button(buttons, "收藏", self.favorite, expand=True)
        button(buttons, "删除…", self.delete, expand=True)
        self.title = label(right, "", TEXT, 17, anchor="w")
        self.title.pack(fill="x")
        self.subtitle = label(right, "", MUTED, 11, anchor="w")
        self.subtitle.pack(fill="x", pady=(1, 8))
        row = frame(right)
        button(row, "▶ 单听", lambda: self.listen("solo"), True, expand=True)
        button(row, "设为对照 A", lambda: self.reference(self.uid), expand=True)
        button(row, "与当前对比", lambda: self.reference(None), expand=True)
        button(row, "暂停", self.pause, expand=True)
        self.pair = label(right, "", MINT, 12, anchor="w")
        self.pair.pack(fill="x", pady=(10, 3))
        self.plot = tk.Canvas(right, bg=BG, highlightthickness=0, height=115)
        self.plot.pack(fill="x")
        self.plot.bind("<Configure>", lambda e: self.paint())
        self.plot.bind("<Button-1>", self.seek)
        label(
            right,
            "＋ 新增      − 删除      / 修改      · 未变       点击图中位置试听 B",
            MUTED,
            11,
        ).pack(anchor="w", pady=4)
        row = frame(right)
        button(row, "▶ A 对照", lambda: self.listen("A"), expand=True)
        button(row, "▶ B 选中", lambda: self.listen("B"), expand=True)
        button(row, "循环变化", lambda: self.listen("loop"), expand=True)
        button(row, "听全部", lambda: self.listen("all"), expand=True)
        row = frame(right, side="bottom", pady=(7, 0))
        for title, action in (
            ("导出 MIDI", lambda: self.export("mid")),
            ("导出 WAV", lambda: self.export("wav")),
            ("另存独立工程", self.copy),
        ):
            button(row, title, action, expand=True)
        self.detail = tk.Text(
            right,
            bg=BG,
            fg=TEXT,
            font=(FONT, -12),
            relief="flat",
            wrap="word",
            height=5,
            padx=10,
            pady=8,
            spacing3=4,
        )
        self.detail.pack(fill="both", expand=True, pady=(9, 0))
        self.player = Audition(d, self.notify)
        self.allowed = {}
        self.uid = g.head
        self.loop_changes = False
        self.refresh(g.head)

    def notify(self, status, beat):
        self.transport.configure(text=f"{status}     第 {int(beat // 4) + 1} 小节")
        if hasattr(self, "comparison"):
            x = 52 + beat * self.scale()
            self.plot.coords("cursor", x, 0, x, 115)

    def pause(self):
        self.player.pause()

    def close(self):
        self.player.close()
        self.win.destroy()
        self.d.draw()

    def mode(self, tree):
        self.tree_mode = tree
        self.refresh(self.uid)

    def filter(self):
        self.only_stars = not self.only_stars
        self.refresh(self.uid)

    def refresh(self, uid):
        g = self.graph
        self.size.configure(
            text=f"{len(g.nodes)} 份作品  ·  历史 {len(encode(g.payload())) / 1024:.1f} KiB"
        )
        self.branch.configure(fg=MINT if self.tree_mode else TEXT)
        self.time.configure(fg=TEXT if self.tree_mode else MINT)
        self.stars.configure(fg=GOLD if self.only_stars else TEXT)
        t = self.tree
        t.delete(*t.get_children())
        nodes = list(g.nodes.values())
        if not self.tree_mode:
            nodes.reverse()
        visible = []
        depth = {}
        width = 285
        for n in nodes:
            k = n["id"]
            if self.only_stars and not n["favorite"]:
                continue
            tag = "current" if k == g.head else "star" if n["favorite"] else ""
            prefix = ("● " if k == g.head else "") + ("★ " if n["favorite"] else "")
            if not self.tree_mode:
                prefix += (
                    datetime.fromisoformat(n["created"])
                    .astimezone()
                    .strftime("%m/%d %H:%M  ")
                )
            parent = n["parent"] if self.tree_mode and not self.only_stars else ""
            depth[k] = depth.get(parent, -1) + 1
            width = max(width, depth[k] * 15 + len(prefix + n["name"]) * 12 + 35)
            t.insert(
                parent or "",
                "end",
                iid=k,
                text=prefix + n["name"],
                tags=(tag,),
                open=True,
            )
            visible.append(k)
        if not visible:
            self.only_stars = False
            self.refresh(g.head)
            self.transport.configure(text="还没有收藏。选中一份作品，点「收藏」。")
            return
        t.column("#0", width=width)
        uid = uid if uid in visible else visible[0]
        t.selection_set(uid)
        t.see(uid)
        self.select()

    def reference(self, uid):
        self.pin = uid
        self.select()

    def select(self):
        selected = self.tree.selection()
        if not selected:
            return
        self.pause()
        self.loop_changes = False
        self.uid = uid = selected[0]
        g = self.graph
        node = g.nodes[uid]
        self.a = g.state(self.pin) if self.pin else self.d.snapshot()
        self.b = g.state(uid)
        self.comparison = Comparison(self.a, self.b)
        other = g.nodes[self.pin or g.head]
        self.title.configure(text=node["name"][:36])
        parent = g.nodes[node["parent"]]["name"] if node["parent"] else "起始作品"
        self.subtitle.configure(
            text=datetime.fromisoformat(node["created"])
            .astimezone()
            .strftime("%Y-%m-%d   %H:%M")
            + "    ·    来自 "
            + parent[:22]
        )
        self.star.configure(
            text="★ 已收藏" if node["favorite"] else "☆ 收藏",
            fg=GOLD if node["favorite"] else TEXT,
        )
        self.pair.configure(
            text="A   "
            + (other["name"][:15] if self.pin else "当前工作稿")
            + "       /       B   "
            + node["name"][:15]
        )
        lines = [
            node["summary"],
            "备注    " + (node["memo"] or "还没有备注"),
            "A 指令    " + (other["prompt"] or "未记录"),
            "B 指令    " + (node["prompt"] or "未记录"),
            *self.comparison.lines,
        ]
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", "\n".join(lines))
        self.detail.configure(state="disabled")
        self.paint()

    def scale(self):
        return max(1, self.plot.winfo_width() - 60) / max(
            self.a["score"]["lengthQN"], self.b["score"]["lengthQN"]
        )

    def paint(self):
        if not hasattr(self, "comparison"):
            return
        plot = self.plot
        plot.delete("all")
        diff = self.comparison.diff
        scale = self.scale()
        for i, r in enumerate(ROLES):
            y = 10 + i * 18
            plot.create_text(
                6, y, anchor="w", text=LABELS[i], fill=MUTED, font=(FONT, -10)
            )
            for n in self.b["score"][r]:
                kind = diff.marks[r, False].get(n[0])
                x = 52 + n[1] * scale
                plot.create_line(
                    x, y, x + max(2, n[2] * scale - 1), y, width=5, fill=COLORS[kind]
                )
                if kind:
                    plot.create_text(
                        x,
                        y - 5,
                        text="+" if kind == "added" else "/",
                        fill=COLORS[kind],
                        font=(FONT, -9),
                    )
            for c in diff.by_role[r]:
                if c.kind == "removed":
                    x = 52 + c.old[1] * scale
                    plot.create_line(
                        x,
                        y + 5,
                        x + max(3, c.old[2] * scale),
                        y + 5,
                        width=2,
                        fill=COLORS["removed"],
                        dash=(2, 2),
                    )
        plot.create_line(52, 0, 52, 115, fill=TEXT, tags="cursor")

    def permitted(self, key, state):
        if key is None:
            return state
        if key not in self.allowed:
            safe = self.d.trusted(state)
            if safe is None:
                return None
            self.allowed[key] = safe
        return self.allowed[key]

    def listen(self, side, seek=None):
        state = (
            self.permitted(self.pin, self.a)
            if side == "A"
            else self.permitted(self.uid, self.b)
        )
        if state is None:
            return
        if side == "solo":
            self.player.start(state, "单听 B")
            return
        if side == "loop":
            if not self.comparison.ranges:
                self.transport.configure(text="共同时间范围内没有音符差异。")
                return
            self.loop_changes = True
        elif side == "all" or seek is not None:
            self.loop_changes = False
        c = self.comparison
        segments = c.ranges if self.loop_changes else ((0, c.length),)
        group = (self.pin, self.uid, self.loop_changes)
        if seek is not None:
            self.pause()
            self.player.head = seek
            self.player.group = group
        self.player.start(
            state, "A 对照" if side == "A" else "B 选中", segments, c.common_bpm, group
        )

    def seek(self, e):
        self.listen(
            "B", max(0, min(self.comparison.length - 0.25, (e.x - 52) / self.scale()))
        )

    def capture(self):
        name = simpledialog.askstring(
            "保存当前快照", "给当前工作稿起个名字", parent=self.win
        )
        if name and name.strip():
            try:
                uid = self.d.checkpoint(name)
            except ValueError as err:
                messagebox.showwarning("无法创建", str(err), parent=self.win)
                return
            self.only_stars = False
            self.refresh(uid)

    def edit(self, field):
        node = self.graph.nodes[self.uid]
        title = "重命名" if field == "name" else "创作备注"
        value = simpledialog.askstring(
            title, title, initialvalue=node[field], parent=self.win
        )
        if value is not None:
            try:
                self.graph.edit(self.uid, **{field: value})
            except ValueError:
                messagebox.showinfo(
                    title, "名称须为 1–96 字，备注最多 4096 字。", parent=self.win
                )
                return
            self.d.mark_history()
            self.refresh(self.uid)

    def favorite(self):
        self.graph.edit(self.uid, favorite=not self.graph.nodes[self.uid]["favorite"])
        self.d.mark_history()
        self.refresh(self.uid)

    def delete(self):
        g = self.graph
        if self.uid == g.head or any(n["parent"] == self.uid for n in g.nodes.values()):
            messagebox.showinfo(
                "请保留这个版本",
                "只能删除没有后续作品、且不是当前方向的版本。",
                parent=self.win,
            )
            return
        if messagebox.askyesno(
            "删除版本",
            "确认永久删除「" + g.nodes[self.uid]["name"] + "」及备注？无法撤销。",
            default="no",
            parent=self.win,
        ):
            if self.pin == self.uid:
                self.pin = None
            self.allowed.pop(self.uid, None)
            g.remove_leaf(self.uid)
            self.d.mark_history()
            self.refresh(g.head)

    def restore(self):
        safe = self.permitted(self.uid, self.b)
        if safe is None:
            return
        if messagebox.askyesno(
            "继续创作",
            "回到「"
            + self.graph.nodes[self.uid]["name"]
            + "」？当前作品会保留，继续修改将产生新的方向。",
            parent=self.win,
        ):
            self.close()
            self.d.restore_version(self.uid, safe)

    def copy(self):
        dest = filedialog.asksaveasfilename(
            parent=self.win,
            title="另存独立工程",
            defaultextension=".concorde",
            filetypes=[("Concorde", "*.concorde")],
        )
        if not dest:
            return
        if self.d.path and Path(dest).resolve() == self.d.path.resolve():
            messagebox.showerror(
                "无法另存", "请为独立工程选择其他文件名。", parent=self.win
            )
            return
        try:
            projects.save(Path(dest), normalized(self.b))
        except (OSError, ValueError):
            messagebox.showerror("无法保存", "请检查路径和可用空间。", parent=self.win)
            return
        self.transport.configure(text="已保存独立工程，不包含其他版本。")

    def export(self, kind):
        state = self.b if kind == "mid" else self.permitted(self.uid, self.b)
        if state:
            self.d.export(kind, state, parent=self.win)
            self.transport.configure(text=self.d.status)

    def regions(self):
        from region_panel import RegionPanel

        self.pause()
        self.d.region_window = RegionPanel(self.d, self)
