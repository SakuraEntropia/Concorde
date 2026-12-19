"""Local example playback. Only the Tk thread touches output or widgets."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path
import time
from tkinter import ttk

import audio
from keyword_examples import BEATS, EXAMPLES, score
from session import ROLES


class Player:
    def __init__(self, desk):
        self.desk = desk
        self.output = audio.Output()
        self.pool = ThreadPoolExecutor(1)
        self.cache = OrderedDict()
        self.directory = Path(desk.tmp.name)
        self.serial = count()
        self.job = self.timer = self.notify = None
        self.playing = False

    def _render(self, clip, bpm):
        # Serialized in the worker. A cancelled render may finish and populate
        # the cache, but it can never start playback.
        key = (clip, bpm, audio.RATE)
        if key in self.cache and self.cache[key].is_file():
            self.cache.move_to_end(key)
            return self.cache[key]
        path = self.directory / f"example-{next(self.serial)}.wav"
        try:
            audio.render(path, score(clip), bpm, [False] * len(ROLES))
        except Exception:
            path.unlink(missing_ok=True)
            raise
        self.cache[key] = path
        if len(self.cache) > 32:
            _, oldest = self.cache.popitem(last=False)
            oldest.unlink(missing_ok=True)
        return path

    def stop(self, message="已停止"):
        if self.timer is not None:
            self.desk.root.after_cancel(self.timer)
            self.timer = None
        if self.job:
            self.job.cancel()
            self.job = None
        # On Windows even stopping an idle Output silences other PlaySound users.
        if self.playing:
            self.playing = False
            try:
                self.output.stop()
            except (OSError, RuntimeError):
                message = "无法停止，请检查音频设备。"
        if self.notify:
            notify, self.notify = self.notify, None
            notify(message, False)

    def close(self):
        self.stop()
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.cache.clear()  # Desk removes the temporary directory after shutdown.

    def play(self, clip, label, notify):
        self._play(self._render, clip, self.desk.bpm, BEATS, label, notify)

    def play_score(self, doc, bpm, notify):
        # Use the same local transport without caching whole songs or loading plugins.
        def render(song, tempo):
            path = self.directory / "program.wav"
            audio.render(path, song, tempo, [False] * len(ROLES))
            return path

        self._play(render, doc, bpm, doc["lengthQN"], "音乐程序", notify)

    def _play(self, render, material, bpm, beats, label, notify):
        self.stop()
        desk = self.desk
        if desk.closed or desk.running:
            notify("请先暂停工程播放。", False)
            return
        # Invalidate a late plugin key preview before taking the device.
        if hasattr(desk, "audition"):
            desk.key_token = None
            if getattr(desk, "key_job", None):
                desk.key_job.cancel()
                desk.key_job = None
            try:
                desk.audition.stop()
            except (OSError, RuntimeError):
                notify("请检查音频设备。", False)
                return
        self.notify = notify
        notify(f"准备{label}…", True)
        job = self.job = self.pool.submit(render, material, bpm)

        def poll():
            if self.job is not job:
                return
            self.timer = None
            if desk.closed or desk.running:
                self.stop()
                return
            if job.done() and not self.playing:
                try:
                    path = job.result()
                except Exception:
                    self.stop("渲染失败，请重试。")
                    return
                try:
                    self.output.start(path, False)
                except (OSError, RuntimeError):
                    self.stop("无法播放，请检查音频设备。")
                    return
                self.playing = True
                self.end = time.monotonic() + beats * 60 / bpm
                notify(f"{label}播放中 · {bpm} BPM", True)
            if self.playing:
                process = self.output.player
                if process and process.poll() is not None:
                    self.stop("无法播放，请检查音频设备。" if process.returncode else "播放完毕")
                    return
                if time.monotonic() >= self.end:
                    self.stop("播放完毕")
                    return
            self.timer = desk.root.after(25, poll)

        poll()


class Controls(ttk.Frame):
    """Shared by the keyword picker and the read-only suggestion listener."""

    def __init__(self, parent, player):
        super().__init__(parent)
        self.player = player
        self.hint = ttk.Label(self, name="hint")
        self.hint.grid(row=0, column=0, columnspan=4, sticky="w", pady=4)
        self.buttons = []
        for i, label in enumerate(("原版", "效果")):
            button = ttk.Button(self, text=label, width=6,
                                command=lambda n=i, s=label: self.play(n, s))
            button.grid(row=1, column=i, padx=(0, 4))
            self.buttons.append(button)
        self.stop = ttk.Button(self, text="停止", width=6, command=player.stop)
        self.stop.grid(row=1, column=2)
        self.status = ttk.Label(self, name="status", width=28)
        self.status.grid(row=1, column=3, padx=8, sticky="w")
        ttk.Label(self, text="本地教学示例，最终作品的听感可能不同。").grid(
            row=2, column=0, columnspan=4, sticky="w", pady=4)
        self.bind("<Destroy>", self.destroyed)

    def select(self, concept):
        self.player.stop()
        self.example = EXAMPLES.get(concept)
        self.hint.configure(text=self.example.hint if self.example else "此关键词暂无独立试听。")
        for button in self.buttons:
            button.state(["!disabled" if self.example else "disabled"])
        self.report("", False)

    def report(self, text, active):
        self.status.configure(text=text)
        self.stop.state(["!disabled" if active else "disabled"])

    def play(self, index, label):
        if self.example:
            clip = self.example.effect if index else self.example.original
            self.player.play(clip, label, self.report)

    def destroyed(self, event):
        # Children have already been destroyed. Do not send them a final status.
        if self.player.notify == self.report:
            self.player.notify = None
            self.player.stop()
