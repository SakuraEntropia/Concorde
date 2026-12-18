"""Native File popup and project lifecycle for the desktop editor."""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import projects
from arrangement import project
from plugin_panel import confirm_rack
from session import ROLES
from song_form import AUTO

FILTER = [("Concorde 工程", "*.concorde")]


class FileMenu:
    path = None
    title = "First Light"

    def init_files(self, mod, shortcut):
        self.saved = self.snapshot()
        self.shortcut = shortcut
        for key, fn in (
            ("n", self.new_file),
            ("o", self.open_file),
            ("s", self.save_file),
            ("Shift-S", lambda: self.save_file(True)),
        ):
            self.root.bind(f"<{mod}-{key}>", lambda e, f=fn: (f(), "break")[1])

    def snapshot(self):
        return dict(
            schema=projects.SCHEMA,
            score=self.doc,
            trackLocks=sorted(self.protected),
            rack=self.rack,
            control=self.control,
            modern=self.modern,
            bpm=self.bpm,
            mute=self.mute.copy(),
            loop=self.loop,
        )

    @property
    def dirty(self):
        return self.snapshot() != self.saved or self.history_changed

    def file_menu(self):
        menu = tk.Menu(self.root, tearoff=False)

        def action(title, command, key):
            menu.add_command(
                label=title, command=command, accelerator=self.shortcut + key
            )

        action("新建空白工程", self.new_file, "N")
        action("打开工程…", self.open_file, "O")
        recent = tk.Menu(menu, tearoff=False)
        paths = projects.recent()
        for path in paths:
            recent.add_command(
                label=f"{path.name}    ·    {str(path.parent)[-38:]}",
                command=lambda p=path: self.open_file(p),
            )
        if not paths:
            recent.add_command(label="暂无最近工程", state="disabled")
        menu.add_cascade(label="最近打开", menu=recent)
        menu.add_separator()
        action("保存工程", self.save_file, "S")
        action("另存为…", lambda: self.save_file(True), "Shift+S")
        menu.add_separator()
        action("导出多轨 MIDI…", lambda: self.export("mid"), "E")
        menu.add_command(label="导出混音 WAV…", command=lambda: self.export("wav"))
        menu.add_separator()
        menu.add_command(label="创作历史…", command=self.show_history)
        self.recovery_menu(menu)
        if hasattr(self, "popup"):
            self.popup.destroy()
        self.popup = menu
        menu.tk_popup(self.c.winfo_rootx() + 140, self.c.winfo_rooty() + 45)

    def ready_for_file(self):
        if self.panel and self.panel.job:
            self.status = "请先完成插件载入或关闭插件编辑器"
            self.draw()
            return False
        if self.preview or self.busy:
            self.status = "请先采纳、放弃改稿或按 Esc 取消生成"
            self.draw()
            return False
        return True

    def may_leave(self):
        if not self.ready_for_file():
            return False
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel(
            "未保存的更改", f"要保存「{self.title}」的更改吗？", parent=self.root
        )
        return answer is False or (answer is True and self.save_file())

    def save_file(self, save_as=False):
        if not self.ready_for_file():
            return False
        target = self.path
        if save_as or target is None:
            name = filedialog.asksaveasfilename(
                parent=self.root,
                title="保存 Concorde 工程",
                filetypes=FILTER,
                initialfile=self.title + ".concorde",
                defaultextension=".concorde",
            )
            if not name:
                return False
            target = Path(name)
        data = self.snapshot()
        try:
            self.versions.ensure(data)
            projects.save(target, self.versions.document(data))
        except (ValueError, OSError):
            messagebox.showerror(
                "未保存", "请检查工程内容、磁盘空间或保存位置。", parent=self.root
            )
            return False
        self.path = target
        self.title = target.stem
        self.saved = data
        self.history_changed = False
        self.saved_revision = self.versions.revision
        self.recovery.retire()
        projects.remember(target)
        self.status = "工程已保存"
        self.draw()
        return True

    def new_file(self):
        if self.may_leave():
            self.load_project(
                None,
                dict(
                    score=project(),
                    control=0,
                    modern=True,
                    bpm=108,
                    loop=False,
                    mute=[False] * len(ROLES),
                ),
            )

    def open_file(self, path=None):
        if not self.ready_for_file():
            return
        name = path or filedialog.askopenfilename(
            parent=self.root, title="打开 Concorde 工程", filetypes=FILTER
        )
        if not name:
            return
        target = Path(name)
        if not self.may_leave():
            return
        try:
            data = projects.read(target)
        except (ValueError, OSError, RecursionError):
            messagebox.showerror(
                "无法打开工程",
                "文件不存在、格式损坏或版本不兼容。当前工程已保留。",
                parent=self.root,
            )
            return
        allowed = confirm_rack(self.root, data.get("rack", {}))
        if allowed is None:
            return
        if not allowed:
            data.pop("rack", None)
        self.load_project(target if allowed else None, data)
        if not allowed:
            self.title = target.stem + " · 乐谱副本"
            self.saved = None
            self.draw()
        projects.remember(target)

    def load_project(self, path, data):
        self.stop()
        self.recovery.retire()
        self.reset_monitor()
        if self.panel:
            self.panel.close()
        self.rack = data.get("rack", {})
        self.doc = data["score"]
        self.protected = set(data.get("trackLocks", ()))
        if self.protected:
            self.count = 3
        self.path = path
        self.title = path.stem if path else "未命名"
        self.bpm, self.control, self.modern, self.loop, self.mute = (
            data[k] for k in ("bpm", "control", "modern", "loop", "mute")
        )
        self.past.clear()
        self.redos.clear()
        self.role = self.head = 0
        self.sel = self.drag = None
        self.inline = False
        self.genre = AUTO if not path else self.doc["genre"]
        self.roll.length = self.doc["lengthQN"]
        self.span = (0, self.roll.length)
        self.message = self.history = ""
        self.status = "已打开工程" if path else "空白工程 · 输入要求生成完整编曲"
        self.saved = self.snapshot()
        self.set_versions(
            dict(self.saved, history=data["history"])
            if "history" in data
            else self.saved
        )
        self.c.focus_set()
        self.fit()
