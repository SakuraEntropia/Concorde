"""Cache each mix and cut A/B windows on sample boundaries, including held notes."""

import hashlib
import json
import multiprocessing
import wave
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import audio
import plugin_host


@dataclass(frozen=True)
class PCM:
    channels: int
    rate: int
    data: bytes

    @classmethod
    def load(cls, path):
        with wave.open(str(path), "rb") as src:
            if src.getsampwidth() != 2 or src.getnchannels() not in (1, 2):
                raise ValueError("Unsupported preview format")
            return cls(
                src.getnchannels(), src.getframerate(), src.readframes(src.getnframes())
            )

    def write(self, dest, bpm, segments, timeline=None):
        """Seek in the rendered PCM, not in the MIDI. Keep tails across a seek."""
        stride = 2 * self.channels
        # A shorter take is silent on the shared timeline after its last bar.
        limit = len(self.data) if timeline is None else round(timeline * 60 * self.rate / bpm) * stride
        with wave.open(str(dest), "wb") as out:
            out.setparams((self.channels, 2, self.rate, 0, "NONE", ""))
            for a, b in segments:
                start = round(a * 60 * self.rate / bpm) * stride
                end = round(b * 60 * self.rate / bpm) * stride
                if not (0 <= start <= end <= limit):
                    raise ValueError("Invalid playback range")
                out.writeframesraw(memoryview(self.data)[start:end])
                if end > len(self.data):
                    out.writeframesraw(bytes(end - max(start, len(self.data))))


class RenderCache:
    """Owned by the Tk thread. The single render worker never touches the UI."""

    def __init__(self, pool, directory, capacity=4, *, background=False):
        self.pool = pool
        self.directory = directory
        self.capacity = capacity
        self.jobs = OrderedDict()
        self.background = background
        self.worker = None

    def shutdown(self):
        # The owning render queue must have drained before closing its worker.
        if self.worker is not None:
            self.worker.shutdown(wait=True, cancel_futures=True)
            self.worker = None

    def _render(self, score, bpm, mute, rack):
        with TemporaryDirectory(dir=self.directory) as folder:
            path = Path(folder) / "mix.wav"
            # When numpy is absent the second take can otherwise keep Tk busy
            # for the entire first excerpt. Keep plugin routing on the host.
            if self.background and audio.np is None and not plugin_host.active(rack or {}, mute):
                try:
                    if self.worker is None:
                        self.worker = ProcessPoolExecutor(
                            1, mp_context=multiprocessing.get_context("spawn")
                        )
                    self.worker.submit(plugin_host.render, path, score, bpm, mute, 0, {}).result()
                    return PCM.load(path)
                except (BrokenProcessPool, OSError):
                    self.background = False
            plugin_host.render(path, score, bpm, mute, 0, rack)
            return PCM.load(path)

    @staticmethod
    def key(score, bpm, mute, rack):
        payload = json.dumps([score, bpm, mute, rack], sort_keys=True).encode()
        return hashlib.sha256(payload).digest()

    def warm_set(self, scores, bpm, mute, rack, *, settings=None):
        """Prefetch in listening order, allowing distinct A and candidate tempos/racks."""
        budget = 96 * 1024 * 1024
        selected = {}
        for label, score in scores.items():
            tempo, instruments = (settings or {}).get(label, (bpm, rack))
            stereo = plugin_host.active(instruments or {}, mute) or score.get("mix")
            rate = max(44100, audio.RATE) * 4 if stereo else audio.RATE * 2
            budget -= round(score["lengthQN"] * 60 / tempo * rate)
            if len(selected) == self.capacity or (selected and budget < 0):
                break
            selected[label] = (score, tempo, mute, instruments)
        wanted = {self.key(*args) for args in selected.values()}
        for key in list(self.jobs):
            if key not in wanted:
                self.jobs.pop(key).cancel()
        return {label: self.request(*args) for label, args in selected.items()}

    def request(self, score, bpm, mute, rack):
        # Freeze cache misses so a later edit cannot change the mix under this key.
        mute = tuple(mute)
        key = self.key(score, bpm, mute, rack)
        job = self.jobs.pop(key, None)
        if job is None or job.cancelled() or (job.done() and job.exception()):
            job = self.pool.submit(self._render, deepcopy(score), bpm, mute, deepcopy(rack))
        self.jobs[key] = job
        while len(self.jobs) > self.capacity:
            self.jobs.popitem(last=False)[1].cancel()
        return job

    def clear(self):
        for job in self.jobs.values():
            job.cancel()
        self.jobs.clear()
