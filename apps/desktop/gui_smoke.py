"""Windowed integration checks. Run from the desktop folder on macOS or Windows."""

import tkinter as tk
import time
import wave
from copy import deepcopy
from unittest.mock import patch
from main import Desk, MAC
import curve_editor
from session import ROLES
import projects
import harness_replay
from pathlib import Path
from tempfile import TemporaryDirectory


def check_audio(output, path, loop):
    # Exercise the real key renderer without requiring system audio in CI.
    with wave.open(str(path), "rb") as wav:
        assert any(wav.readframes(wav.getnframes()))


@patch("audio.Output.start", new=check_audio)
def smoke():
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda exc, val, tb: failures.append(str(val))
    m = Desk(root)
    assert not any(m.doc[r] for r in ROLES) and set(m.doc["harmony"]) == {"N"}
    assert not m.dirty and not m.entry.get("1.0", "end-1c") and m.title == "未命名"
    # Fixed interval exercise fixture, independent of the bundled film cue.
    from arrangement import demo
    m.load_project(None, dict(score=demo(), bpm=108, control=0, modern=True,
                              loop=False, mute=[False]*6))
    m.role = 1
    m.fit()
    m.cloud, m.offline = None, True
    root.update()

    def wait():
        stop = time.monotonic() + 60
        while m.busy and time.monotonic() < stop:
            root.update()
            time.sleep(0.02)
        root.update()
        assert not m.busy and not failures, (m.status, failures)

    def click(x, y):
        for ev in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            m.c.event_generate(ev, x=int(x), y=int(y))
        root.update()

    def widget_click(button):
        root.update()
        x, y = button.winfo_width() // 2, button.winfo_height() // 2
        # A different application's window can obscure the generated click.
        # Keep the native hit test, raising only the smoke window while testing.
        if root.winfo_containing(button.winfo_rootx() + x, button.winfo_rooty() + y) is None:
            root.attributes("-topmost", True)
            root.update()
        assert (
            root.winfo_containing(button.winfo_rootx() + x, button.winfo_rooty() + y)
            == button
        )
        for seq in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            button.event_generate(seq, x=x, y=y)
            root.update()
        root.attributes("-topmost", False)

    def slide(level):
        m.c.event_generate(
            "<ButtonPress-1>",
            x=int(m.split + 24 + m.slider_width * m.control / 100),
            y=150,
        )
        for ev in ("<B1-Motion>", "<ButtonRelease-1>"):
            m.c.event_generate(
                ev, x=round(m.split + 24 + m.slider_width * level / 100), y=150
            )
        root.update()
        assert m.control == level

    try:
        for width, height in [(1020, 650), (1350, 830)]:
            root.geometry(f"{width}x{height}+0+0")
            root.update()
            slide(0)
            assert m.entry.winfo_height() > 100
            click(96, 68)
            assert m.panel and m.panel.track.current() == m.role
            m.panel.close()
            click(89, 96)
            assert m.panel and m.panel.track.current() == 0
            m.panel.close()
            initial = deepcopy(m.doc)
            a, t, b, z = m.auto_box
            click((a + b) / 2, t)
            assert m.doc["automation"]["tension"]["points"][1] == [0.5, 100]
            m.c.event_generate("<ButtonPress-1>", x=round((a + b) / 2), y=t)
            m.c.event_generate("<B1-Motion>", x=round(a + (b - a) * 0.75), y=z)
            m.c.event_generate("<ButtonRelease-1>", x=round(a + (b - a) * 0.75), y=z)
            root.update()
            assert m.doc["automation"]["tension"]["points"][1] == [0.75, 0]
            m.c.event_generate("<Button-3>", x=round(a + (b - a) * 0.75), y=z)
            root.update()
            assert len(m.doc["automation"]["tension"]["points"]) == 2
            for _ in range(3):
                m.undo()
            assert m.doc == initial
            click(108, m.track_end + 14)
            click(35, m.track_end + 41)
            for ev, u, v in [
                ("<ButtonPress-1>", 0, 1),
                ("<B1-Motion>", 0.5, 0),
                ("<ButtonRelease-1>", 1, 1),
            ]:
                m.c.event_generate(
                    ev, x=round(a + (b - a) * u), y=round(t + (z - t) * v)
                )
                root.update()
            assert m.doc["automation"]["motif"]["points"] == [
                [0, 0],
                [0.5, 100],
                [1, 0],
            ]
            click(92, m.track_end + 42)
            assert not m.doc["automation"]["motif"]["enabled"]
            m.undo()
            m.toggle_tool()
            m.choose_lane("tension")
            win = curve_editor.editor(m)
            root.update()
            win.event_generate("<Return>")
            root.update()
            if win.winfo_exists():
                win.destroy()
            m.undo()
            assert m.doc == initial
            click(m.split + m.sidebar - 135, 178)
            wait()
            assert m.doc["shape"]["take"] == 1 and not m.preview, (m.message, m.status)
            m.undo()
            assert m.doc == initial
            count = len(m.past)
            click(m.split + 115, 300)
            wait()
            assert m.preview is None and all(m.doc[r] for r in ROLES), (
                m.status,
                m.message,
            )
            assert len(m.past) == count + 1 and not m.keep.winfo_ismapped()
            assert m.dirty
            click(48, 83 + 5 * m.lane_height + 12)
            click(m.split - 30, 70)
            assert m.role == 5 and m.roll.left == 48
            click(48, 83 + 2 * m.lane_height + 12)
            n = next(n for n in m.doc["keys"] if n[1] == 48)
            click(m.left + m.cell * 2.5, m.top + (m.hi - n[3] + 0.5) * m.rh)
            assert m.sel == n[0], (m.sel, n, m.hi, m.lo, m.roll, m.span, m.role, m.status)
            m.undo()
            assert m.doc == initial
            click(48, 83 + m.lane_height + 12)
            slide(40)
            click(m.split + 115, 322)
            wait()
            assert (
                m.preview
                and m.preview["upper"] == initial["upper"]
                and m.preview["keys"] == initial["keys"]
            )
            click(m.split + m.sidebar - 68, 245 + 31 * 5 + 13)
            assert (
                m.preview["drums"] == initial["drums"]
                and m.preview["bass"] != initial["bass"]
            )
            widget_click(m.keep)
            assert (
                m.doc["drums"] == initial["drums"] and m.doc["bass"] != initial["bass"]
            )
            assert "drums" in m.last_run["kept"]
            assert harness_replay.replay(m.last_run).score == m.doc
            m.undo()
            click(48, 83 + m.lane_height + 12)
            slide(100)
            for accept in [False, True]:
                click(m.split + 115, 294)
                wait()
                assert m.preview and m.doc == initial, (
                    m.status,
                    m.message,
                    m.role,
                    m.control,
                    failures,
                )
                # Pump preparation callbacks but do not run a repeating playback
                # timer inside Tk.update(), which drains all ready events.
                schedule = root.after

                def pump(delay, callback, *args):
                    if callback.__name__ != "step":
                        return schedule(delay, callback, *args)

                with (
                    patch.object(m.player, "start") as started,
                    patch.object(root, "after", pump),
                ):
                    click(m.split + 66, m.height - 166)
                    assert m.before
                    if accept:
                        until = time.monotonic() + 120
                        while m.render_job and time.monotonic() < until:
                            root.update()
                            time.sleep(0.02)
                        assert m.status == "播放中", (m.status, failures)
                        started.assert_called_once()

                    widget_click(m.keep if accept else m.drop)
                assert m.preview is None and not m.before and not m.running, (
                    m.status,
                    failures,
                )
                root.update()
                assert not m.keep.winfo_ismapped() and not m.drop.winfo_ismapped()
                assert len(m.past) == count + int(accept)
                if accept:
                    assert m.doc["lower"][1][3] == 58
                    m.undo()
                assert m.doc == initial
            m.fit()
            original_rows = m.roll.rows
            click(264, m.divider + 23)
            click(406, m.divider + 23)
            assert m.roll.beats == 12 and m.roll.rows < original_rows, m.roll
            assert m.role == 1
            x = m.left + m.cell * 2.5
            t = m.beat_at(x)
            n = next(v for v in m.doc["lower"] if v[1] == t)
            click(x, m.top + (m.hi - n[3] + 0.5) * m.rh)
            assert m.sel == n[0], (m.sel, n, m.hi, m.lo, m.roll, m.span, m.role, m.status)
            m.c.event_generate("<ButtonPress-1>", x=m.left + 5, y=m.top - 10)
            m.c.event_generate(
                "<B1-Motion>", x=int(m.left + 3.7 * m.cell), y=m.top - 10
            )
            m.c.event_generate(
                "<ButtonRelease-1>", x=int(m.left + 3.7 * m.cell), y=m.top - 10
            )
            assert m.span == (m.roll.left, m.roll.left + 4)
            m.all()
            m.c.event_generate("<ButtonPress-1>", x=230, y=m.divider)
            m.c.event_generate("<B1-Motion>", x=230, y=m.divider - 70)
            m.c.event_generate("<ButtonRelease-1>", x=230, y=m.divider)
            assert m.splitter == 64
            m.splitter = 0
            m.fit()
            m.c.event_generate(
                "<" + ("Command" if MAC else "Control") + "-MouseWheel>",
                x=310,
                y=m.top + 10,
                delta=120,
            )
            assert m.roll.beats == 12
            m.c.event_generate("<Alt-MouseWheel>", x=310, y=m.top + 10, delta=120)
            assert m.roll.rows < original_rows
            m.fit()
            assert m.roll.beats == 16
            m.send("倒影")
            m.cancel()
            assert m.doc == initial and not m.busy
            last_run = m.last_run
            with patch(
                "harness_replay.compose",
                side_effect=ValueError("SYS-003 noisy machine diagnostic"),
            ):
                m.send("倒影")
                wait()
            assert "SYS" not in m.message and m.doc == initial
            assert m.last_run is last_run and m.pending_run is None
            print(width, height, "passed", flush=True)
        with (
            TemporaryDirectory() as tmp,
            patch("projects.recent_path", return_value=Path(tmp) / "recent.json"),
            patch("file_menu.messagebox.showerror") as err,
        ):
            import onboarding

            onboarding.first_run(m)
            root.update()
            assert m.guide.winfo_exists()
            for step in range(5):
                assert m.guide_step == step
                m.guide.winfo_children()[0].event_generate(
                    "<ButtonPress-1>", x=355, y=202
                )
                root.update()
            assert m.guide is None and onboarding.marker().exists()
            onboarding.first_run(m)
            assert m.guide is None
            print("first-run tutorial / timeline automation passed", flush=True)
            dest = Path(tmp) / "编曲.concorde"
            other = Path(tmp) / "copy.concorde"
            slide(0)
            m.send("流行")
            wait()
            slide(60)
            m.tempo(4)
            m.muting(2)
            expected = deepcopy(m.snapshot())
            with (
                patch(
                    "file_menu.filedialog.asksaveasfilename",
                    side_effect=[str(dest), str(other)],
                ),
                patch("tkinter.Menu.tk_popup"),
            ):
                click(160, 27)
                assert m.popup.entrycget(0, "label") == "新建空白工程"
                click(238, 26)
                assert m.path == dest and not m.dirty and dest.exists()
                m.popup.invoke("另存为…")
                assert (
                    m.path == other
                    and not m.dirty
                    and projects.recent() == [other, dest]
                )
            m.tempo(4)
            with patch("file_menu.messagebox.askyesnocancel", return_value=None):
                m.new_file()
                assert m.path == other and m.dirty
            with patch("file_menu.messagebox.askyesnocancel", return_value=False):
                m.new_file()
                assert m.path is None and not any(m.doc[r] for r in ROLES)
            root.update()
            assert not any(
                isinstance(w, tk.Toplevel) and "新建工程" in w.title()
                for w in root.winfo_children()
            )
            m.entry.delete("1.0", "end")
            m.entry.insert("1.0", "抒情钢琴编配")
            widget_click(m.submit)
            wait()
            assert all(m.doc[r] for r in ROLES) and not m.preview and m.dirty
            accepted = m.versions.head
            m.undo()
            # The score returned to its saved state, but the new branch still needs saving.
            assert m.snapshot() == m.saved and m.dirty
            assert accepted in m.versions.nodes and m.versions.head != accepted
            with (
                patch("file_menu.messagebox.askyesnocancel", return_value=False),
                patch("file_menu.filedialog.askopenfilename", return_value=str(dest)),
            ):
                click(358, 27)
            assert m.snapshot() == expected and not m.dirty
            other.write_text("bad")
            m.open_file(other)
            assert err.called and m.path == dest and m.snapshot() == expected
            print("project menu / reopen / cancel / invalid file passed", flush=True)
            slide(0)
            with patch("tkinter.Menu.tk_popup"):
                click(m.split + m.sidebar - 85, 77)
                m.genre_menu.invoke(5)
            assert m.genre == "摇滚"
            m.send("摇滚独奏")
            wait()
            assert (
                m.doc["genre"] == "摇滚" and m.roll.length == 96 and m.span == (0, 96)
            ), (m.message, m.span)
            click(m.split - 8, 70)
            assert m.roll.right == 96
            m.undo()
            assert m.roll.length == 64 and m.head == 0
            m.undo(True)
            assert m.roll.length == 96
            m.change_genre("不限定类型")
            m.send("雾港3小节 → 追逐5小节 → 黎明2小节")
            wait()
            assert m.roll.length == 40 and m.doc["sections"][2]["name"] == "黎明"
            click(m.split - 40, m.height - 13)
            overview = next(
                w
                for w in root.winfo_children()
                if isinstance(w, tk.Toplevel) and "听曲式" in w.title()
            )
            overview.destroy()
            print("form menu / free form / variable timeline passed", flush=True)
        assert not failures, failures
    finally:
        m.cancel()
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            m.close()


if __name__ == "__main__":
    smoke()
