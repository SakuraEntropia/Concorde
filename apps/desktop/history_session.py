"""Project lifecycle and version checkpoints on the Tk thread."""

from copy import deepcopy
from tkinter import messagebox

import projects
from plugin_panel import confirm_rack
from snapshot_store import SnapshotStore, recoveries
from version_manager import VersionGraph


class HistorySession:
    def init_versions(self):
        self.recovery = SnapshotStore()
        self.set_versions(self.snapshot())
        # Startup only lists the local recovery directory. Opening a copy and
        # authorizing any plugins still require explicit choices in File.
        count = len(recoveries())
        if count:
            self.status = f"发现 {count} 份恢复副本 · 文件 → 恢复创作"
        self.autosave_id = self.root.after(850, self.autosave)

    def set_versions(self, data):
        self.versions = VersionGraph.open(data)
        self.saved_revision = self.versions.token
        self.branch_log = {}
        self.restore_log = {}
        self.scene_log = {}
        self.pinned = {}
        self.recovery_error = None

    def autosave(self):
        if self.closed:
            return
        try:
            worker = self.recovery.job
            if (
                worker
                and worker.done()
                and worker.exception()
                and worker is not self.recovery_error
            ):
                self.recovery_error = worker
                self.status = "恢复副本写入失败，请另存工程并检查磁盘空间。"
                self.draw()
            if not self.preview and not self.busy and self.dirty:
                token = (
                    self.versions.token,
                    id(self.doc),
                    id(self.scene_ir),
                    id(self.rack),
                    self.bpm,
                    self.control,
                    self.modern,
                    self.loop,
                    tuple(self.mute),
                    tuple(sorted(self.protected)),
                )
                self.recovery.checkpoint(self.snapshot(), self.versions, token)
        finally:
            self.autosave_id = self.root.after(850, self.autosave)

    def recover(self, path):
        if not self.ready_for_file():
            return
        try:
            data = projects.read(path)
        except (OSError, ValueError, RecursionError):
            messagebox.showerror(
                "无法恢复", "恢复副本已损坏，当前工程没有变化。", parent=self.root
            )
            return
        if not self.may_leave():
            return
        safe = self.trusted(data)
        if safe is None:
            return
        self.load_project(None, safe)
        self.genre = self.doc["genre"]
        self.title = "已恢复的作品"
        self.saved = None
        self.status = "已打开恢复副本，请另存工程。"
        self.draw()

    def recovery_menu(self, menu):
        import tkinter as tk

        sub = tk.Menu(menu, tearoff=False)
        paths = [p for p in recoveries() if p != self.recovery.path]
        for path in paths:
            group = tk.Menu(sub, tearoff=False)
            group.add_command(
                label="作为副本打开", command=lambda p=path: self.recover(p)
            )
            group.add_command(
                label="删除此恢复副本…", command=lambda p=path: self.delete_recovery(p)
            )
            sub.add_cascade(label=path.stem[:22], menu=group)
        if not paths:
            sub.add_command(label="没有待恢复的创作", state="disabled")
        menu.add_cascade(label="恢复创作", menu=sub)

    def delete_recovery(self, path):
        if messagebox.askyesno(
            "删除恢复副本", "确定删除这个恢复副本？这一步无法撤销。", parent=self.root
        ):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                messagebox.showerror(
                    "无法删除", "请检查恢复文件的位置和权限。", parent=self.root
                )

    def trusted(self, state):
        if not state.get("rack"):
            return state
        answer = confirm_rack(self.root, state["rack"])
        if answer is None:
            return None
        return state if answer else dict(state, rack={})

    def show_history(self):
        if not self.ready_for_file():
            return
        from history_panel import HistoryPanel

        self.history_window = HistoryPanel(self)

    def show_recommendations(self):
        from history_panel import recommend

        if self.manager and not self.regenerating:
            recommend(self)
        else:
            self.status = "请等待本轮候选生成完成。"
            self.draw()

    def mark_history(self):
        # Metadata has its own revision. No score undo entry is created.
        self.draw()

    def checkpoint(self, name):
        uid = self.versions.capture(self.snapshot(), name)
        self.mark_history()
        return uid

    def pin_take(self, take):
        """Explicitly carry a viable candidate beyond its temporary session."""
        if self.pinned.get(take.uid) in self.versions.nodes:
            return True
        base = self.snapshot()
        for key in ("mute", "rack", "bpm", "loop"):
            if key in self.previous_view:
                base[key] = self.previous_view[key]
        graph = self.versions.fork()
        try:
            score = self.manager.approved(take, self.doc, self.bpm, self.modern)
            parent = graph.ensure(base, "改稿前的编辑")
            saved = dict(base, score=score, bpm=take.intent.bpm)
            uid = graph.capture(saved, "候选 " + take.label, favorite=True)
        except ValueError as exc:
            messagebox.showerror("无法收藏", str(exc), parent=self.root)
            return False
        graph.head = parent
        self.versions = graph
        self.pinned[take.uid] = uid
        self.recovery.checkpoint(base, graph, ("pin", graph.revision))
        self.status = "已留在创作历史，保存工程后可重开"
        self.draw()
        return True

    def log_edit(self, discarded=()):
        for score in discarded:
            self.branch_log.pop(id(score), None)
            self.restore_log.pop(id(score), None)
            self.scene_log.pop(id(score), None)
        self.branch_log[id(self.doc)] = self.versions.head
        self.scene_log[id(self.doc)] = self.scene_ir

    def follow_edit(self, outgoing, redo):
        # An undo changes the working cursor only. Neither direction prunes nodes.
        graph = self.versions
        head = self.branch_log.get(id(self.doc))
        if head in graph.nodes and graph.head != head:
            graph.head = head
        pair = self.restore_log.get(id(self.doc if redo else outgoing))
        if pair:
            self.apply_settings(pair[int(redo)])

    def apply_settings(self, state):
        self.reset_monitor()
        self.composer.reset()
        self.last_run = self.pending_run = self.pending_block = None
        self.checks = ()
        self.history = self.message = ""
        self.inline = False
        self.protected = set(state.get("trackLocks", ()))
        self.scene_ir = state.get("music_ir")
        self.mute = state["mute"].copy()
        self.bpm, self.control, self.modern, self.loop = (
            state[k] for k in ("bpm", "control", "modern", "loop")
        )
        self.sel = self.drag = None
        self.genre = self.doc["genre"]
        self.role = self.head = 0
        self.span = (0, self.doc["lengthQN"])
        self.sync_length()
        self.fit(False)

    def restore_version(self, uid, permitted):
        graph = self.versions
        before = self.snapshot()
        graph.ensure(before, "切换前的编辑")
        state = deepcopy(permitted)
        if self.panel:
            self.panel.close()
        self.turns = []
        self.commit(state["score"], "已恢复快照，后续保存将保留原分支。", state.get("rack", {}),
                    scene_ir=state.get("music_ir"))
        graph.checkout(uid)
        self.programs.pop(id(self.doc), None)
        self.restore_log[id(self.doc)] = (before, state)
        self.apply_settings(state)
        self.draw()
