"""Exercise real Tk controls and the local model protocol with synthetic replies."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

import cloud_panel
from gui_cloud import children
from main import Desk
from test_midi_composer import Fixture


def smoke(folder):
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda *args: failures.append(args[1])
    desk = Desk(root)
    root.geometry("1020x650+0+0")

    def pump():
        root.update()
        assert not failures, failures

    def action(label):
        pump()
        widget = next(w for w in children(root)
                      if isinstance(w, ttk.Button) and w.winfo_ismapped() and w["text"] == label)
        widget.invoke()
        pump()

    def canvas(label):
        pump()
        c = desk.c
        item = next(i for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "text") == label)
        x, y = c.coords(item)
        for seq in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            c.event_generate(seq, x=int(x), y=int(y))
        pump()

    try:
        assert desk.local_model and desk.cloud.version == "v3"
        canvas("纪录片  /  潮线")
        assert desk.bpm == 80 and not desk.path and not desk.dirty
        original = deepcopy(desk.snapshot())
        canvas("时间表")
        table = next(w for w in children(root) if isinstance(w, ttk.Treeview) and w.winfo_ismapped())
        assert len(table.get_children()) == 4
        table.selection_set("2")
        with patch("cue_sheet.filedialog.asksaveasfilename", return_value=str(folder / "cue.csv")):
            action("导出 CSV")
        assert "00:24.000" in (folder / "cue.csv").read_text(encoding="utf-8-sig")
        action("定位段落")
        assert desk.head == 32 and desk.span == (32, 48) and desk.pending_block is None
        assert desk.snapshot() == original and desk.c.itemcget(desk.elapsed, "text") == "00:24.000"
        desk.focus()
        assert desk.pending_block and desk.pending_block[1] == (32, 48)
        fixture = Fixture()
        with patch.object(desk.cloud, "ready", return_value=True), patch.object(
            desk.cloud, "call", side_effect=fixture.call
        ):
            desk.send("柔和一点")
            deadline = time.monotonic()+25
            while desk.busy and time.monotonic() < deadline:
                pump()
                time.sleep(.02)
            pump()
            assert desk.preview and fixture.calls, (desk.status, desk.message)
            assert desk.doc == original["score"]
            for note in desk.preview["upper"]:
                if not 32 <= note[1] < 48:
                    assert note in desk.doc["upper"]
            desk.accept()
            assert desk.doc != original["score"]
            desk.undo()
            assert desk.snapshot() == original
        desk.turns = [("local-only", "local reply")]
        cloud_panel.select_engine(desk, None, "纯规则编配", offline=True)
        assert not desk.turns and not desk.turn_log
        print("Tide Line, cue sheet export, selection, local MIDI protocol, A/B, undo and engine isolation OK")
    finally:
        desk.cancel()
        desk.close()


if __name__ == "__main__":
    with (TemporaryDirectory() as tmp,
          patch("projects.recent_path", return_value=Path(tmp) / "recent.json"),
          patch("file_menu.messagebox.askyesnocancel", return_value=False),
          patch("deepseek.Client.call", side_effect=AssertionError("unexpected API request"))):
        smoke(Path(tmp))
