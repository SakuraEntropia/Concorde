"""Real Tk startup paths, disposable cue projects, silent output and no API."""

from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from unittest.mock import patch

from cue_examples import launch
from main import Desk


def smoke(folder):
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda _, error, tb: errors.append(error)
    desk = Desk(root)

    def wait(predicate):
        deadline = time.monotonic() + 25
        while True:
            root.update()
            assert not errors, errors
            if predicate():
                return
            assert time.monotonic() < deadline, (desk.status, desk.message)
            time.sleep(.02)

    try:
        with patch("cloud_panel.vault.access", side_effect=AssertionError):
            launch(desk, ["--ab-demo", "--connect"])
            wait(lambda: desk.preview)
            assert desk.offline and desk.cloud is None and desk.path is None
            assert desk.bpm == 80 and desk.span == (32, 48)
            assert desk.diff.bounds == (32, 48)
            original = desk.doc
            assert desk.preview["upper"] == original["upper"]
            desk.cancel()
            launch(desk, ["--multi-demo"])
            wait(lambda: desk.manager)
            assert list(desk.manager.versions) == list("ABCD")
            assert all(t.score["upper"] == original["upper"] for t in desk.manager.versions.values())
            desk.select_take("C")
            desk.accept()
            assert not desk.preview and desk.past
            desk.undo()
            assert desk.doc == original
            launch(desk, ["--history-demo"])
            wait(lambda: hasattr(desk, "history_window"))
            assert len(desk.versions.nodes) == 6
            uid, = desk.history_window.tree.selection()
            assert desk.versions.nodes[uid]["favorite"]
            assert desk.path is None and desk.doc["upper"] == original["upper"]
            desk.history_window.close()
        with patch("cloud_panel.vault.access", return_value=None) as vault:
            launch(desk, ["--connect"])
            wait(lambda: vault.called)
            window = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            assert "模型设置" in window.title()
            window.event_generate("<Escape>")
            root.update()
        print("Tide Line A/B, three arrangements, six history nodes and explicit connect OK")
    finally:
        if desk.preview or desk.busy:
            desk.cancel()
        desk.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch("projects.recent_path", return_value=Path(tmp) / "recent.json"), \
            patch("audio.Output.start", side_effect=AssertionError), patch("audio.Output.stop"), \
            patch("api_provider.Client.call", side_effect=AssertionError), \
            patch("local_midi.Client.call", side_effect=AssertionError), \
            patch("file_menu.messagebox.askyesnocancel", return_value=False):
        smoke(Path(tmp))
