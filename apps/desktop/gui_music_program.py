"""Tk + real offline rendering, with temporary files and a simulated audio device."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import Mock, patch
import wave

from gui_cloud import children
from main import Desk
import music_program as mp
import projects
from test_music_program import PROMPT


@patch("audio.Output.start")
@patch("audio.Output.stop")
@patch("projects.remember")
@patch("file_menu.messagebox.askyesnocancel", return_value=False)
def smoke(_ask, _recent, _stop, start):
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    desk.cloud = Mock(model="mock")
    root.geometry("1020x650+0+0")
    root.update()

    def update():
        root.update()
        assert not errors, errors

    def button(label):
        return next(w for w in children(root) if isinstance(w, ttk.Button)
                    and w.winfo_ismapped() and w["text"] == label)

    def click(label):
        b = button(label)
        assert b.instate(["!disabled"]), label
        b.invoke()
        update()

    def wait(condition):
        end = time.monotonic() + 30
        while not condition():
            update()
            assert time.monotonic() < end, report()
            time.sleep(.02)
        update()

    def named(name):
        return next(w for w in children(root) if w.winfo_name() == name and w.winfo_ismapped())

    def report():
        return named("report")["text"]

    def state():
        return deepcopy((desk.snapshot(), desk.past, desk.redos, desk.last_run,
                         desk.checks, desk.span, desk.composer.doc))

    try:
        with TemporaryDirectory() as folder:
            path = Path(folder) / "export.program.json"
            saved = Path(folder) / "song.concorde"
            desk.entry.insert("1.0", "8小节，倒影，渐强，模仿")
            click("分析意图")
            before = state()
            click("音乐程序")
            click("按确认意图编译")
            wait(lambda: "已校验" in report())
            display = named("program").get("1.0", "end")
            assert all(s in display for s in ("执行记录", "倒影", "模仿", "力度曲线",
                                               "61/6/74", "mp:a_invert:2", mp.TRACE))
            assert before == state() and button("采纳整曲").instate(["!disabled"])
            click("关闭")
            click("取消草稿")
            desk.entry.delete("1.0", "end")
            desk.entry.insert("1.0", PROMPT)
            click("分析意图")
            click("锁定")
            assert desk.composer.locked
            before = state()
            assert button("按确认意图生成").instate(["!disabled"])
            click("音乐程序")
            click("按确认意图编译")
            wait(lambda: "已校验" in report())
            assert "28 音" in report()
            assert "transpose" in named("program").get("1.0", "end")
            with patch("program_panel.filedialog.asksaveasfilename", return_value=str(path)):
                click("导出程序")
            expected = mp.execute(mp.read(path))
            click("再次执行")
            wait(lambda: "已校验" in report())
            click("试听乐谱")
            wait(lambda: start.called)
            with wave.open(str(start.call_args.args[0]), "rb") as wav:
                assert wav.getnframes() == 20 * wav.getframerate()
                assert any(wav.readframes(4096))
            click("停止试听")
            click("关闭")
            assert before == state()
            click("音乐程序")
            bad = mp.read(path)
            bad["operations"][-1]["count"] = 0
            broken = Path(folder) / "bad.json"
            broken.write_text(json.dumps(bad), encoding="utf-8")
            with patch("program_panel.filedialog.askopenfilename", return_value=str(broken)):
                click("加载并执行")
            wait(lambda: "第 5 步" in report())
            assert "b_echo" in report() and "repeat" in report()
            assert button("采纳整曲").instate(["disabled"]) and before == state()
            altered = mp.read(path)
            altered["input"]["bpm"] = altered["input"]["intent"]["bpm"] = 120
            mp.save(broken, altered)
            with patch("program_panel.filedialog.askopenfilename", return_value=str(broken)):
                click("加载并执行")
            wait(lambda: "锁定草稿" in report())
            assert button("采纳整曲").instate(["disabled"]) and before == state()
            with patch("program_panel.filedialog.askopenfilename", return_value=str(path)):
                click("加载并执行")
            wait(lambda: "已校验" in report())
            assert before == state()
            click("采纳整曲")
            assert desk.doc == expected.score and desk.bpm == 96 and desk.checks == expected.checks
            assert len(desk.past) == 1 and not desk.cloud.mock_calls
            with patch("file_menu.filedialog.asksaveasfilename", return_value=str(saved)):
                assert desk.save_file(save_as=True)
            reopened = projects.read(saved)
            assert reopened.pop("history")["head"] == desk.versions.head
            assert reopened == desk.snapshot()
            desk.undo()
            assert desk.snapshot() == before[0]
            desk.undo(True)
            assert desk.doc == expected.score
            update()
            print("Music Program: compile, inspect, export, replay, render, invalid step, load,"
                  " adopt, save, undo/redo OK")
    finally:
        desk.close()


if __name__ == "__main__":
    smoke()
