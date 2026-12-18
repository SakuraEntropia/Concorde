"""Exercise the actual modal windows, WAV pipeline and file boundary on an isolated project."""

import time
import tkinter as tk
import wave
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from main import Desk
from projects import read


def smoke(tmp):
    root = tk.Tk()
    errors = []

    def callback(kind, value, tb):
        import traceback

        errors.append("".join(traceback.format_exception(kind, value, tb)))

    root.report_callback_exception = callback
    d = Desk(root)
    root.update()
    starts = []

    def sink(path, repeating):
        with wave.open(str(path)) as wav:
            assert wav.getnframes() > 0 and any(wav.readframes(wav.getnframes()))
        starts.append(time.perf_counter())

    def wait(test):
        start = time.monotonic()
        while not errors and not test() and time.monotonic() - start < 45:
            root.update()
            time.sleep(0.005)
        root.update()
        assert not errors, errors
        assert test(), (d.status, d.message)

    def select(panel, uid):
        panel.tree.selection_set(uid)
        root.update()
        assert not errors, errors
        assert panel.uid == uid

    try:
        with patch.object(d.player, "start", sink), patch.object(d.player, "stop"):
            d.start_demo()
            wait(lambda: hasattr(d, "history_window"))
            p = d.history_window
            g = d.versions
            assert len(g.nodes) == 6 and len(p.tree.get_children()) == 1
            base, power, slow, film, other, mix = list(g.nodes)
            original = deepcopy(d.snapshot())
            p.mode(False)
            root.update()
            assert len(p.tree.get_children()) == 6
            p.filter()
            root.update()
            assert p.uid == film
            p.filter()
            p.mode(True)
            select(p, power)
            p.reference(power)
            select(p, slow)
            assert p.comparison.common_bpm == 108 and p.b["bpm"] == 96
            p.listen("A")
            wait(lambda: p.player.stamp is not None)
            p.listen("B")
            wait(lambda: p.player.stamp is not None)
            assert p.player.parts[0][0] > 0 and p.player.bpm == 108
            p.listen("solo")
            wait(lambda: p.player.stamp is not None)
            assert p.player.bpm == 96
            p.pause()
            select(p, film)
            p.listen("loop")
            wait(lambda: p.player.stamp is not None)
            assert p.player.parts[0][0] >= 32
            p.pause()
            assert d.snapshot() == original
            with patch(
                "history_panel.simpledialog.askstring",
                side_effect=["配乐方向", "前奏留作素材"],
            ):
                p.edit("name")
                p.edit("memo")
            p.favorite()
            root.update()
            assert (
                not g.nodes[film]["favorite"]
                and g.nodes[film]["memo"] == "前奏留作素材"
            )
            p.favorite()
            outputs = [
                tmp / "single.concorde",
                tmp / "extract.mid",
                tmp / "extract.wav",
            ]
            with patch(
                "tkinter.filedialog.asksaveasfilename",
                side_effect=list(map(str, outputs)),
            ):
                p.copy()
                p.export("mid")
                p.export("wav")
                wait(lambda: d.export_job is None)
            assert read(outputs[0])["score"] == g.state(film)["score"]
            assert "history" not in read(outputs[0])
            assert outputs[1].read_bytes().startswith(b"MThd") and outputs[
                2
            ].read_bytes().startswith(b"RIFF")
            print(
                "history, tree, metadata, A/B, original tempo, exports and independent copy passed",
                flush=True,
            )
            select(p, power)
            p.regions()
            root.update()
            assert not errors, errors
            r = d.region_window
            r.set_tracks(("keys", "drums"))
            r.select((32, 40))
            r.propose()
            wait(lambda: r.jobs is None)
            assert r.steps, r.message["text"]
            step = deepcopy(r.working)
            r.listen(True)
            wait(lambda: r.player.stamp is not None)
            r.player.pause()
            r.select((40, 48))
            r.propose()
            wait(lambda: r.jobs is None)
            assert len(r.steps) == 2
            r.undo()
            assert r.working == step and d.snapshot() == original
            with patch("tkinter.messagebox.askyesno", return_value=True):
                r.accept()
            assert d.doc == step and len(g.nodes) == 7
            d.undo()
            assert d.snapshot() == original and g.head == mix
            d.show_history()
            p = d.history_window
            select(p, film)
            with patch("tkinter.messagebox.askyesno", return_value=True):
                p.restore()
            assert d.doc == g.state(film)["score"] and mix in g.nodes
            d.tempo(4)
            d.checkpoint("新的配乐分支")
            assert g.nodes[g.head]["parent"] == film
            with patch(
                "file_menu.filedialog.asksaveasfilename",
                return_value=str(tmp / "history.concorde"),
            ):
                assert d.save_file()
            d.new_file()
            d.open_file(tmp / "history.concorde")
            assert len(d.versions.nodes) == 8 and d.versions.nodes[film]["favorite"]
            d.tempo(4)
            d.autosave()
            wait(lambda: d.recovery.job is not None and d.recovery.job.done())
            recovery = d.recovery.path
            assert read(recovery)["bpm"] == d.bpm
            with patch("file_menu.messagebox.askyesnocancel", return_value=False):
                d.recover(recovery)
            assert d.path is None and d.dirty and len(d.versions.nodes) == 8
            print(
                "region preview, local undo, commit/undo, branching, reopen and recovery passed",
                flush=True,
            )
            d.control = 20
            d.role = 5
            d.span = (32, 48)
            d.count = 3
            d.send("更震撼，但保留主旋律")
            wait(lambda: not d.busy)
            assert d.manager
            d.show_recommendations()
            root.update()
            chooser = next(
                t
                for t in root.winfo_children()
                if isinstance(t, tk.Toplevel) and "帮我选" in t.title()
            )
            before = deepcopy(d.doc)
            d.pin_take(d.take("C"))
            assert any(
                n["favorite"] and n["params"].get("uid") == d.take("C").uid
                for n in d.versions.nodes.values()
            )
            assert d.doc == before
            chooser.destroy()
            d.show_regions()
            root.update()
            r = d.region_window
            r.set_tracks(("drums",))
            r.select((32, 36))
            r.propose()
            wait(lambda: r.jobs is None)
            assert r.steps, r.message["text"]
            r.accept()
            wait(lambda: d.verifying is None)
            assert d.selected == "M" and d.can_adopt()
            assert "regions" in d.take().params
            prior = deepcopy(d.doc)
            d.accept()
            assert prior != d.doc
            d.undo()
            assert d.doc == prior
            assert not errors, errors
            print(
                "current candidate region, recommendations, validation and undo passed",
                flush=True,
            )
    finally:
        d.cancel()
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            d.close()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        patch("projects.recent_path", return_value=Path(folder) / "recent.json"),
    ):
        smoke(Path(folder))
