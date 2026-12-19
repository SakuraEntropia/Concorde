"""Exercise the real sidebar, with only a synthetic project and model."""

from copy import deepcopy
import gc
import json
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from gui_cloud import children
from main import Desk
from test_cloud import Stub, DRAFT
from test_semantic_intent import PROMPT, find


def smoke():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    panel = desk.composer
    tree = panel.tree
    root.geometry("1020x650")
    root.update()

    def check():
        root.update()
        assert not errors, errors

    def text(raw):
        desk.entry.delete("1.0", "end")
        desk.entry.insert("1.0", raw)

    def key(widget, seq):
        widget.focus_force()
        check()
        widget.event_generate(seq)
        check()

    def named(name):
        return next(w for w in children(root) if w.winfo_name() == name and w.winfo_ismapped())

    def click(label):
        check()
        b = next(w for w in children(root) if isinstance(w, ttk.Button)
                 and w.winfo_ismapped() and w["text"] == label)
        assert b.instate(["!disabled"]), label
        b.invoke()
        check()

    def select(concept):
        ref = find(panel.doc, concept).ref
        tree.focus(ref)
        tree.selection_set(ref)
        tree.see(ref)
        check()
        return ref

    def summary():
        return panel.summary.get("1.0", "end-1c")

    try:
        desk.load_motif()
        before = deepcopy(desk.snapshot())
        text(PROMPT + "，星尘绒毯")
        click("分析意图")
        assert len(tree.get_children()) == 4
        assert tree.winfo_height() >= 100 and tree.yview()[1] < 1
        assert desk.entry.winfo_ismapped() and desk.entry.winfo_x() > desk.split
        assert desk.entry.winfo_x()+desk.entry.winfo_width() < root.winfo_width()
        assert desk.entry.winfo_y() + desk.entry.winfo_height() <= tree.winfo_rooty()-root.winfo_rooty()
        assert panel.confirm.winfo_rooty()+panel.confirm.winfo_height() <= root.winfo_rooty()+626
        select("unknown")
        assert tree.yview()[0] > 0
        key(tree, "<Up>")
        assert desk.snapshot() == before
        ref = select("scene.rain")
        key(tree, "<FocusIn>")
        assert "仅供模型参考" in panel.help["text"]
        select("instrument.piano")
        x, y, _, h = tree.bbox(ref)
        tree.event_generate("<Motion>", x=x+8, y=y+h//2)
        check()
        assert "仅供模型参考" in panel.help["text"]
        key(tree, "<Return>")
        named("phrase").set("第2小节加入钢琴")
        click("修改并采纳")
        assert "主旋律第2小节进入" in summary()
        click("恢复")
        assert "主旋律第1小节进入" in summary()
        click("12 项参数")
        named("density").insert(0, "33")
        click("应用到草稿")
        assert "密度 33" in summary()
        key(tree, "<Delete>")
        assert "主旋律" not in summary()
        click("取消草稿")
        assert panel.doc is None and desk.snapshot() == before
        print("Composer: narrow layout, scroll, focus, hover, scope, parameters, delete and cancel OK")

        desk.undo()
        before = deepcopy(desk.snapshot())
        text(PROMPT)
        key(panel.open_button, "<Return>")
        select("instrument.piano")
        click("锁定")
        key(tree, "<Delete>")
        assert panel.locked and "解锁" in summary()
        click("解锁")
        click("锁定")
        click("取消草稿")
        assert not panel.visible and panel.locked and desk.snapshot() == before
        assert len(panel.doc.items) == 1 and "保留锁定" in desk.status
        click("查看锁定")
        click("12 项参数")
        assert named("bars").get() == ""
        click("取消")
        select("harmony.minor")
        click("拒绝")
        click("＋ 添加关键词")
        named("category").set("节奏")
        named("category").event_generate("<<ComboboxSelected>>")
        named("search").insert(0, "三连")
        check()
        assert named("results").size() == 1 and named("phrase").get() == "三连音"
        key(named("search"), "<Return>")
        key(desk.entry, "<Return>")
        assert "三连音" in summary() and "分解和弦" not in summary()
        assert tree.item(find(panel.doc, "instrument.piano").ref, "values")[0] == "已锁"
        assert tree.item(find(panel.doc, "harmony.minor").ref, "values")[0] == "拒绝"
        key(tree, "<Escape>")
        assert not panel.visible and desk.snapshot() == before
        assert desk.entry.winfo_ismapped() and desk.entry.winfo_x() > desk.split
        assert desk.entry.winfo_x()+desk.entry.winfo_width() < root.winfo_width()
        desk.submit.invoke()
        check()
        assert panel.visible and "锁定" in desk.status and not desk.busy
        text("第3小节加入钢琴")
        click("按确认意图生成")
        assert "重新分析" in summary() and not desk.busy
        click("重新分析 · 本地")
        assert panel.confirm.instate(["disabled"]) and "冲突" in summary()
        assert desk.snapshot() == before
        text(PROMPT)
        click("重新分析 · 本地")
        select("harmony.minor")
        click("拒绝")
        result = panel.doc.compile()
        assert result.intent.techniques == ("三连音",)
        draft = deepcopy(DRAFT)
        draft["bars"][2] += " K=57+60:8"
        desk.cloud = Stub(draft)
        gc.collect()
        click("按确认意图生成")
        end = time.monotonic()+15
        while desk.busy:
            check()
            assert time.monotonic() < end
            time.sleep(0.02)
        assert desk.last_run, desk.message
        inputs = desk.last_run["input"]
        packet = json.loads(desk.cloud.calls[0]["messages"][1]["content"])
        assert packet["intent"] == inputs["intent"] == result.intent.packet()
        assert packet["request"] == inputs["request"] == result.request
        assert all(term not in packet["request"] for term in ("小调", "分解和弦", "慢板"))
        assert desk.doc != before["score"]
        desk.undo()
        assert desk.snapshot() == before
        desk.new_file()
        check()
        assert not panel.locked and not panel.doc and not tree.get_children()
        assert not summary() and not panel.raw
        print("Composer: rain, lock, reject, search, reanalysis, direct guard, conflict, mock request, undo and reset OK")
    finally:
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    smoke()
