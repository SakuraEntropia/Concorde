"""Tk smoke with a synthetic project, real rendering and simulated audio output."""

from copy import deepcopy
from pathlib import Path
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import Mock, patch

from gui_cloud import children
from keyword_examples import EXAMPLES
from main import Desk
from test_semantic_intent import find
from test_suggestions import RAIN


@patch("audio.Output.stop")
@patch("audio.Output.start")
@patch("file_menu.messagebox.askyesnocancel", return_value=False)
def smoke(_discard, start, stop):
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    folder = Path(desk.tmp.name)
    root.geometry("1020x650+0+0")
    panel = desk.composer
    player = panel.listener
    desk.cloud = Mock(model="mock")

    def check():
        root.update()
        assert not errors, errors

    def wait(test):
        end = time.monotonic() + 5
        while not test():
            check()
            assert time.monotonic() < end
            time.sleep(0.01)

    def named(name):
        return next(w for w in children(root) if w.winfo_ismapped() and w.winfo_name() == name)

    def button(label):
        return next(w for w in children(root) if isinstance(w, ttk.Button)
                    and w.winfo_ismapped() and w["text"] == label)

    def click(label):
        b = button(label)
        assert b.instate(["!disabled"]), label
        b.invoke()
        check()

    def select(key):
        ref = find(panel.doc, key).ref
        panel.tree.focus(ref)
        panel.tree.selection_set(ref)
        panel.tree.see(ref)
        check()

    def state():
        return deepcopy((desk.snapshot(), desk.saved, desk.doc["locks"], desk.past, desk.redos,
                         desk.last_run, desk.pending_run, desk.preview, desk.active(), desk.turns,
                         desk.span, desk.head, desk.running, panel.doc.packet(), panel.raw))

    try:
        check()
        desk.load_motif()
        desk.sel = desk.doc["upper"][0][0]
        desk.toggle_lock()
        desk.commit(deepcopy(desk.doc))
        desk.undo()
        assert desk.past and desk.redos and desk.doc["locks"]
        desk.entry.insert("1.0", RAIN)
        check()
        click("分析意图")
        select("instrument.piano")
        click("锁定")
        assert button("暂无试听").instate(["disabled"])
        select("texture.arpeggio")
        assert find(panel.doc, "texture.arpeggio").decision.status == "pending"
        draft, accepted = panel.doc, desk.doc
        before = state()
        click("试听示例")
        choices = named("examples")
        assert choices.get() == "琶音"
        assert len(choices["values"]) == 12
        click("原版")
        wait(lambda: player.playing)
        path = start.call_args.args[0]
        click("效果")
        wait(lambda: player.playing)
        assert start.call_args.args[0] != path and stop.called
        choices.current(tuple(EXAMPLES).index("rhythm.triplet"))
        choices.event_generate("<<ComboboxSelected>>")
        check()
        assert not player.playing and "每拍" in named("hint")["text"]
        for _ in range(10):
            button("效果").invoke()
            button("原版").invoke()
        click("效果")
        wait(lambda: player.playing)
        assert "效果播放中" in named("status")["text"]
        click("停止")
        assert player.job is None and not player.playing
        start.side_effect = RuntimeError("no device")
        click("原版")
        wait(lambda: "设备" in named("status")["text"])
        start.side_effect = None
        click("效果")
        wait(lambda: player.playing)
        choices.winfo_toplevel().event_generate("<Escape>")
        check()
        assert not player.playing and player.timer is None
        assert state() == before and desk.doc is accepted and panel.doc is draft
        print("Pending suggestion, playback switch, rapid clicks, stop, device and Esc OK")

        click("＋ 添加关键词")
        query = named("search")
        for term in ("移调", "切分", "倒影", "水中倒影", "未登记词"):
            query.delete(0, "end")
            query.insert(0, term)
            check()
            assert not player.playing and player.timer is None
            if term in ("移调", "切分", "倒影"):
                assert named("phrase").get() == term
                click("效果")
                wait(lambda: player.playing)
            else:
                assert "暂无" in named("hint")["text"]
                assert all(button(k).instate(["disabled"]) for k in ("原版", "效果", "停止"))
        click("取消")
        assert state() == before and desk.doc is accepted and panel.doc is draft
        assert not desk.cloud.mock_calls
        print("Search, unsupported terms, no model, unchanged score, locks, undo/redo and draft OK")

        click("试听示例")
        click("效果")
        wait(lambda: player.playing)
        desk.play()
        assert desk.running and not player.playing and player.job is None
        calls = stop.call_count
        click("原版")
        assert desk.running and stop.call_count == calls and "暂停" in named("status")["text"]
        desk.stop()
        click("原版")
        wait(lambda: player.playing)
        wait(lambda: not player.playing)
        assert "播放完毕" in named("status")["text"]
        click("效果")
        wait(lambda: player.playing)
    finally:
        desk.close()
    assert not errors and not folder.exists() and player.timer is None and not player.cache
    print("Project priority, natural end, window close and temporary file cleanup OK")


if __name__ == "__main__":
    smoke()
