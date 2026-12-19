"""Exercise Composer, the candidate matrix, real local exports and a silent output."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import Mock, patch
import wave

import audio
import plugin_host
from gui_cloud import children
from main import Desk
from session import ROLES


def smoke(folder):
    errors = []
    root = tk.Tk()
    root.report_callback_exception = lambda exc, value, tb: errors.append(value)
    desk = Desk(root)
    desk.cloud = Mock(model="mock")
    root.geometry("1020x650+0+0")
    root.update()

    def wait(predicate):
        deadline = time.monotonic() + 40
        while True:
            root.update()
            assert not errors, errors
            if predicate():
                return
            assert time.monotonic() < deadline, (desk.status, desk.message)
            time.sleep(.01)

    def press(text):
        root.update()
        button = next(b for b in children(root) if isinstance(b, ttk.Button)
                      and b.winfo_ismapped() and b["text"] == text)
        assert button.instate(["!disabled"]), text
        button.invoke()
        root.update()
        assert not errors, errors

    def click(text, row=None):
        matches = []
        for item in desk.c.find_all():
            if desk.c.type(item) != "text" or desk.c.itemcget(item, "text") != text:
                continue
            x, y = desk.c.coords(item)
            if x > desk.split:
                matches.append((x, y))
        assert matches, text
        x, y = matches[row or 0]
        for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            desk.c.event_generate(event, x=round(x), y=round(y))
        root.update()
        assert not errors, errors

    def export_midi(name, score, bpm):
        actual, reference = folder / (name + ".mid"), folder / "expected.mid"
        audio.midi(reference, score, bpm, desk.active_rack())
        with patch("main.filedialog.asksaveasfilename", return_value=str(actual)):
            desk.export("mid")
        assert actual.read_bytes() == reference.read_bytes()

    try:
        initial = deepcopy(desk.snapshot())
        desk.entry.insert("1.0", "8小节，速度96，全程无鼓，第3小节加入钢琴")
        press("分析意图")
        press("多候选")
        press("生成候选")
        wait(lambda: not desk.busy)
        assert desk.manager and list(desk.manager.versions) == list("ABCD"), desk.status
        desk.muting(2)
        desk.toggle_loop()
        assert desk.snapshot() == initial and not desk.past
        desk.muting(2)
        desk.toggle_loop()
        assert desk.keep.winfo_ismapped()
        desk.head = 10.25
        click("▶ C")
        wait(lambda: desk.stamp is not None)
        assert desk.parts[0][0] == 10.25 and desk.active_bpm() == 96
        pos = desk.current_position()
        desk.listen("A")
        assert abs(desk.parts[0][0] - pos) < .1 and desk.active_bpm() == 108
        wait(lambda: desk.stamp is not None)
        desk.stop()
        desk.accept()
        assert desk.manager and desk.before and not desk.past
        export_midi("original", desk.doc, 108)
        desk.select_take("C")
        export_midi("candidate", desk.take("C").score, 96)
        click("自由组合")
        click("A")  # First row is the required piano.
        wait(lambda: not desk.verifying)
        assert desk.take().validation.errors and desk.keep.instate(["disabled"])
        desk.accept()
        assert not desk.past
        click("全 C")
        desk.choose_source("D", "keys")
        desk.choose_source("B", "bass")
        wait(lambda: not desk.verifying)
        assert desk.can_adopt(), desk.take().validation
        click("☆ 存组合")
        mix = desk.take()
        expected = deepcopy(mix.score)
        originals = {r: desk.take(k) for r, (k, uid) in mix.params["sources"].items()}
        assert mix.uid in desk.manager.saved
        root.geometry("1350x830+0+0")
        root.update()
        click("候选方案")
        click("重做 D")
        wait(lambda: not desk.regenerating)
        assert desk.take("D").uid != originals["keys"].uid, desk.notice
        click("自由组合")
        assert desk.active() == expected
        assert desk.snapshot() == initial and not desk.past
        export_midi("mix", expected, 96)
        path = folder / "mix.wav"
        with patch("main.filedialog.asksaveasfilename", return_value=str(path)), \
                patch("main.host.render", wraps=plugin_host.render) as render:
            desk.export("wav")
            wait(lambda: desk.export_job is None)
            assert any(c.args[0] == path and c.args[1:3] == (expected, 96)
                       for c in render.call_args_list)
        with wave.open(str(path), "rb") as src:
            assert src.getnframes() == 20 * src.getframerate()
        press("采纳组合")
        assert len(desk.past) == 1 and desk.bpm == 96 and desk.doc == expected
        for role, source in originals.items():
            assert mix.params["sources"][role] == (source.label, source.uid)
            assert desk.doc[role] == source.score[role]
        desk.undo()
        assert desk.snapshot() == initial
        press("查看草稿")
        desk.request_candidates(1)
        wait(lambda: not desk.busy)
        assert desk.manager and len(desk.manager.versions) == 2
        desk.listen("B")
        desk.cancel()
        assert not desk.running and not desk.manager and desk.snapshot() == initial
        assert not desk.cloud.mock_calls and not errors
        print("Composer, synchronized A/C, conflicts, saved D, MIDI/WAV, adoption, undo and cancel passed")
    finally:
        if desk.preview or desk.busy:
            desk.cancel()
        desk.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch("audio.Output.start"), patch("audio.Output.stop"), \
            patch("projects.recent_path", return_value=Path(tmp) / "recent.json"), \
            patch("file_menu.messagebox.askyesnocancel", return_value=False):
        smoke(Path(tmp))
