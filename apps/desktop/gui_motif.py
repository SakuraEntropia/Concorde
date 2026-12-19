"""Exercise actual canvas bindings from an empty project. No model or credentials."""

import sys
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from main import Desk
from gui_cloud import children
from piano import MOTIF
import audio, projects


def run(out):
    root = tk.Tk()
    fail = []
    root.report_callback_exception = lambda *e: fail.append(e)
    desk = Desk(root)
    root.geometry("1200x760")
    root.update()

    def button(label):
        root.update()
        next(
            x
            for x in children(root)
            if isinstance(x, ttk.Button) and x["text"] == label
        ).invoke()
        root.update()

    def event(seq, t, p, s=0):
        x = round(desk.left + (t - desk.roll.left) * desk.cell)
        y = round(desk.top + (desk.hi - p + 0.5) * desk.rh)
        desk.c.event_generate(seq, x=x, y=y, state=s)
        root.update()
        assert not fail, fail

    def gesture(a, p, b, q, shift=0):
        event("<ButtonPress-1>", a, p, shift)
        event("<B1-Motion>", b, q, 256 + shift)
        event("<ButtonRelease-1>", b, q, shift)

    def notes():
        return [tuple(n[1:4]) for n in desk.doc["upper"]]

    try:
        desk.new_file()
        assert not notes()
        desk.expand_roll()
        desk.zoom("time", 2, 0)
        desk.roll.high = 76
        desk.draw()
        for i, (t, d, p, v) in enumerate(MOTIF):
            gesture(t + 0.035, p, t + d, p)
            assert notes()[-1:] == [(t, d, p)], (i, notes(), desk.status)
        assert notes() == [m[:3] for m in MOTIF]
        gesture(7.1, 69, 6.85, 70)
        assert notes()[-1] == (7, 0.75, 69), "overlap must not damage the existing note"
        gesture(7.1, 69, 7.35, 70)
        assert notes()[-1] == (7.25, 0.75, 70), notes()
        gesture(7.97, 70, 7.72, 70)
        assert notes()[-1] == (7.25, 0.5, 70), notes()
        with patch.object(tk.Menu, "tk_popup"):
            event("<ButtonPress-3>", 7.4, 70)
            assert len(notes()) == 10
            desk.popup.invoke("删除音符")
        assert len(notes()) == 9
        for _ in range(3):
            desk.undo()
        assert notes() == [m[:3] for m in MOTIF]
        gesture(0.1, 66, 3.8, 66, 1)
        assert desk.inline and len(desk.pending_block[0]) == 5
        desk.cancel()
        assert not desk.pending_block
        desk.undo()
        assert len(notes()) == 9
        desk.undo(True)
        assert len(notes()) == 10
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.new_file()
            button("试写动机")
        assert [tuple(n[1:5]) for n in desk.doc["upper"]] == MOTIF
        for size in ("1020x650", "1350x830"):
            root.geometry(size)
            root.update()
            assert desk.rh >= 7 and not fail, fail
        out.mkdir(exist_ok=True, parents=True)
        path = out / "motif.concorde"
        projects.save(path, desk.snapshot())
        data = projects.read(path)
        assert data["score"] == desk.doc
        desk.load_project(path, data)
        assert notes() == [m[:3] for m in MOTIF]
        short = dict(desk.doc, lengthQN=8)
        audio.render(out / "motif.wav", short, desk.bpm, desk.mute)
        audio.midi(out / "motif.mid", short, desk.bpm)
        assert not fail, fail
        print(
            "Piano roll: 10 notes, overlap rejection, pitch/time drag, resize, delete, undo/redo, Shift-select, seed, window resize, reopen, MIDI and WAV OK"
        )
    finally:
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(sys.argv[1] if len(sys.argv) > 1 else tmp))
