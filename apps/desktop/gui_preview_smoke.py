"""Real Tk, composer and PCM pipeline. The default output sink is silent."""

import sys
import time
import tkinter as tk
import wave
from copy import deepcopy
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import audio
import harness_replay
import plugin_host
from audio_cache import PCM
from test_cloud import Stub
from test_contract import seed, SCORE, PROMPT
from main import Desk
from session import ROLES


def smoke(device=False):
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda exc, val, tb: failures.append(str(val))
    desk = Desk(root)
    desk.cloud, desk.offline = None, True
    desk.open_example()
    root.update()
    starts = []
    device_start, device_stop = desk.player.start, desk.player.stop
    read_mix = PCM.load

    def read_pcm(path):
        pcm = read_mix(path)
        # Exercise the real system player without emitting music.
        return PCM(pcm.channels, pcm.rate, bytes(len(pcm.data))) if device else pcm

    def stop():
        if device:
            device_stop()

    def sink(path, repeating):
        if device:
            device_start(path, repeating)
        starts.append((time.perf_counter(), repeating))
        with wave.open(str(path), "rb") as src:
            expected = sum(
                round(b * 60 * src.getframerate() / desk.transport_bpm)
                - round(a * 60 * src.getframerate() / desk.transport_bpm)
                for a, b in desk.parts
            )
            assert src.getnframes() == expected > 0

    def pump(until):
        deadline = time.monotonic() + 60
        while not until() and time.monotonic() < deadline and not failures:
            root.update()
            time.sleep(0.002)
        root.update()
        assert not failures, failures
        assert until(), (desk.message, desk.status)

    def click(x, y):
        for kind in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            desk.c.event_generate(kind, x=int(x), y=int(y))
        root.update()
        assert not failures, failures

    def draft():
        desk.send("生成电影配乐编配")
        pump(lambda: not desk.busy)
        assert desk.preview and desk.diff and desk.diff.targets
        beat, role, _ = desk.diff.targets[0]
        assert (desk.head, desk.role) == (beat, role)

    def check_exports(score, bpm):
        with TemporaryDirectory() as folder:
            mid = Path(folder) / "take.mid"
            wav = Path(folder) / "take.wav"
            with patch("main.filedialog.asksaveasfilename", side_effect=[str(mid), str(wav)]):
                desk.export("mid")
                desk.export("wav")
                pump(lambda: desk.export_job is None)
            reference = Path(folder) / "reference"
            audio.midi(reference, score, bpm)
            assert mid.read_bytes() == reference.read_bytes()
            # A configured host adds room processing for scores with a mix.
            # Compare against an independent render of the expected take.
            plugin_host.render(reference, score, bpm, desk.audition_mutes())
            actual = read_mix(wav)
            assert actual == read_mix(reference)
            assert len(actual.data) == round(score["lengthQN"] * 60 * actual.rate / bpm) * actual.channels * 2

    def playing():
        pump(lambda: desk.stamp is not None)
        assert desk.running and desk.status == "播放中"

    try:
        with (
            patch.object(desk.player, "start", sink),
            patch.object(desk.player, "stop", stop),
            patch.object(PCM, "load", side_effect=read_pcm),
        ):
            desk.control = 40
            desk.role = 5
            desk.span = (32, 48)
            desk.head = 6.75
            desk.mute[0] = True
            desk.solo_track(1)
            start_state = deepcopy(desk.snapshot())
            start_view = (
                desk.head,
                desk.span,
                desk.role,
                deepcopy(desk.roll),
                set(desk.solo),
            )
            draft()
            first = desk.preview
            assert desk.diff.bounds == (32, 48), desk.diff.bounds
            for width, height in [(1020, 650), (1350, 830)]:
                root.geometry(f"{width}x{height}")
                root.update()
                assert desk.keep.winfo_ismapped() and desk.drop.winfo_ismapped()
                assert desk.c.find_withtag("diff-added") and desk.c.find_withtag("diff-removed")
                click(width - 55, 117)
                assert not desk.show_marks and not desk.c.find_withtag("diff-added")
                click(width - 55, 117)
                click(desk.split + 64, 245 + 31 * 5 + 12)
                assert (
                    desk.role == 5 and desk.head == desk.diff.by_role["drums"][0].start
                )
                assert desk.c.find_withtag("diff-added")
                assert desk.c.find_withtag("diff-removed")
                # A compact panel must never overlap the action buttons.
                assert desk.keep.winfo_y() > 245 + 31 * 5 + 26
            desk.jump(1)
            desk.jump(-1)
            click(130, 83 + 3 * desk.lane_height + 10)
            assert desk.solo == {"lower", "bass"}
            desk.changed_tracks()
            assert desk.audition_mutes() == [
                m or r not in desk.diff.roles for m, r in zip(desk.mute, ROLES)
            ]
            desk.changed_tracks()
            assert desk.solo == {"lower", "bass"} and desk.snapshot() == start_state
            desk.solo_track(3)
            desk.solo_track(1)
            for event, cell in (
                ("<ButtonPress-1>", 1.3),
                ("<B1-Motion>", 3.65),
                ("<ButtonRelease-1>", 3.65),
            ):
                desk.c.event_generate(
                    event,
                    x=int(desk.left + desk.cell * cell),
                    y=int(desk.top - 10),
                    state=257,
                )
            root.update()
            assert desk.span == (desk.roll.left + 1.25, desk.roll.left + 3.75), (
                desk.span
            )
            desk.play(True)
            playing()
            context = audio.context_window(desk.span, desk.roll.length)
            assert desk.parts == (context,)
            desk.compare(True)
            playing()
            assert desk.parts[0][1] == context[1] and not desk.repeating
            desk.compare(False)
            desk.loop_region("selection")
            playing()
            assert starts[-1][1] and desk.parts == (desk.span,)
            desk.cycle_padding()
            playing()
            assert desk.play_ranges() == ((desk.span[0] - 1, desk.span[1] + 1),)
            desk.loop_region("changes")
            playing()
            assert desk.parts == ((31, 49),), desk.parts
            pump(lambda: all(f.done() for f in desk.cache.jobs.values()))
            times = []
            for i in range(10):
                pos = desk.current_position()
                start = time.perf_counter()
                desk.compare(i % 2 == 0)
                assert abs(desk.parts[0][0] - pos) < 0.02
                playing()
                times.append((starts[-1][0] - start) * 1000)
                assert desk.active() is (desk.doc if i % 2 == 0 else first)
            print(
                f"warm switch, silent device={device}, n=10, median={median(times):.1f} ms, "
                f"range={min(times):.1f}–{max(times):.1f} ms",
                flush=True,
            )
            desk.c.focus_force()
            root.update()
            desk.c.event_generate("<KeyPress-r>")
            playing()
            assert desk.before
            desk.c.event_generate("<KeyRelease-r>")
            pump(lambda: not desk.before)
            playing()
            assert not desk.hold_original
            desk.muting(3)
            desk.tempo(4)
            desk.toggle_loop()
            assert desk.snapshot() == start_state
            desk.cancel()
            assert desk.snapshot() == start_state
            assert (desk.head, desk.span, desk.role, desk.roll, desk.solo) == start_view
            assert not desk.running and not desk.before and desk.preview is None
            draft()
            desk.toggle_part("drums")
            assert "drums" not in desk.diff.roles
            chosen = deepcopy(desk.preview)
            desk.compare(True)
            playing()
            desk.accept()
            assert desk.doc == chosen and "drums" in desk.last_run["kept"]
            assert harness_replay.replay(desk.last_run).score == chosen
            desk.undo()
            assert desk.snapshot() == start_state
            assert not desk.preview and not desk.running

            # Stale callbacks cannot resume playback after fast switching/cancel.
            draft()
            desk.compare(True)
            desk.compare(False)
            desk.cancel()
            count = len(starts)
            done = []
            root.after(120, lambda: done.append(True))
            pump(lambda: done)
            assert len(starts) == count and desk.snapshot() == start_state
            assert not desk.cache.jobs

            # Different lengths and speeds use a common beat timeline, native exports.
            doc = seed()
            doc["bass"] = [["late", 45, 1, 42, 66, 0]]
            desk.load_project(None, dict(desk.snapshot(), score=doc, bpm=90, control=0,
                                         mute=[False] * 6))
            assert not desk.solo and not desk.diff
            desk.turns.append(("初稿", "已完成"))
            desk.cloud, desk.offline = Stub(SCORE), False
            desk.send(PROMPT + "速度120。")
            pump(lambda: not desk.busy)
            assert desk.preview and desk.preview["lengthQN"] == 32, desk.message
            assert desk.active_bpm() == 120 and desk.roll.length == 64
            chosen = deepcopy(desk.preview)
            desk.toggle_part("bass")
            assert desk.preview == chosen and not chosen["bass"]
            desk.locate_track(3)
            assert desk.head == 45
            desk.compare(False)
            playing()
            assert not any(read_mix(desk.output_path).data)
            pos = desk.current_position()
            desk.compare(True)
            assert abs(desk.parts[0][0] - pos) < 0.02
            playing()
            assert desk.transport_bpm == 90
            desk.stop()
            check_exports(doc, 90)
            desk.head = 8.25
            count = len(starts)
            for original in (False, True, False, True, False):
                desk.compare(original)
            playing()
            assert len(starts) == count + 1 and desk.parts == ((8.25, 64),)
            assert desk.transport_bpm == 120 and desk.preview == chosen
            desk.stop()
            check_exports(chosen, 120)
            desk.compare(True)
            desk.keep.invoke()
            assert desk.doc == chosen and desk.bpm == 120 and desk.roll.length == 32
            assert not desk.running and not desk.cache.jobs
            desk.undo()
            assert desk.doc == doc and desk.bpm == 90 and desk.roll.length == 64
            desk.undo(True)
            assert desk.doc == chosen and desk.bpm == 120
            assert not failures, failures
            print(
                "preview, solo, selection, hold, cancellation, undo and exports passed",
                flush=True,
            )
    finally:
        desk.cancel()
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            desk.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch("projects.recent_path", return_value=Path(tmp) / "recent.json"):
        smoke("--silent-device" in sys.argv)
