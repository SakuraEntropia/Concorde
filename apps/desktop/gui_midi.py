"""Local model GUI routing without GPU, credentials or network."""

from copy import deepcopy
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from assistant_engine import Edit
import cloud_panel
from gui_cloud import children
from main import Desk
from midi_selection import candidates


def smoke():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *e: errors.append(str(e[1]))
    requests = []

    def execute(client, inputs, cancel, progress):
        requests.append(inputs)
        doc = inputs["doc"]
        if not doc["upper"]:
            score = deepcopy(doc)
            score["upper"] = [["a", 0, 1, 64, 78, 0], ["b", 1, 1, 67, 80, 0]]
            return Edit(score, "upper", "先用两个音引出主题。")
        return candidates(
            doc, inputs["request"], inputs["role"], inputs["span"], inputs["block"],
            inputs["modern"], inputs["suggest"],
        )[0]

    def wait():
        end = time.monotonic() + 8
        while desk.busy:
            root.update()
            assert time.monotonic() < end and not errors, errors
            time.sleep(0.02)
        root.update()
        assert not errors and desk.preview, (errors, desk.message)

    with (
        patch("local_midi.Client.ready", return_value=True),
        patch("harness_replay._execute", side_effect=execute),
        patch("deepseek.Client.call", side_effect=AssertionError),
        patch("file_menu.messagebox.askyesnocancel", return_value=False),
    ):
        desk = Desk(root)
        root.geometry("1020x650")
        root.update()
        try:
            assert desk.local_model and desk.suggestion.winfo_ismapped()
            assert desk.suggestion.winfo_x() + desk.suggestion.winfo_width() < desk.submit.winfo_x()
            original = deepcopy(desk.doc)
            desk.control = 100
            desk.suggestion.invoke()
            wait()
            assert requests[-1]["control"] == 0 and requests[-1]["block"] is None
            assert desk.doc == original and desk.message == "先用两个音引出主题。"
            desk.cancel()
            assert desk.doc == original and not desk.turns
            desk.control = 0
            desk.send("有什么建议？")
            wait()
            assert requests[-1]["suggest"]
            desk.accept()
            assert desk.turns[-1][1] == "先用两个音引出主题。"
            before = deepcopy(desk.doc)
            desk.sel = "b"
            desk.send("上移 2 半音")
            wait()
            assert requests[-1]["block"] == ["b"] and desk.doc == before
            assert desk.preview["upper"][1][3] == 69
            desk.cancel()
            assert desk.sel == "b"
            desk.toggle_lock()
            protected = deepcopy(desk.doc)
            desk.suggest()
            assert not desk.busy and not desk.preview and "锁定" in desk.status
            desk.sel = None
            desk.span = (0, 4)
            desk.suggest()
            wait()
            assert requests[-1]["block"] == ["a"] and requests[-1]["span"] == [0, 4]
            assert desk.preview["upper"][1] == protected["upper"][1]
            desk.accept()
            desk.undo()
            assert desk.doc == protected
            cloud_panel.score_code(desk)
            dialog = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            next(b for b in children(dialog) if isinstance(b, ttk.Button) and b["text"] == "模型建议").invoke()
            wait()
            assert requests[-1]["block"] == ["a"] and requests[-1]["suggest"]
            desk.cancel()
            assert desk.doc == protected
            with patch.object(desk.cloud, "ready", return_value=False):
                desk.send("写首配乐")
                assert not desk.busy and not desk.preview and desk.status == "本地模型待配置"
            for version in ("v3", "v2"):
                cloud_panel.settings(desk)
                model = cloud_panel.local_midi.Client(version=version).model
                next(b for b in children(root) if isinstance(b, ttk.Button) and b["text"] == model).invoke()
                assert desk.cloud.version == version
            print("Local MIDI GUI: version, draft, note selection, locks, code, undo and missing model OK")
        finally:
            desk.cancel()
            desk.close()


if __name__ == "__main__":
    smoke()
