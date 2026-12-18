"""Cache each mix and cut A/B windows on sample boundaries, including held notes."""

import hashlib
import json
import wave
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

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

    def _render(self, score, bpm, mute, rack):
        with TemporaryDirectory(dir=self.directory) as folder:
            path = Path(folder) / "mix.wav"
            plugin_host.render(path, score, bpm, mute, 0, rack)
            return PCM.load(path)

    def request(self, score, bpm, mute, rack):
        # Scores and plugin racks are copy-on-write. Mute flags are edited in place.
        mute = tuple(mute)
        payload = json.dumps([score, bpm, mute, rack], sort_keys=True).encode()
        key = hashlib.sha256(payload).digest()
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
