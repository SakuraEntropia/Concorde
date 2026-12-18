"""Project lifecycle and version checkpoints on the Tk thread."""

from tkinter import messagebox

import projects
from plugin_panel import confirm_rack
from session import ROLES
from snapshot_store import SnapshotStore, recoveries
from version_manager import VersionGraph


class HistorySession:
    def init_versions(self):
        self.recovery = SnapshotStore()
        self.set_versions(self.snapshot())
        self.root.bind("<Control-Shift-H>", lambda e: self.show_history())
        self.root.after(850, self.autosave)

    def set_versions(self, data):
        self.versions = VersionGraph.open(data)
        self.history_changed = False
        self.saved_revision = self.versions.revision
        self.explicit_history = False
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
            if (
                not self.preview
                and not self.busy
                and (self.dirty or self.saved_revision != self.versions.revision)
            ):
                token = (
                    self.versions.revision,
                    self.versions.head,
                    id(self.doc),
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
            self.root.after(850, self.autosave)

    def offer_recovery(self):
        paths = recoveries()
        if paths and messagebox.askyesno(
            "找到了恢复副本",
            "有未正常结束的创作记录。要打开最近的恢复副本吗？原工程不会被覆盖。其他副本可从「文件 → 恢复创作」打开。",
            parent=self.root,
        ):
            self.recover(paths[0])

    def recover(self, path):
        if not self.ready_for_file():
            return
        try:
            data = projects.read(path)
        except (OSError, ValueError):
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
        self.title = "已恢复的作品"
        self.saved = None
        self.history_changed = True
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

        recommend(self)

    def show_regions(self):
        if not self.manager or self.regenerating:
            return
        from region_panel import RegionPanel

        self.region_window = RegionPanel(self)

    def mark_history(self):
        self.history_changed = self.explicit_history = True
        self.draw()

    def checkpoint(self, name):
        uid = self.versions.capture(
            self.snapshot(), name, params={"kind": "snapshot", "span": self.span}
        )
        self.mark_history()
        return uid

    def record(self, info):
        name, prompt, params = info
        self.versions.capture(self.snapshot(), name, prompt, params)
        self.history_changed = True

    def pin_take(self, take):
        if not take.validation.ok:
            self.status = "请等待音乐检查完成。"
            self.draw()
            return
        graph = self.versions
        if any(n["params"].get("uid") == take.uid for n in graph.nodes.values()):
            self.status = "这个版本已经留在创作历史中。"
            self.draw()
            return
        base = self.snapshot()
        for key in ("mute", "rack", "bpm", "loop"):
            base[key] = self.previous_view[key]
        try:
            before = graph.ensure(base, "改稿前的编辑")
            name, prompt, params = self.version_info(take)
            graph.capture(
                dict(base, score=take.score), name, prompt, params, favorite=True
            )
            graph.head = before
            self.history_changed = self.explicit_history = True
            self.status = f"已收藏到创作历史 · {take.name} · 保存工程后可重开"
            self.recovery.checkpoint(base, graph, ("pin", graph.revision))
        except ValueError as exc:
            self.status = str(exc)
        self.draw()

    def version_info(self, take=None):
        params = {
            "kind": "compose",
            "span": list(self.span),
            "genre": self.genre,
            "control": self.control,
            "focus": ROLES[self.role],
            "modern": self.modern,
        }
        name = "生成音乐" if not self.control else "采纳改稿"
        if self.manager:
            take = take or self.take()
            name = take.name
            params.update(
                kind="mix" if take.label == "M" else "candidate",
                uid=take.uid,
                base=take.base_id,
                tracks=take.intent.tracks,
                span=take.intent.span,
                focus=take.intent.focus,
                take=take.params,
            )
        if self.history:
            name += " · " + self.history.replace("\n", " ")[:24]
        return name, self.history, params

    def restore_version(self, uid, permitted):
        # Capture uncommitted work before leaving this direction.
        self.versions.ensure(self.snapshot(), "切换前的编辑")
        self.explicit_history = True
        self.past.append((self.snapshot(), self.versions.head, True))
        self.redos.clear()
        self.versions.checkout(uid)
        self.apply_state(permitted)
        self.history_changed = True
        self.status = (
            "已回到「"
            + self.versions.nodes[uid]["name"]
            + "」，接下来的改动会另存为新方向。"
        )
        self.draw()

    def apply_state(self, state):
        self.stop()
        self.reset_monitor()
        if self.panel:
            self.panel.close()
        self.doc = state["score"]
        self.rack = state.get("rack", {})
        self.protected = set(state.get("trackLocks", ()))
        if self.protected:
            self.count = 3
        self.mute = state["mute"].copy()
        self.bpm, self.control, self.modern, self.loop = (
            state[k] for k in ("bpm", "control", "modern", "loop")
        )
        self.sel = self.drag = None
        self.history = self.message = ""
        self.genre = self.doc["genre"]
        self.role = self.head = 0
        self.sync_length()
        self.span = (0, self.doc["lengthQN"])
        self.fit(False)

    def start_demo(self):

        self.title = "First Light · 创作历史"
        self.status = "正在准备三个创作方向…"
        self.busy = True
        self.draw()
        original = self.snapshot()

        self.future = job = self.pool.submit(demo_versions, original)

        def done():
            if self.closed or self.future is not job:
                return
            if not job.done():
                self.root.after(35, done)
                return
            self.future = None
            self.busy = False
            if job.exception():
                self.status = "示例生成失败，请检查本地 Node.js。"
                self.draw()
                return
            self.versions, state = job.result()
            self.apply_state(state)
            self.span = (32, 48)
            self.saved_revision = self.versions.revision
            self.saved = self.snapshot()
            self.status = "示例已就绪 · 第 9–12 小节"
            self.draw()
            self.show_history()
            self.history_window.tree.selection_set(
                next(k for k, v in self.versions.nodes.items() if v["favorite"])
            )

        done()


def demo_versions(original):
    from candidate_manager import CandidateManager
    from compatibility_checker import check

    graph = VersionGraph.open(original)
    root = graph.head
    group = CandidateManager(
        original["score"],
        "让这段音乐更加震撼，但保留原来的旋律。",
        "drums",
        (32, 48),
        True,
        20,
        108,
        3,
    )
    for k in "BCD":
        take = group.versions[k]
        graph.head = root
        data = dict(original, score=take.score)
        uid = graph.capture(
            data,
            take.name,
            take.intent.text,
            dict(mode=take.params, span=take.intent.span),
        )
        if k == "B":
            graph.capture(dict(data, bpm=96), "放慢速度", "音乐速度降到 96 BPM")
        if k == "C":
            graph.edit(
                uid,
                favorite=True,
                memo="喜欢这里的和声，下一轮可以试试和其他鼓点搭配。",
            )
    for role, k in zip(ROLES, "ACCBDB", strict=True):
        mix = group.mix.choose(group.versions[k], role)
    if not check(original["score"], mix.score, mix.intent).ok:
        raise ValueError("invalid demo")
    graph.head = root
    data = dict(original, score=mix.score)
    graph.capture(data, "自由组合", "保留主旋律，组合三个方向的伴奏。", mix.params)
    return graph, data
