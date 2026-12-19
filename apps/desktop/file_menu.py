"""Native File popup and project lifecycle for the desktop editor."""

from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from arrangement import project
from song_form import AUTO
from session import RequestIssue, ROLES
import projects
import cloud_panel
import cue_sheet
import harness_replay
import intent_panel
from plugin_panel import confirm_rack
from history_session import HistorySession

FILTER = [("Concorde 工程", "*.concorde")]
RUN_FILTER = [("Concorde 生成记录", "*.concorde-run")]


def blank_score():
    d = project()
    d["harmony"] = ["N"] * (d["lengthQN"] // 4)
    d["sections"][0]["name"] = "未命名"
    return d


class FileMenu(HistorySession):
    path = None
    title = "未命名"

    def init_files(self, mod, shortcut):
        self.scene_ir = None
        self.last_run = self.pending_run = None
        self.protected = set()
        self.saved = self.snapshot()
        self.init_versions()
        self.shortcut = shortcut
        for key, fn in (
            ("n", self.new_file),
            ("o", self.open_file),
            ("s", self.save_file),
            ("Shift-S", lambda: self.save_file(True)),
        ):
            self.root.bind(f"<{mod}-{key}>", lambda e, f=fn: (f(), "break")[1])

    def snapshot(self):
        # A/B and multi-candidate monitoring never become project settings.
        monitor = self.previous_view or {}
        return dict(
            schema=projects.SCHEMA,
            score=self.doc,
            trackLocks=sorted(self.protected),
            rack=self.rack,
            control=self.control,
            modern=self.modern,
            bpm=self.bpm,
            mute=monitor.get("mute", self.mute).copy(),
            loop=monitor.get("loop", self.loop),
            **({"music_ir": self.scene_ir} if self.scene_ir is not None else {}),
        )

    @property
    def dirty(self):
        return self.snapshot() != self.saved or self.versions.token != self.saved_revision

    def file_menu(self):
        menu = tk.Menu(self.root, tearoff=False)

        def action(title, command, key):
            menu.add_command(
                label=title, command=command, accelerator=self.shortcut + key
            )

        action("新建空白工程", self.new_file, "N")
        menu.add_command(label="打开纪录片配乐 · 潮线", command=self.open_example)
        menu.add_command(label="配乐时间表…", command=lambda: cue_sheet.show(self))
        action("打开工程…", self.open_file, "O")
        menu.add_command(label="导入 MIDI 音符…", command=self.import_midi)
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
        menu.add_command(label="创作历史…", command=self.show_history)
        self.recovery_menu(menu)
        action("保存工程", self.save_file, "S")
        action("另存为…", lambda: self.save_file(True), "Shift+S")
        menu.add_separator()
        menu.add_command(
            label="关闭自动混音" if self.doc.get("mix") else "自动混音",
            command=self.auto_mix,
            state=(
                "normal"
                if any(self.doc[r] for r in ROLES) and not (self.busy or self.preview)
                else "disabled"
            ),
        )
        action("导出多轨 MIDI…", lambda: self.export("mid"), "E")
        menu.add_command(label="导出混音 WAV…", command=lambda: self.export("wav"))
        menu.add_command(label="导出配乐试听 WAV…", command=lambda: self.export("cue"))
        menu.add_separator()
        menu.add_command(
            label="导出上次采纳的生成记录…",
            command=self.export_run,
            state=(
                "normal" if self.last_run and not (self.busy or self.preview) else "disabled"
            ),
        )
        menu.add_command(label="离线回放生成记录…", command=self.replay_run)
        menu.add_separator()
        menu.add_command(
            label="解析音乐意图…", command=lambda: intent_panel.edit(self),
            state="disabled" if self.control or self.pending_block or self.busy or self.preview
            else "normal",
        )
        menu.add_command(
            label="模型设置 · 本地 / API…", command=lambda: cloud_panel.settings(self)
        )
        menu.add_command(
            label="模型建议", command=self.suggest,
            state="normal" if self.local_model and not self.busy and not self.preview else "disabled",
        )
        action("框选乐谱代码…", lambda: cloud_panel.score_code(self), "J")
        menu.add_command(label="选择整曲", command=self.all)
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
            graph = self.versions.fork()
            graph.ensure(data)
            projects.save(target, graph.document(data))
        except (ValueError, OSError):
            messagebox.showerror(
                "未保存", "请检查工程内容、磁盘空间或保存位置。", parent=self.root
            )
            return False
        self.path = target
        self.title = target.stem
        self.versions = graph
        self.saved_revision = graph.token
        self.recovery.retire()
        self.saved = data
        projects.remember(target)
        self.status = "工程已保存"
        self.draw()
        return True

    def export_run(self):
        if not self.last_run or not self.ready_for_file():
            return
        name = filedialog.asksaveasfilename(
            parent=self.root,
            title="导出生成记录（含原谱、指令、对话和模型响应）",
            filetypes=RUN_FILTER,
            initialfile=self.title + ".concorde-run",
            defaultextension=".concorde-run",
        )
        if not name:
            return
        try:
            harness_replay.save(name, self.last_run)
        except (ValueError, OSError, RecursionError):
            messagebox.showerror("未导出", "请检查记录大小和保存位置。", parent=self.root)
            return
        self.status = "已导出生成记录 · 包含原谱和对话，请谨慎分享"
        self.draw()

    def replay_run(self):
        if not self.ready_for_file():
            return
        name = filedialog.askopenfilename(
            parent=self.root, title="离线回放生成记录", filetypes=RUN_FILTER
        )
        if not name:
            return
        self.busy = True
        self.cancel_cloud = None
        self.status = "离线回放并核对乐谱…"
        self.draw()
        job = self.future = self.pool.submit(harness_replay.replay_project, name)

        def done():
            if self.closed or self.future is not job:
                return
            if not job.done():
                self.root.after(40, done)
                return
            self.busy = False
            self.future = None
            self.status = "当前工程已保留"
            self.draw()
            try:
                data = job.result()
            except (ValueError, OSError, RequestIssue) as exc:
                messagebox.showerror("无法回放", str(exc), parent=self.root)
                return
            if self.may_leave():
                self.load_project(None, data)
                self.title = Path(name).stem + " · 回放"
                self.saved = None
                self.status = "离线回放一致 · 按空格试听，另存为新工程"
                self.draw()

        done()

    def open_example(self):
        if not self.may_leave():
            return
        try:
            data = projects.read(Path(__file__).with_name("assets") / "Tide-Line.concorde")
        except (OSError, ValueError, RequestIssue) as exc:
            messagebox.showerror("无法打开《潮线》", str(exc), parent=self.root)
            return
        # Untitled copy. Saving never silently overwrites the bundled project.
        self.load_project(None, data)
        self.title = "潮线"
        self.genre = "配乐"
        self.status = "纪录片配乐 · 空格试听 · 12 秒留旁白，24 秒转场"
        self.fit()
        return True

    def new_file(self):
        if self.may_leave():
            self.load_project(
                None,
                dict(
                    score=blank_score(),
                    control=0,
                    modern=True,
                    bpm=108,
                    loop=False,
                    mute=[False] * len(ROLES),
                ),
            )

            self.entry.focus_set()

    def import_midi(self):
        import midi_import

        if not self.ready_for_file():
            return
        name = filedialog.askopenfilename(
            parent=self.root,
            title="导入 MIDI 音符",
            filetypes=[("MIDI", ("*.mid", "*.midi"))],
        )
        if not name:
            return
        try:
            data = midi_import.read(name)
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "无法导入 MIDI", str(exc) + " 当前工程已保留。", parent=self.root
            )
            return
        if not self.may_leave():
            return
        self.load_project(None, data)
        self.title = Path(name).stem
        self.saved = None
        self.status = "已导入音符和速度 · 不含音色、控制器和弯音"
        self.draw()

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
        self.reset_monitor()
        self.composer.reset()
        self.checks = ()
        self.last_run = self.pending_run = None
        if self.panel:
            self.panel.close()
        self.rack = data.get("rack", {})
        self.doc = data["score"]
        self.protected = set(data.get("trackLocks", ()))
        self.scene_ir = data.get("music_ir")
        if getattr(self, "panel_scene", None) is not None:
            self.panel_scene.close_engine()
            self.panel_scene.destroy()
            self.panel_scene = None
        self.turns = []
        self.turn_log = {}
        self.program_project = object()
        self.programs = {}
        self.rack_log = {}
        self.tempo_log = {}
        self.pending_block = None
        self.entry.delete("1.0", "end")
        self.entry.edit_reset()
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
        self.recovery.retire()
        self.set_versions(dict(self.saved, history=data["history"]) if "history" in data else self.saved)
        self.c.focus_set()
        self.fit()
