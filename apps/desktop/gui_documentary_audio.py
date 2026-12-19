"""Tk File menu to a real temporary PCM export. No plug-in, API or speaker."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import tkinter as tk
from unittest.mock import patch
import wave

import documentary_audio
from main import Desk
from test_documentary_audio import short_score


def smoke(folder):
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args[1])
    desk = Desk(root)
    root.geometry("1020x650+0+0")
    release = Event()
    target = folder / "试听.wav"

    def choose():
        # Exercise the canvas hit target and native menu command. Do not
        # block an unattended run on the OS menu bar or a file picker.
        with patch.object(tk.Menu, "tk_popup") as popup:
            for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                desk.c.event_generate(event, x=173, y=25)
            popup.assert_called_once()
        desk.popup.invoke("导出配乐试听 WAV…")
        root.update()
        assert not errors, errors

    try:
        root.update()
        with patch("main.filedialog.asksaveasfilename", return_value=str(target)) as save:
            choose()
            save.assert_not_called()
            assert "静音" in desk.status
            desk.load_project(None, dict(score=short_score(), bpm=120, control=0,
                                         modern=True, mute=[False] * 6, loop=False))
            desk.remember_monitor()
            desk.preview = desk.proposal = deepcopy(desk.doc)
            desk.preview["upper"][0][3] = 74
            desk.pending_run = {"input": {"bpm": 160}}
            desk.refresh_changes()
            desk.changed_tracks()
            assert desk.audition_mutes() == [False, True, True, True, True, True]
            # Keep the job queued, switch takes and change the monitor before
            # it starts. Only the selected B at click time should be exported.
            desk.render_pool.submit(release.wait, 10)
            choose()
            assert "忽略插件" in save.call_args.kwargs["title"]
            assert desk.export_job and not target.exists()
            desk.before = True
            desk.only_changes = False
            desk.mute[0] = True
            desk.export("wav")
            save.assert_called_once()
            release.set()
            end = time.monotonic() + 30
            while desk.export_job and time.monotonic() < end:
                root.update()
                time.sleep(.01)
            assert not errors and desk.status == "已导出 试听.wav", (errors, desk.status)
            with wave.open(str(target), "rb") as wav:
                assert wav.getparams()[:4] == (2, 2, 44100, 6 * 44100)
                assert any(wav.readframes(44100))
            expected = folder / "expected.wav"
            documentary_audio.export_wav(expected, desk.preview, 160, [False] + [True] * 5)
            assert target.read_bytes() == expected.read_bytes()
            assert desk.doc["upper"][0][3] == 62 and desk.preview["upper"][0][3] == 74
        print("Tk menu, B snapshot, monitored tracks, asynchronous PCM and duplicate export guard OK")
    finally:
        release.set()
        desk.cancel()
        desk.close()


if __name__ == "__main__":
    with (TemporaryDirectory() as tmp,
          patch("projects.recent_path", return_value=Path(tmp) / "recent.json"),
          patch("file_menu.messagebox.askyesnocancel", return_value=False),
          patch("plugin_host.render", side_effect=AssertionError("unexpected plug-in render"))):
        smoke(Path(tmp))
