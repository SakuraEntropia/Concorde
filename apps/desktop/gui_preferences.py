"""Real Tk controls with a temporary profile, synthetic draft and muted output."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from gui_cloud import children
from main import Desk
import preferences
import projects
from test_preferences import REST, ARP, PAIR, HELD_OUT
from test_semantic_intent import find
from test_suggestions import RAIN


def smoke(folder):
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    panel = desk.composer
    tree = panel.tree
    store = panel.preferences
    root.geometry("1020x650+0+0")

    def check():
        root.update()
        assert not errors, errors

    def click(label):
        check()
        b = next(w for w in children(root) if isinstance(w, ttk.Button)
                 and w.winfo_ismapped() and w["text"] == label)
        assert b.instate(["!disabled"]), label
        b.invoke()
        check()

    def select(key):
        ref = find(panel.doc, key).ref
        tree.focus(ref)
        tree.selection_set(ref)
        tree.see(ref)
        check()

    def first():
        group = tree.get_children()[2]
        heading = tree.get_children(group)[0]
        return panel.rows[tree.get_children(heading)[0]].value.concept

    def compare():
        fields = [w for w in children(root) if isinstance(w, ttk.Combobox) and w.winfo_ismapped()]
        assert len(fields) == 2
        for field, key in zip(fields, (REST, ARP)):
            field.current(field["values"].index(preferences.WORDS[key]))
        click("记录比较")

    def analyze(raw):
        desk.entry.delete("1.0", "end")
        desk.entry.insert("1.0", raw)
        click("重新分析 · 本地" if panel.visible else "分析意图")

    try:
        before = deepcopy(desk.snapshot())
        saved_document = desk.versions.document(before)
        analyze(RAIN)
        select(ARP)
        click("偏好")
        assert not store.path.exists()
        click("开启学习")
        click("关闭")
        click("试听示例")
        click("原版")
        end = time.monotonic() + 5
        while not panel.listener.playing:
            check()
            assert time.monotonic() < end
            time.sleep(0.02)
        click("关闭")
        assert not store.read().events
        select(REST)
        click("偏好")
        click("记录比较")
        assert not store.read().events
        for _ in range(3):
            compare()
        assert store.read().events == (PAIR,) * 3
        click("关闭")
        analyze(HELD_OUT)
        assert first() == REST
        select(REST)
        assert "支持 3 / 反对 0" in panel.help["text"]
        assert desk.snapshot() == before
        path = folder / "example.concorde"
        with patch("file_menu.filedialog.asksaveasfilename", return_value=str(path)):
            assert desk.save_file()
        assert projects.read(path) == saved_document
        assert preferences.SCHEMA not in path.read_text("utf-8")
        print("Held-out first keyword: rhythm.rest (3 explicit pairs), audition ignored, project and history unchanged")

        click("偏好")
        click("暂停学习")
        click("关闭")
        assert first() == ARP and not panel.preference_reasons
        select(ARP)
        with patch("preference_panel.messagebox.askyesno") as confirm:
            click("拒绝")
            confirm.assert_not_called()
        assert store.read().events == (PAIR,) * 3
        click("偏好")
        click("开启学习")
        with patch("preference_panel.messagebox.askyesno", return_value=True):
            click("重置记录")
        assert store.read() == preferences.Profile(True)
        click("关闭")
        with patch("preference_panel.messagebox.askyesno", side_effect=[False, True, True]) as confirm:
            select(REST)
            click("采纳")
            assert not store.read().events
            click("恢复")
            click("采纳")
            click("采纳")
            select("melody.step")
            click("拒绝")
            assert confirm.call_count == 3
        assert store.read().events == (("accept", REST), ("reject", "melody.step"))
        click("偏好")
        log = next(w for w in children(root) if isinstance(w, tk.Listbox) and w.winfo_ismapped())
        assert log.size() == 2 and "拒绝" in log.get(0)
        with patch("preference_panel.messagebox.askyesno", side_effect=[False, True]):
            click("删除本地数据")
            assert store.read().enabled
            click("删除本地数据")
        click("关闭")
        assert not store.path.exists() and not panel.preference_reasons
        print("Pause, baseline, reset, declined and confirmed decisions, review and deletion OK")
    finally:
        desk.close()


if __name__ == "__main__":
    with (TemporaryDirectory() as target,
          patch("preferences.local_path", return_value=Path(target) / "preferences.json"),
          patch("projects.recent_path", return_value=Path(target) / "recent.json"),
          patch("audio.Output.start"), patch("audio.Output.stop"),
          patch("file_menu.messagebox.askyesnocancel", return_value=False)):
        smoke(Path(target))
