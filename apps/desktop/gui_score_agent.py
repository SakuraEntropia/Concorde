"""Selection to advice to A/B through Tk. No model service or real credentials."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from gui_cloud import children
from main import Desk
from test_score_agent import CriticStub


class Provider(CriticStub):
    def call(self, payload):
        if payload["messages"][0]["content"].startswith("仅给一条选区内"):
            self.advice = json.loads(payload["messages"][1]["content"])
            return dict(why="台词需要呼吸。", proposal="保留起音，减弱选区音符。")
        return super().call(payload)


def smoke():
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda *args: failures.append(args[1])
    desk = Desk(root)
    root.geometry("1100x740+0+0")

    def check():
        root.update()
        assert not failures, failures

    def wait(predicate):
        limit = time.monotonic()+15
        while not predicate():
            check()
            assert time.monotonic() < limit, (desk.message, desk.status)
            time.sleep(.02)
        check()

    def click(title):
        check()
        btn = next(b for b in children(root) if isinstance(b, ttk.Button)
                   and b.winfo_ismapped() and b["text"] == title)
        assert btn.instate(["!disabled"]), title
        btn.invoke()
        check()

    def event(seq, beat, pitch, state=0):
        desk.c.event_generate(seq, x=round(desk.left + (beat-desk.roll.left)*desk.cell),
                              y=round(desk.top + (desk.hi-pitch+.5)*desk.rh), state=state)
        check()

    def menu():
        with patch.object(tk.Menu, "tk_popup") as posted:
            event("<Button-3>", 1.2, 67)
            posted.assert_called_once()
        return desk.popup

    try:
        check()
        desk.load_motif()
        desk.roll.high = 76
        desk.sel = "seed0"
        desk.toggle_lock()
        desk.sel = None
        check()
        original = deepcopy(desk.doc)
        original_chat = desk.entry.get("1.0", "end-1c")
        event("<ButtonPress-1>", .1, 66, 1)
        event("<B1-Motion>", 3.8, 66, 257)
        event("<ButtonRelease-1>", 3.8, 66, 1)
        assert desk.span == (0, 4) and len(desk.pending_block[0]) == 4
        popup = menu()
        assert desk.doc == original
        popup.invoke("下一步建议…")
        check()
        generate = next(b for b in children(root) if isinstance(b, ttk.Button)
                        and b["text"] == "生成选区预览")
        assert generate.instate(["disabled"])
        plan = generate.winfo_toplevel()
        prompt = next(w for w in children(plan) if isinstance(w, tk.Text))
        menu_items = next(w for w in children(plan) if isinstance(w, ttk.Combobox))
        assert prompt.get("1.0", "end-1c") == "发展动机，保留节奏和力度。"
        root.after(50, lambda: click("纯规则编配"))
        click("模型设置")
        assert "靠近转场" not in menu_items["values"] and "特征音程" in prompt.get("1.0", "end")
        prompt.delete("1.0", "end")
        prompt.insert("1.0", "渐弱，保留音高")
        root.after(50, lambda: click("Concorde MIDI v3 · 7B · 待配置"))
        click("模型设置")
        assert "靠近转场" in menu_items["values"] and menu_items.current() == -1
        assert prompt.get("1.0", "end-1c") == "渐弱，保留音高"
        click("取消")
        assert desk.doc == original
        desk.cloud = Provider(dict(events=[[n[1], n[2], n[3], 50] for n in original["upper"][1:5]]),
                              dict(atQN=1, risk="过轻", alternative="恢复重音"))
        desk.critic = True
        menu().invoke("下一步建议…")
        click("请 Agent 建议")
        wait(lambda: hasattr(desk.cloud, "advice") and any(
            isinstance(w, tk.Text) and "减弱选区" in w.get("1.0", "end") for w in children(root)))
        assert len(desk.cloud.advice["notes"]) == 4 and not desk.cloud.calls
        click("生成选区预览")
        wait(lambda: not desk.busy)
        assert desk.doc == original and desk.preview, (desk.message, desk.status)
        assert len(desk.cloud.reviews) == 1
        assert desk.preview["upper"][0] == original["upper"][0]
        assert desk.preview["upper"][5:] == original["upper"][5:]
        assert all(n[4] == 50 for n in desk.preview["upper"][1:5])
        desk.accept()
        assert desk.doc != original
        assert desk.entry.get("1.0", "end-1c") == original_chat
        desk.undo()
        assert desk.doc == original
        desk.protected = {"upper"}
        assert menu().entrycget(2, "state") == "disabled"
        print("Tk selection, locked note, offline suggestions, explicit API advice, optional critique, A/B, undo and protected track OK")
    finally:
        if desk.busy or desk.preview:
            desk.cancel()
        desk.close()


if __name__ == "__main__":
    with (TemporaryDirectory() as tmp,
          patch("preferences.local_path", return_value=Path(tmp) / "prefs.json"),
          patch("local_midi.Client.ready", return_value=False),
          patch("projects.recent_path", return_value=Path(tmp) / "recent.json"),
          patch("audio.Output.start"), patch("audio.Output.stop"),
          patch("file_menu.messagebox.askyesnocancel", return_value=False)):
        smoke()
