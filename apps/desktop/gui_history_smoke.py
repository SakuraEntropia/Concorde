"""Real Tk controls with temporary projects, local rules and a silent audio sink."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from unittest.mock import patch

from main import Desk
import projects
from test_history import plugin


def smoke(folder):
    root = tk.Tk()
    root.geometry("1020x650")
    errors = []
    root.report_callback_exception = lambda _, error, tb: errors.append(error)
    desk = Desk(root)
    desk.cloud, desk.offline = None, True
    path = folder / "song.concorde"

    def wait(condition=lambda: True):
        end = time.monotonic() + 30
        while True:
            root.update()
            if errors:
                raise errors[0]
            if condition():
                return
            assert time.monotonic() < end, desk.status
            time.sleep(.01)

    def widgets(w):
        for child in w.winfo_children():
            yield child
            yield from widgets(child)

    def click(label):
        button = next(w for w in widgets(root) if isinstance(w, tk.Button)
                      and w.winfo_ismapped() and w["text"] == label)
        assert button["state"] != "disabled", label
        button.invoke()
        wait()

    try:
        desk.open_example()
        original = deepcopy(desk.snapshot())
        first = desk.versions.head
        desk.show_history()
        wait()
        with patch("history_panel.simpledialog.askstring", side_effect=["动机", "喜欢这里"]):
            click("＋ 保存当前快照")
            click("备注")
        click("☆ 收藏")
        saved = desk.versions.head
        assert desk.versions.nodes[saved]["memo"] == "喜欢这里" and desk.dirty
        click("完成")
        score = deepcopy(desk.doc)
        note = next(n for n in score["drums"] if 32 <= n[1] < 36)
        note[4] = 80 if note[4] != 80 else 90
        desk.commit(score)
        desk.span = (32, 36)
        desk.bpm = 115
        desk.mute[0] = True
        desk.protected = {"keys"}
        before = deepcopy(desk.snapshot())
        desk.path = path
        assert desk.save_file()
        second = desk.versions.head
        assert second != saved and not desk.dirty
        assert desk.save_file() and desk.versions.head == second
        previous_bytes = path.read_bytes()
        desk.bpm += 1
        with patch("projects.os.replace", side_effect=OSError("test")), patch(
            "file_menu.messagebox.showerror"
        ) as warning:
            assert not desk.save_file() and warning.called
        assert desk.versions.head == second and path.read_bytes() == previous_bytes
        desk.bpm -= 1
        desk.open_file(path)
        assert desk.snapshot() == before
        desk.span = (32, 36)
        desk.show_history()
        history = desk.history_window
        history.tree.selection_set(saved)
        wait()
        assert "修改 1" in history.detail.get("1.0", "end")
        click("▶ A 对照")
        wait(lambda: history.player.stamp is not None)
        click("▶ B 选中")
        wait(lambda: history.player.stamp is not None)
        click("暂停")
        assert desk.snapshot() == before
        click("选用片段…")
        panel = desk.region_window
        panel.set_tracks(["drums"])
        click("生成片段预览")
        wait(lambda: not panel.jobs)
        assert panel.steps and "修改 1" in panel.log.get("1.0", "end"), panel.message["text"]
        assert desk.snapshot() == before
        with patch("region_panel.messagebox.askyesno", return_value=True):
            desk.bpm += 1
            click("采纳整个组合")
            wait(lambda: not panel.jobs)
            assert not panel.closed and "重新预览" in panel.message["text"]
            desk.bpm -= 1
            click("采纳整个组合")
            wait(lambda: panel.closed)
        assert desk.snapshot() == dict(before, score=original["score"])
        mixed = desk.versions.head
        assert desk.versions.nodes[mixed]["parent"] == second
        desk.undo()
        assert desk.snapshot() == before and desk.versions.head == second
        desk.undo(True)
        assert desk.versions.head == mixed
        desk.show_history()
        desk.history_window.tree.selection_set(first)
        wait()
        with patch("history_panel.messagebox.askyesno", return_value=True):
            click("从这里继续创作")
        assert desk.snapshot() == original and desk.versions.head == first
        desk.undo()
        assert desk.snapshot() == dict(before, score=original["score"])
        desk.undo(True)
        assert desk.snapshot() == original and desk.versions.head == first
        desk.bpm = 97
        assert desk.save_file()
        assert desk.versions.nodes[desk.versions.head]["parent"] == first
        assert mixed in desk.versions.nodes
        desk.open_file(path)
        assert desk.versions.nodes[saved]["favorite"]
        desk.entry.insert("1.0", "更加震撼，保留主旋律")
        desk.composer.open()
        desk.role = 5
        desk.request_candidates(3, span=(32, 48))
        wait(lambda: not desk.busy)
        assert desk.manager, desk.status
        desk.c.event_generate("<ButtonPress-1>", x=desk.c.winfo_width() - 55, y=80)
        wait()
        assert any(isinstance(w, tk.Label) and "平均力度" in w["text"] for w in widgets(root))
        click("☆ 留在历史")
        click("回到候选")
        pinned = desk.pinned[desk.take("B").uid]
        desk.accept()
        assert desk.versions.head == pinned
        assert not desk.preview and desk.versions.nodes[desk.versions.head]["name"] == "候选 B"
        desk.undo()
        assert desk.bpm == 97
        # A stored rack never runs during parsing, browsing or denied audition.
        desk.versions.capture(dict(desk.snapshot(), rack=plugin()), "外部插件")
        desk.show_history()
        wait()
        with patch("history_session.confirm_rack", return_value=None) as ask:
            click("▶ 单听")
            assert ask.called and not desk.history_window.player.running
        click("完成")
        if desk.recovery.job:
            desk.recovery.job.result(timeout=20)
        desk.autosave()
        desk.recovery.job.result(timeout=20)
        backup = desk.recovery.path
        assert projects.read(backup)["bpm"] == 97
        damaged = folder / "corrupt.concorde"
        damaged.write_bytes(b"{")
        with patch("history_session.messagebox.showerror") as warning:
            desk.recover(damaged)
            assert warning.called and desk.path == path
        desk.recover(backup)
        assert desk.path is None and desk.dirty and desk.bpm == 97
        assert desk.versions.nodes[desk.versions.head]["name"] == "外部插件"
        print("History UI OK")
    finally:
        desk.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, (
        patch("projects.recent_path", return_value=Path(tmp) / "recent.json")
    ), patch("audio.Output.start"), patch("audio.Output.stop"), patch(
        "file_menu.messagebox.askyesnocancel", return_value=False
    ), patch("plugin_host.run", side_effect=AssertionError("native plugin")) as host:
        smoke(Path(tmp))
        host.assert_not_called()
