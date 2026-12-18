"""Offline, real Tk and WAV integration test. No speaker output or saved files."""

import time
import tkinter as tk
import wave
from copy import deepcopy
from statistics import median
from unittest.mock import patch

from main import Desk
from session import ROLES


def smoke():
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda exc, val, tb: failures.append(str(val))
    d = Desk(root)
    root.update()
    starts = []
    ticks = []

    def tick():
        ticks.append(time.perf_counter())
        if not d.closed:
            root.after(25, tick)

    def wait(predicate):
        deadline = time.perf_counter() + 70
        while not predicate() and not failures and time.perf_counter() < deadline:
            root.update()
            time.sleep(0.003)
        root.update()
        assert not failures, failures
        assert predicate(), (d.status, d.message, getattr(d, "readiness", {}))

    def press(key):
        d.c.event_generate(key)
        root.update()
        assert not failures, failures

    def click(label):
        for item in d.c.find_all():
            if d.c.type(item) != "text" or d.c.itemcget(item, "text") != label:
                continue
            x, y = d.c.coords(item)
            if x < d.split or y < 55:
                continue
            for action in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                d.c.event_generate(action, x=int(x), y=int(y))
            root.update()
            assert not failures, failures
            return
        raise AssertionError(label)

    def sink(path, repeating):
        with wave.open(str(path), "rb") as src:
            expected = sum(
                round(b * 60 * src.getframerate() / d.bpm)
                - round(a * 60 * src.getframerate() / d.bpm)
                for a, b in d.parts
            )
            assert src.getnframes() == expected > 0
            assert any(src.readframes(src.getnframes()))
        starts.append(time.perf_counter())

    def warm():
        return len(d.readiness) == 4 and set(d.readiness.values()) == {"就绪"}

    try:
        with patch.object(d.player, "start", sink), patch.object(d.player, "stop"):
            d.control = 20
            d.span = (32, 48)
            d.role = 5
            d.draw()
            original = deepcopy(d.snapshot())
            click("3")
            assert d.count == 3
            tick()
            start = time.perf_counter()
            d.prompt("让这段音乐更加震撼，但保留原来的旋律。")
            wait(lambda: not d.busy)
            assert d.manager and len(d.manager.versions) == 4
            created = time.perf_counter() - start
            assert d.doc == original["score"] and d.preview == d.take("B").score
            wait(warm)
            warmed = time.perf_counter() - start
            size = sum(len(f.result().data) for f in d.cache.jobs.values())
            print(
                f"Generation {created:.3f} s, cold all {warmed:.3f} s, cache {size / 2**20:.2f} MiB, longest tick interval {max(b - a for a, b in zip(ticks, ticks[1:], strict=False)) * 1000:.1f} ms",
                flush=True,
            )
            for w, h in ((1020, 650), (1350, 830)):
                root.geometry(f"{w}x{h}")
                root.update()
                assert d.keep.winfo_ismapped() and d.drop.winfo_ismapped()
                if d.card_limit < 3:
                    click("↓")
                    assert d.card_offset == 1
                    click("↑")
                for item in d.c.find_all():
                    if d.c.type(item) == "text":
                        left, top, right, bottom = d.c.bbox(item)
                        if left >= d.split and 55 < top < h - 24:
                            assert right <= w and bottom <= h - 66, (
                                d.c.itemcget(item, "text"),
                                d.c.bbox(item),
                            )
            click("循环选区")
            wait(lambda: d.stamp is not None)
            d.c.focus_force()
            root.update()
            latencies = []
            drift = []
            for n in (3, 4, 1, 2, 4, 3, 2, 1, 4):
                old = d.current_position()
                then = time.perf_counter()
                press(f"<KeyPress-{n}>")
                wait(lambda: d.stamp is not None)
                latencies.append(1000 * (starts[-1] - then))
                drift.append(abs(d.parts[0][0] - old))
                assert d.active() == d.take("ABCD"[n - 1]).score
                assert d.repeating and d.play_ranges() == ((32, 48),)
            assert max(drift) < 0.25, drift
            print(
                f"Warm switches n={len(latencies)} median {median(latencies):.1f} ms, max {max(latencies):.1f} ms, max cursor difference {max(drift):.4f} beats",
                flush=True,
            )
            press("<KeyPress-r>")
            wait(lambda: d.stamp is not None and d.before)
            assert not d.can_adopt()
            press("<KeyRelease-r>")
            wait(lambda: d.stamp is not None and not d.before)
            assert d.active() == d.take("D").score
            d.stop()
            d.draw()
            click("▶ 组合")
            wait(lambda: d.take().validation.ok and d.stamp is not None)
            d.stop()
            click("候选方案")
            click("自由组合")
            wait(lambda: d.take().validation.ok)
            click("全 B")
            wait(lambda: d.take().validation.ok)
            for i, letter in ((0, "A"), (1, "C"), (2, "C"), (4, "D")):
                dy = min(40, (d.height - 463) // 6)
                x = (
                    d.split
                    + 14
                    + 64
                    + ("ABCD".index(letter) + 0.5) * (d.sidebar - 28 - 95) / 4
                )
                d.c.event_generate("<ButtonPress-1>", x=int(x), y=int(269 + i * dy))
                root.update()
            wait(lambda: d.take().validation.ok)
            assert all(
                d.preview[r] == d.take(k).score[r]
                for r, k in zip(ROLES, "ACCBDB", strict=True)
            )
            assert d.snapshot() == original
            click("☆ 存组合")
            saved = deepcopy(d.take().score)
            assert d.manager.saved and d.take().favorite
            click("▶ 组合")
            wait(lambda: d.stamp is not None)
            d.stop()
            d.solo_track(3)
            assert d.audition_mutes() == [True, True, True, False, True, True]
            d.solo_track(3)
            click("全 B")
            wait(lambda: d.take().validation.ok)
            assert d.issue().suggested is not None
            before_adjust = deepcopy(d.preview)
            click("定位")
            assert d.head == d.issue().beat
            click("听这段")
            wait(lambda: d.stamp is not None)
            assert d.range_mode == "issue"
            d.stop()
            with patch("candidate_session.messagebox.askyesno", return_value=False):
                click("尝试调整")
                assert d.preview == before_adjust
            with patch("candidate_session.messagebox.askyesno", return_value=True):
                click("尝试调整")
            wait(lambda: d.take().validation.ok)
            assert d.preview != before_adjust
            click("撤销选择")
            assert d.preview == before_adjust
            click("保留效果")
            assert d.take().uid in d.dismissed
            click("撤销选择")
            assert d.preview == saved
            click("候选方案")
            old = [d.take(k).uid for k in "ABCD"]
            if d.card_limit < 3:
                d.scroll_cards(1)
            click("重做 D")
            wait(lambda: not d.regenerating)
            assert [d.take(k).uid for k in "ABC"] == old[:3] and d.take("D").uid != old[
                3
            ]
            click("自由组合")
            assert d.preview == saved and len(d.cache.jobs) <= 4
            d.keep.invoke()
            assert d.doc == saved and not d.manager
            d.undo()
            assert d.snapshot() == original
            d.send()
            wait(lambda: not d.busy)
            assert d.manager
            d.redo_candidate("C")
            d.cancel()
            assert not d.manager and d.snapshot() == original
            d.set_count(0)
            d.send("生成电子舞曲编配")
            wait(lambda: not d.busy)
            assert d.preview and not d.manager and d.keep["text"] == "采纳 B 改稿"
            d.cancel()
            assert d.snapshot() == original
            print(
                "Cards, keyboard, mix, advisory, adjustment, solo, regeneration, accept/undo, cancel and A/B fallback passed",
                flush=True,
            )
    finally:
        d.cancel()
        with patch("file_menu.messagebox.askyesnocancel", return_value=False):
            d.close()


if __name__ == "__main__":
    smoke()
