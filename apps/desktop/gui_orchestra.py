"""Integration: real VST3 from the bank, no network, temporary project."""

import tkinter as tk
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import time
import projects, orchestra, plugin_host
from main import Desk
from test_cloud import Stub
from test_contract import PROMPT, SCORE, seed


def smoke():
    root = tk.Tk()
    fail = []
    root.report_callback_exception = lambda *e: fail.append(str(e[1]))
    desk = Desk(root)

    def wait(predicate):
        deadline = time.monotonic() + 25
        while not predicate():
            root.update()
            assert not fail and time.monotonic() < deadline, (fail, desk.status)
            time.sleep(0.02)
        root.update()

    try:
        root.update()
        desk.plugins(4)
        panel = desk.panel
        panel.orchestral(46)
        wait(lambda: panel.job is None)
        assert orchestra.selected(desk.rack, "pluck") == 46, panel.status.get()
        panel.bypass("instrument")
        assert orchestra.selected(desk.rack, "pluck") is None
        panel.bypass("instrument")
        panel.close()
        desk.select_track(4)
        with patch.object(__import__("audio").Output, "start") as started:
            desk.sound_note(60)
            wait(lambda: desk.key_job is None)
            assert started.called

        class Orchestrator(Stub):
            def call(self, payload):
                response = super().call(payload)
                if len(self.calls) == 1:
                    response["patches"] = {"upper": 40, "drums": 128}
                return response

        doc = desk.snapshot()
        doc.update(score=seed(), rack={})
        desk.load_project(None, doc)
        desk.cloud = Orchestrator(SCORE)
        desk.send(PROMPT)
        wait(lambda: not desk.busy)
        assert orchestra.selected(desk.rack, "upper") == 40, (desk.rack, desk.message)
        assert orchestra.selected(desk.rack, "drums") == 128
        desk.undo()
        assert not desk.rack
        desk.undo(True)
        assert orchestra.selected(desk.rack, "upper") == 40
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "v.concorde"
            projects.save(p, desk.snapshot())
            state = projects.read(p)
            desk.load_project(p, state)
            plugin_host.render(
                p.with_suffix(".wav"), desk.doc, desk.bpm, desk.mute, 0, desk.rack
            )
            assert p.with_suffix(".wav").stat().st_size > 10000
        assert not fail, fail
        print(
            "VST3: menu, real note, bypass, model fixture, undo, redo, reload, render OK"
        )
    finally:
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    smoke()
