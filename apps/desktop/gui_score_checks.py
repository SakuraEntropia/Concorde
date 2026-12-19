"""Exercise the real preview and acceptance controls with a synthetic eight-bar score."""

from copy import deepcopy
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from gui_cloud import children
from main import Desk
import semantic_intent as sem
from test_cloud import Stub
from test_score_checks import draft, PROMPT, source


@patch("file_menu.messagebox.askyesnocancel", return_value=False)
def smoke(_ask):
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    root.geometry("1020x650")
    root.update()

    def click(x, y):
        desk.c.event_generate("<ButtonPress-1>", x=x, y=y)
        root.update()
        assert not errors, errors

    def report():
        click(desk.split - 178, desk.height - 12)
        area = next(w for w in children(root) if isinstance(w, tk.Text)
                    and w.winfo_toplevel() != root and w.winfo_ismapped())
        text = area.get("1.0", "end")
        next(w for w in children(area.winfo_toplevel()) if isinstance(w, ttk.Button)
             and w["text"] == "关闭").invoke()
        root.update()
        return text

    try:
        score = source()
        score["lengthQN"] = score["sections"][0]["endQN"] = 32
        score["harmony"] = score["harmony"][:8]
        desk.commit(score)
        desk.turns.append(("初稿", "已完成"))
        original = deepcopy(desk.snapshot())
        desk.cloud = Stub(draft())
        desk.send(PROMPT, intent=sem.analyze(PROMPT))
        end = time.monotonic() + 12
        while desk.busy:
            root.update()
            assert time.monotonic() < end and not errors, errors
            time.sleep(0.02)
        root.update()
        assert desk.preview, desk.message
        assert "仅供参考" in report()
        for index, label in ((5, "鼓组"), (2, "弦乐")):
            click(desk.split + desk.sidebar - 64, 258 + 31 * index)
            desk.keep.invoke()
            root.update()
            assert desk.preview and desk.snapshot() == original and not desk.last_run
            assert any("未满足" in line and label in line for line in report().splitlines())
            click(desk.split + desk.sidebar - 64, 258 + 31 * index)
        desk.keep.invoke()
        root.update()
        assert not desk.preview and desk.last_run and not desk.doc["drums"]
        assert desk.doc["upper"] == score["upper"] and desk.doc["locks"] == score["locks"]
        assert "未满足" not in report() and not errors
        desk.undo()
        assert desk.snapshot() == original
        print("P4: report, invalid retained drums/strings, corrected mix, locks and undo OK")
    finally:
        desk.close()


if __name__ == "__main__":
    smoke()
