"""Windowed integration checks. Run from the desktop folder on macOS or Windows."""

import tkinter as tk
import time
from copy import deepcopy
from unittest.mock import patch
from main import Desk, MAC


def smoke():
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda exc, val, tb: failures.append(str(val))
    m = Desk(root)
    root.update()

    def wait():
        stop = time.monotonic() + 15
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
        assert (
            root.winfo_containing(button.winfo_rootx() + x, button.winfo_rooty() + y)
            == button
        )
        for seq in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            button.event_generate(seq, x=x, y=y)
            root.update()

    try:
        for width, height in [(1020, 650), (1350, 830)]:
            root.geometry(f"{width}x{height}")
            root.update()
            if m.pro:
                click(m.split + 164, 75)
            initial = deepcopy(m.doc)
            count = len(m.past)
            click(m.split + 115, 377)
            wait()
            assert m.doc["lower"][3][3] == 71 and m.preview is None, (
                m.status,
                m.message,
            )
            assert len(m.past) == count + 1 and not m.keep.winfo_ismapped()
            m.undo()
            assert m.doc == initial
            click(m.split + 230, 77)
            assert m.pro
            for accept in [False, True]:
                click(m.split + 115, 345)
                wait()
                assert m.preview and m.doc == initial
                with patch.object(m.player, "start"):
                    click(m.split + 66, m.height - 166)
                    assert m.before
                    if accept:
                        until = time.monotonic() + 8
                        while m.render_job and time.monotonic() < until:
                            root.update()
                            time.sleep(0.02)
                        assert m.status == "播放中"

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
            click(264, m.divider + 23)
            click(406, m.divider + 23)
            assert m.roll.beats == 12 and m.roll.rows == 16, m.roll
            x = m.left + m.cell * 2.5
            t = m.beat_at(x)
            n = next(v for v in m.doc["lower"] if v[1] == t)
            click(x, m.top + (m.hi - n[3] + 0.5) * m.rh)
            assert m.sel == n[0]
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
                y=333,
                delta=120,
            )
            assert m.roll.beats == 12
            m.c.event_generate("<Alt-MouseWheel>", x=310, y=333, delta=120)
            assert m.roll.rows == 16
            m.fit()
            assert m.roll.beats == 16
            m.send("倒影")
            m.cancel()
            assert m.doc == initial and not m.busy
            with patch(
                "main.compose",
                side_effect=ValueError("SYS-003 noisy machine diagnostic"),
            ):
                m.send("倒影")
                wait()
            assert "SYS" not in m.message and m.doc == initial
            print(width, height, "passed", flush=True)
        assert not failures, failures
    finally:
        m.close()


if __name__ == "__main__":
    smoke()
