"""Cache each mix and cut A/B windows on sample boundaries, including held notes."""

import hashlib
import json
import multiprocessing
import wave
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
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

    def write(self, dest, bpm, segments):
        """Seek in the rendered PCM, not in the MIDI. Keep tails across a seek."""
        stride = 2 * self.channels
        with wave.open(str(dest), "wb") as out:
            out.setparams((self.channels, 2, self.rate, 0, "NONE", ""))
            for a, b in segments:
                start = round(a * 60 * self.rate / bpm) * stride
                end = round(b * 60 * self.rate / bpm) * stride
                if not (0 <= start <= end <= len(self.data)):
                    raise ValueError("Invalid playback range")
                out.writeframesraw(memoryview(self.data)[start:end])


class RenderCache:
    """Owned by the Tk thread. The single render worker never touches the UI."""

    def __init__(self, pool, directory, capacity=4):
        self.pool = pool
        self.directory = directory
        self.capacity = capacity
        self.jobs = OrderedDict()
        self.worker = None

    def enable_worker(self):
        # CPU-heavy synthesis otherwise contends for the GIL on each Tk call.
        # The single outer queue still serializes renders and WAV export.
        if self.worker is None:
            self.worker = ProcessPoolExecutor(
                1, mp_context=multiprocessing.get_context("spawn")
            )

    def shutdown(self):
        if self.worker is not None:
            self.worker.shutdown(wait=True, cancel_futures=True)
            self.worker = None

    def _render(self, score, bpm, mute, rack):
        with TemporaryDirectory(dir=self.directory) as folder:
            path = Path(folder) / "mix.wav"
            if self.worker is not None and not plugin_host.active(rack or {}, mute):
                try:
                    self.worker.submit(audio.render, path, score, bpm, mute).result()
                except (BrokenProcessPool, OSError):
                    audio.render(path, score, bpm, mute)
            else:
                plugin_host.render(path, score, bpm, mute, 0, rack)
            return PCM.load(path)

    @staticmethod
    def key(score, bpm, mute, rack):
        payload = json.dumps([score, bpm, mute, rack], sort_keys=True).encode()
        return hashlib.sha256(payload).digest()

    def warm_set(self, scores, bpm, mute, rack):
        """Drop stale queued mixes before putting the audible take first."""
        # 16-bit mono synth or stereo host at 44.1 kHz. For long sessions
        # prefetch fewer takes to stay within the decoded PCM budget.
        rate = 44100 * 4 if plugin_host.active(rack or {}, mute) else audio.RATE * 2
        size = max(1, round(next(iter(scores.values()))["lengthQN"] * 60 / bpm * rate))
        limit = min(self.capacity, max(1, 96 * 1024 * 1024 // size))
        selected = list(scores.items())[:limit]
        wanted = {self.key(score, bpm, mute, rack) for _, score in selected}
        for key in list(self.jobs):
            if key not in wanted:
                self.jobs.pop(key).cancel()
        return {
            label: self.request(score, bpm, mute, rack) for label, score in selected
        }

    def request(self, score, bpm, mute, rack):
        # Scores and plugin racks are copy-on-write. Mute flags are edited in place.
        mute = tuple(mute)
        key = self.key(score, bpm, mute, rack)
        job = self.jobs.pop(key, None)
        if job is None or job.cancelled() or (job.done() and job.exception()):
            job = self.pool.submit(self._render, score, bpm, mute, rack)
        self.jobs[key] = job
        while len(self.jobs) > self.capacity:
            self.jobs.popitem(last=False)[1].cancel()
        return job

    def clear(self):
        for job in self.jobs.values():
            job.cancel()
        self.jobs.clear()
