"""Offline GUI test. Only synthetic credentials and fake model transport."""

import gc
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch
from main import Desk
import cloud_panel as panel
from test_cloud import Stub, DRAFT
from session import ROLES


def children(w):
    for item in w.winfo_children():
        yield item
        yield from children(item)


@patch("cloud_panel.vault.SUPPORTED", False)
def smoke():
    root = tk.Tk()
    fail = []
    root.report_callback_exception = lambda *e: fail.append(e)
    desk = Desk(root)
    root.update()

    def get(test):
        root.update()
        return next(x for x in children(root) if test(x))

    def btn(title):
        get(lambda x: isinstance(x, ttk.Button) and x["text"] == title).invoke()
        root.update()

    def wait(pred):
        start = time.monotonic()
        while not pred():
            root.update()
            assert time.monotonic() - start < 18, fail
            time.sleep(0.02)
        root.update()

    try:
        assert not desk.offline and desk.local_model
        panel.settings(desk)
        assert not desk.busy
        key = get(lambda x: isinstance(x, ttk.Entry) and x.cget("show") == "●")
        key.insert(0, "unit-test-dummy")
        with patch("deepseek.Client.call", return_value=True):
            btn("取消")
            panel.settings(desk)
            key = get(lambda x: isinstance(x, ttk.Entry) and x.cget("show") == "●")
            key.insert(0, "unit-test-dummy")
            btn("验证并连接")
            wait(lambda: desk.cloud is not None and not desk.local_model)
        assert "unit-test-dummy" not in str(desk.snapshot())
        panel.settings(desk)
        btn("清除并断开")
        assert desk.local_model
        # Collect the settings dialogs' Tk variables here on the UI thread,
        # before the first composition worker starts.
        gc.collect()
        desk.new_file()
        assert not any(desk.doc[r] for r in ROLES)
        assert not desk.entry.get("1.0", "end-1c")
        btn("填入示例")
        assert desk.entry.get("1.0", "end-1c")
        desk.new_file()
        desk.cloud = Stub(DRAFT)
        desk.send("写配乐")
        wait(lambda: not desk.busy)
        assert len(desk.doc["upper"]) > 0, desk.message
        desk.select_track(0)
        panel.score_code(desk)
        area = get(
            lambda x: isinstance(x, tk.Text) and x.winfo_toplevel() != root
        )
        area.tag_add("sel", "1.0", "2.0")
        prompt = get(lambda x: isinstance(x, ttk.Entry))
        prompt.insert(0, "换个音")
        desk.cloud = Stub(dict(events=[[0, 1, 65, 55]]))
        before = desk.doc
        btn("只改选中代码  ↵")
        wait(lambda: not desk.busy)
        assert desk.preview and desk.preview["upper"][0][3] == 65, desk.message
        assert desk.preview["upper"][1:] == before["upper"][1:]
        assert all(before[r] == desk.preview[r] for r in ROLES[1:])
        desk.accept()
        desk.undo()
        assert desk.doc == before and len(desk.turns) == 1
        desk.span = (0, 1)
        desk.focus()
        assert desk.inline and len(desk.pending_block[0]) == 1
        desk.cloud = Stub(dict(events=[[0, 1, 64, 54]]))
        desk.send("柔和一点")
        wait(lambda: not desk.busy)
        assert desk.preview and desk.preview["upper"][0][3] == 64
        assert "写配乐" in desk.cloud.calls[0]["messages"][1]["content"]
        desk.cancel()
        assert desk.doc == before
        desk.offline = False
        assert not any(
            "deepseek" in str(desk.c.itemcget(item, "text")).lower()
            for item in desk.c.find_all()
            if desk.c.type(item) == "text"
        )
        from test_contract import SCORE, PROMPT, seed
        import tempfile, projects, audio
        from pathlib import Path
        from copy import deepcopy

        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.new_file()
            btn("试写动机")
        desk.cloud = Stub(SCORE)
        desk.send(PROMPT)
        wait(lambda: not desk.busy)
        assert desk.doc["lengthQN"] == 32 and desk.doc["upper"][:10] == seed()["upper"]
        before = deepcopy(desk.doc)
        desk.span = (20, 24)
        desk.focus()
        desk.cloud = Stub(dict(events=[[20, 1, 62, 67], [22.5, 1, 65, 71]]))
        desk.send("只把最后一个音晚半拍")
        wait(lambda: not desk.busy)
        expect = deepcopy(before)
        expect["upper"][15][1] = 22.5
        assert desk.preview == expect and desk.doc == before, desk.message
        desk.accept()
        assert desk.doc == expect
        accepted_run = desk.last_run
        with patch.object(desk.player, "start") as started:
            desk.play(True)
            wait(lambda: desk.render_job is None)
            assert started.called and 16 <= desk.head < 17
            desk.stop()
        desk.undo()
        assert desk.doc == before
        desk.undo(True)
        assert desk.doc == expect
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "selection.concorde-run"
            with patch("file_menu.filedialog.asksaveasfilename", return_value=str(trace)):
                desk.export_run()
            assert "unit-test-dummy" not in trace.read_text(encoding="utf-8")
            path = Path(tmp) / "cue.mid"
            audio.midi(path, desk.doc, desk.bpm)
            with patch(
                "file_menu.filedialog.askopenfilename", return_value=str(path)
            ), patch("file_menu.messagebox.askyesnocancel", return_value=False):
                desk.import_midi()
            assert desk.path is None and desk.dirty
            assert [n[1:] for n in desk.doc["upper"]] == [
                n[1:] for n in expect["upper"]
            ]
            assert desk.last_run is None
            prior = desk.snapshot()
            with (
                patch("file_menu.filedialog.askopenfilename", return_value=str(trace)),
                patch("file_menu.messagebox.askyesnocancel", return_value=None),
                patch.object(desk.cloud, "call", side_effect=AssertionError),
            ):
                desk.replay_run()
                wait(lambda: not desk.busy)
                assert desk.snapshot() == prior
            desk.cloud = None
            desk.offline = True
            with (
                patch("file_menu.filedialog.askopenfilename", return_value=str(trace)),
                patch("file_menu.messagebox.askyesnocancel", return_value=False),
                patch("deepseek.Client.call", side_effect=AssertionError),
            ):
                desk.replay_run()
                wait(lambda: not desk.busy)
                assert desk.doc == expect and desk.path is None and desk.dirty
                assert desk.bpm == accepted_run["input"]["bpm"] and not desk.rack
                trace.write_text("{}", encoding="utf-8")
                with patch("file_menu.messagebox.showerror") as error:
                    desk.replay_run()
                    wait(lambda: not desk.busy)
                    error.assert_called_once()
                    assert desk.doc == expect and desk.dirty
            print("GUI: record export, cancelled open, offline replay and corrupt input OK")
        print(
            "GUI: 2 to 8 bars, only final onset shifted, selection audio, undo/redo and MIDI reimport OK"
        )
        import harness_replay

        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.new_file()
        before = desk.snapshot()

        def open_intent(text):
            desk.entry.delete("1.0", "end")
            desk.entry.insert("1.0", text)
            # A native Windows popup waits for a mouse selection. Invoke the
            # real menu command directly without posting the popup.
            with patch.object(tk.Menu, "tk_popup"):
                desk.file_menu()
            desk.popup.invoke("解析音乐意图…")

        open_intent("8小节配乐，开头只有钢琴，第5小节加入弦乐，必须出现鼓组")
        details = get(lambda x: isinstance(x, ttk.Label) and "鼓组必须出现" in x["text"])
        assert "主旋律前1小节独奏" in details["text"] and "和声第5小节进入" in details["text"]
        btn("取消")
        assert desk.snapshot() == before
        open_intent("八小节电影配乐，速度120，密度高，连奏，前三小节无鼓")
        density = get(lambda x: x.winfo_name() == "density")
        assert density.get() == "85"
        density.delete(0, "end")
        density.insert(0, "101")
        btn("按参数生成")
        assert not desk.busy and desk.snapshot() == before
        density.delete(0, "end")
        density.insert(0, "35")
        btn("按参数生成")
        wait(lambda: not desk.busy)
        assert desk.last_run and desk.last_run["input"]["intent"]["density"] == 35, desk.message
        assert desk.bpm == 120 and desk.doc["lengthQN"] == 32
        assert desk.doc["performance"]["legato"]
        assert desk.doc == harness_replay.replay(desk.last_run).score
        desk.undo()
        assert desk.snapshot() == before
        desk.undo(True)
        assert desk.bpm == 120 and desk.doc["lengthQN"] == 32
        same = deepcopy(desk.doc)
        desk.send("写8小节配乐！密度35、连奏，120 BPM。前3小节无鼓。")
        wait(lambda: not desk.busy)
        assert desk.doc == same and desk.status == "已复现当前乐谱", desk.message
        desk.send("写8小节配乐，密度35，连奏，135 BPM。前3小节无鼓。")
        wait(lambda: not desk.busy)
        assert desk.doc == same and desk.bpm == 135
        desk.undo()
        assert desk.doc == same and desk.bpm == 120
        print("GUI: intent parsing, invalid value, override, replay and tempo undo/redo OK")
        assert not fail, fail
        print(
            "GUI: verify, clear, new project, composer, select code, audition, accept and undo OK"
        )
    finally:
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    smoke()
