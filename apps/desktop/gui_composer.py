"""Exercise the real sidebar, with only a synthetic project and model."""

from copy import deepcopy
import gc
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from gui_cloud import children
import harness_replay
from main import Desk
from test_acceptance import DETAILS, rain_score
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

    def wait(until):
        end = time.monotonic() + 30
        while not until():
            check()
            assert time.monotonic() < end, (desk.status, desk.message)
            time.sleep(0.02)
        check()

    def rain_session(folder):
        desk.cloud, desk.offline = None, True
        empty = deepcopy(desk.snapshot())
        text(PROMPT)
        click("分析意图")
        required = [i for i in panel.doc.items if i.source == "explicit"]
        assert [tree.item(i.ref, "text") for i in required] == [
            "有点孤独", "雨夜", "钢琴开头", "后面慢慢加入弦乐", "最后变得震撼"]
        assert all(tree.item(tree.parent(i.ref), "text") == "我的要求" for i in required)
        select("instrument.piano")
        click("锁定")
        minor = select("harmony.minor")
        assert tree.item(minor, "text").startswith("推断")
        click("拒绝")
        arp = select("texture.arpeggio")
        click("试听示例")
        for label in ("原版", "效果"):
            click(label)
            wait(lambda: panel.listener.playing)
        click("关闭")
        assert desk.snapshot() == empty and tree.item(arp, "values")[0] == "待选"
        click("采纳")
        click("本地换一组")
        desk.entry.insert("end", DETAILS)
        click("重新分析 · 本地")
        assert tree.item(minor, "values")[0] == "拒绝" and panel.locked
        assert tree.item(arp, "values")[0] == "采纳" and "仅供模型参考" in summary()
        click("按确认意图生成")
        wait(lambda: not desk.busy)
        assert desk.doc["lengthQN"] == 32 and not desk.doc["drums"], desk.message
        assert desk.doc["upper"][0][1] < 4 and 16 <= desk.doc["keys"][0][1] < 20
        desk.c.event_generate("<ButtonPress-1>", x=desk.split - 178, y=desk.height - 12)
        check()
        report = next(w for w in children(root) if isinstance(w, tk.Text)
                      and w.winfo_toplevel() != root and w.winfo_ismapped())
        lines = report.get("1.0", "end-1c").splitlines()
        for word in ("孤独", "雨夜", "慢慢加入弦乐", "震撼", "分解和弦"):
            assert any(word in line and "仅供参考" in line for line in lines), lines
        assert any("已满足" in line and "弦乐" in line and "第5小节" in line for line in lines)
        assert not any("小调" in line for line in lines)
        click("关闭")
        desk.select_track(0)
        desk.sel = desk.doc["upper"][0][0]
        desk.toggle_lock()
        original = deepcopy(desk.doc)
        assert original["locks"] and original["bass"]
        with patch("file_menu.filedialog.asksaveasfilename", return_value=str(folder / "A.concorde")):
            assert desk.save_file()

        response = rain_score()
        del response["tracks"]["upper"]  # Host restores the protected melody.
        desk.cloud, desk.offline = Stub(response), False
        click("查看锁定")
        desk.entry.insert("end", "保留主旋律。")
        click("重新分析 · 本地")
        click("按确认意图生成")
        wait(lambda: not desk.busy)
        assert desk.preview and desk.doc == original, desk.message
        desk.toggle_part("bass")
        chosen = deepcopy(desk.preview)
        assert chosen["bass"] == original["bass"] and chosen["keys"] != original["keys"]
        assert chosen["upper"] == original["upper"] and chosen["locks"] == original["locks"]
        for before in (False, True):
            desk.compare(before)
            wait(lambda: desk.render_job is None)
            assert desk.running and desk.active() == (original if before else chosen)
            desk.stop()
        click("采纳改稿")
        assert desk.doc == chosen and desk.last_run["kept"] == ["bass"], desk.status
        desk.undo()
        assert desk.doc == original
        trace = folder / "rain.concorde-run"
        with patch("file_menu.filedialog.asksaveasfilename", return_value=str(trace)):
            desk.export_run()
        assert harness_replay.replay_project(trace)["score"] == chosen
        desk.undo(True)
        expected = deepcopy(desk.snapshot())
        copy = folder / "B.concorde"
        with patch("file_menu.filedialog.asksaveasfilename", return_value=str(copy)):
            assert desk.save_file(save_as=True)
        desk.new_file()
        desk.open_file(copy)
        assert desk.snapshot() == expected and desk.doc == chosen and not panel.doc
        print("Rain: audition, decisions, offline, mock A/B, lock, undo, replay and Save As OK")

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
        wait(lambda: not desk.busy)
        assert desk.last_run, desk.message
        inputs = desk.last_run["input"]
        packet = json.loads(desk.cloud.calls[0]["messages"][1]["content"])
        assert packet["intent"] == inputs["intent"] == result.intent.packet()
        assert packet["request"] == inputs["request"] == result.request
        assert all(term not in packet["request"] for term in ("小调", "分解和弦", "慢板"))
        assert desk.doc != before["score"]
        desk.undo()
        assert desk.snapshot() == before
        # Undo restores the score but the newly created history branch is unsaved.
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.new_file()
        check()
        assert not panel.locked and not panel.doc and not tree.get_children()
        assert not summary() and not panel.raw
        print("Composer: rain, lock, reject, search, reanalysis, direct guard, conflict, mock request, undo and reset OK")
        with (TemporaryDirectory() as tmp,
              patch("projects.recent_path", return_value=Path(tmp) / "recent.json"),
              patch("audio.Output.start"), patch("audio.Output.stop")):
            rain_session(Path(tmp))
    finally:
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    smoke()
