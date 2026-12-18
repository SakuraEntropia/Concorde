"""Regression for stale time ranges and explicit blank inserts. No API traffic."""

from copy import deepcopy
import json
import time
import tkinter as tk
from unittest.mock import patch

from main import Desk
from session import ROLES
from test_cloud import Stub, DRAFT


def smoke():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(str(args[1]))
    desk = Desk(root)
    root.geometry("1020x650")
    root.update()

    def wait():
        end = time.monotonic() + 12
        while desk.busy:
            root.update()
            assert time.monotonic() < end and not errors, errors
            time.sleep(0.02)
        root.update()
        assert desk.cloud.calls, desk.status
        return json.loads(desk.cloud.calls[0]["messages"][1]["content"])

    try:
        # A ruler selection on an empty track is not an edit request.
        desk.role = 5
        desk.span = (1, 2)
        desk.cloud = Stub(DRAFT)
        desk.entry.delete("1.0", "end")
        ask = "写四小节配乐，" + "前半轻柔，" * 24 + "结尾留白。"
        desk.entry.insert("1.0", ask)
        desk.entry.focus_force()
        root.update()
        desk.entry.event_generate("<Return>")
        root.update()
        packet = wait()
        assert packet["rangeQN"] == "new composition" and packet["request"] == ask
        assert desk.doc["upper"] and desk.span == (0, 16)
        assert ask in desk.transcript.get("1.0", "end")
        assert desk.transcript.winfo_ismapped()
        previous = deepcopy(desk.doc)
        desk.select_track(1)
        desk.span = (4, 8)
        desk.entry.insert("1.0", "加一个长音")
        desk.focus()
        assert desk.pending_block == (set(), (4, 8))
        desk.cloud = Stub(dict(events=[[4, 3, 58, 57]]))
        desk.submit.invoke()
        packet = wait()
        assert packet["editable"] == ["lower"] and packet["rangeQN"] == [4, 8]
        assert packet["request"] == "加一个长音"
        assert desk.preview and desk.preview["lower"][0][1:5] == [
            4,
            3,
            58,
            57,
        ], desk.message
        assert all(previous[r] == desk.preview[r] for r in ROLES if r != "lower")
        desk.accept()
        desk.undo()
        assert desk.doc == previous
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.new_file()
        root.update()
        assert not desk.dirty and not desk.rack and not desk.turns
        assert not any(desk.doc[r] for r in ROLES) and set(desk.doc["harmony"]) == {"N"}
        assert not desk.entry.get("1.0", "end-1c") and not desk.transcript.get(
            "1.0", "end-1c"
        )
        desk.submit.invoke()
        assert not desk.busy and not errors, errors
        print("Chat: Enter, whole score, long history, insert, undo, reset OK")
    finally:
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    smoke()
