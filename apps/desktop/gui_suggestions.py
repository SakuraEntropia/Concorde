"""Real Tk events and controlled, out-of-order model replies. No network or vault."""

from copy import deepcopy
import json
import threading
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import Mock, patch

from gui_cloud import children
from main import Desk
import suggestions as rec
from test_semantic_intent import find
from test_suggestions import RAIN, row, concepts


def smoke():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    root.geometry("1020x650+0+0")
    panel = desk.composer
    tree = panel.tree
    release = threading.Event()

    def check():
        root.update()
        assert not errors, errors

    def wait(test):
        end = time.monotonic() + 5
        while not test():
            check()
            assert time.monotonic() < end, status()
            time.sleep(0.01)
        check()

    def status():
        return panel.summary.get("1.0", "end-1c")

    def click(title):
        check()
        button = next(w for w in children(root) if isinstance(w, ttk.Button)
                      and w.winfo_ismapped() and w["text"] == title)
        assert button.instate(["!disabled"]), title
        button.invoke()
        check()

    def select(key):
        ref = find(panel.doc, key).ref
        tree.focus(ref)
        tree.selection_set(ref)
        tree.see(ref)
        check()

    def slow(payload):
        release.wait(5)
        return dict(suggestions=[row("melody.leap")])

    try:
        desk.load_motif()
        before = deepcopy(desk.snapshot())
        desk.entry.insert("1.0", RAIN)
        click("分析意图")
        click("云端分析")
        assert "未连接" in status()
        assert tree.winfo_height() >= 100
        headings = {tree.item(tree.parent(i.ref), "text") for i in rec.pending(panel.doc)}
        assert {"旋律", "和声", "节奏", "音乐发展"} <= headings
        select("instrument.piano")
        click("锁定")
        select("harmony.minor")
        click("拒绝")
        select("texture.arpeggio")
        assert "雨滴" in panel.help["text"]
        click("采纳")
        click("本地换一组")
        assert "分解和弦" in panel.doc.compile().request and panel.locked
        assert "harmony.minor" not in concepts(panel.doc)
        assert "instrument.drums" not in concepts(panel.doc)
        print("Local groups, no credentials, reasons, accept, reject, lock and rotate OK")

        model = desk.cloud = Mock(model="mock")
        model.call.side_effect = slow
        desk.entry.insert("end", "，留白60")
        check()
        assert not model.call.called
        click("云端分析")
        wait(lambda: model.call.call_count == 1)
        old = panel.request
        desk.entry.insert("end", "，速度95")
        check()
        assert panel.request is None and model.call.call_count == 1
        model.call.side_effect = None
        model.call.return_value = dict(suggestions=[row("melody.step"), row("instrument.drums"),
                                                    row("harmony.minor"), row("motif.variation")])
        click("云端分析")
        wait(lambda: panel.request is None)
        new = panel.doc
        release.set()
        wait(lambda: not old.empty())
        assert panel.doc is new and new.compile().intent.bpm == 95
        assert concepts(new) == {"melody.step", "motif.variation"}
        select("melody.step")
        assert "云端" in panel.help["text"] and "雨夜" in panel.help["text"]
        click("批量预览")
        click("取消")
        assert panel.doc is new
        click("批量预览")
        assert panel.doc is new
        click("确认批量采用")
        assert "级进" in panel.doc.compile().request
        assert "变奏" in panel.doc.compile().intent.techniques and panel.locked
        assert model.call.call_count == 2
        print("Explicit requests, stale result, verified evidence, batch cancel and confirm OK")

        model.call.return_value = dict(suggestions=[row("rhythm.triplet"), row("melody.step")])
        click("云端换一组")
        wait(lambda: panel.request is None)
        saved = panel.doc
        assert concepts(saved) == {"rhythm.triplet"}
        assert "级进" in saved.compile().request
        for error in (json.JSONDecodeError("invalid", "", 0), OSError("fake-secret")):
            model.call.side_effect = error
            click("云端分析")
            wait(lambda: panel.request is None)
            assert "本地" in status() and "fake-secret" not in status()
            assert panel.doc is saved
        release.clear()
        model.call.side_effect = slow
        click("云端分析")
        click("取消分析")
        assert "已取消" in status() and panel.request is None
        with patch("composer.ANALYSIS_TIMEOUT", 0.02):
            click("云端分析")
            wait(lambda: panel.request is None)
        assert "超时" in status() and panel.doc is saved
        release.set()
        count = model.call.call_count
        click("重新分析 · 本地")
        assert all(i.source != "ai" for i in rec.pending(panel.doc))
        assert "级进" in panel.doc.compile().request and panel.locked
        assert desk.snapshot() == before and model.call.call_count == count
        print("Cloud rotate, malformed JSON, offline, cancellation, deadline and explicit local fallback OK")
    finally:
        release.set()
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    smoke()
