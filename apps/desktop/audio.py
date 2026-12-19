"""Local PCM audition and multitrack SMF export. No sample bank required."""

import array, functools, math, random, struct, subprocess, sys, wave
from session import ROLES
from performance import PPQ, played, pedal_events

try:
    import numpy as np
except ImportError:
    np = None
RATE = 22050
PROGRAMS = (0, 71, 48, 33, 25, None)


@functools.lru_cache(maxsize=256)
def tone(pitch, frames, voice):
    w = 2 * math.pi * 440 * 2 ** ((pitch - 69) / 12) / RATE
    sin, exp = math.sin, math.exp
    if voice == 5:
        noise = random.Random(pitch)

        def drum(i):
            t = i / RATE
            if pitch == 36:
                return 11400 * exp(-15 * t) * sin(320 * t + 20 * (1 - exp(-42 * t)))
            if pitch in (41, 43, 45):
                return 7800 * exp(-19 * t) * sin(i * w)
            hiss = noise.uniform(-1, 1)
            if pitch == 38:
                return (6100 * hiss + 3300 * sin(1150 * t)) * exp(-23 * t)
            return 4200 * hiss * exp(-(9 if pitch == 49 else 50) * t)

        return array.array(
            "h", (int(drum(i) * min(1, (frames - i) / 80)) for i in range(frames))
        )
    gain, attack, decay, harmonic, level = (
        (6500, 95, 3, 2, 0.32),
        (3800, 600, 1.6, 3, 0.22),
        (2350, 1700, 0.48, 2, 0.13),
        (6200, 150, 1.8, 2, 0.34),
        (4500, 40, 9, 3, 0.28),
    )[voice]
    if np is not None:
        i = np.arange(frames, dtype=float)
        signal = (
            gain
            * (np.sin(i * w) + level * np.sin(i * w * harmonic))
            * np.minimum(1, np.minimum(i / attack, (frames - i) / 450))
            * np.exp(-decay * i / RATE)
        )
        return array.array("h", signal.astype("=i2").tobytes())
    return array.array(
        "h",
        (
            int(
                gain
                * (sin(i * w) + level * sin(i * w * harmonic))
                * min(1, i / attack, (frames - i) / 450)
                * exp(-decay * i / RATE)
            )
            for i in range(frames)
        ),
    )


def context_window(span, length):
    a, b = span
    if not 0 <= a < b <= length:
        raise ValueError("invalid selection")
    return max(0, int(a // 4) * 4 - 4), min(length, math.ceil(b / 4) * 4 + 4)


def render(path, doc, bpm, mute, start=0, end=None):
    def frame(beat):
        return round(beat * 60 * RATE / bpm)

    offset = frame(start)
    end = doc["lengthQN"] if end is None else end
    if not 0 <= start < end <= doc["lengthQN"]:
        raise ValueError("invalid render window")
    count = frame(end) - offset
    mix = (
        np.zeros(count, dtype=np.int32)
        if np is not None
        else array.array("i", [0]) * count
    )
    # The optional native host adds signal analysis and room processing.
    # Source-only installations still render gain and panning in stereo.
    stereo = bool(doc.get("mix"))
    if stereo:
        import mixing

        channels = (mix, mix.copy() if np is not None else mix[:])
    for i, r in enumerate(ROLES):
        if r not in doc or mute[i]:
            continue
        if stereo:
            gains = mixing.balance(doc["mix"].get(r, [0, 0, 0]))
            mix = (
                np.zeros(count, dtype=np.int32)
                if np is not None
                else array.array("i", [0]) * count
            )
        for _, at, d, p, v, _ in played(doc, r, internal=True):
            if at + d <= start or at >= end:
                continue
            pos = frame(at) - offset
            samples = tone(p, frame(at + d) - frame(at), i)
            lo, hi = max(0, -pos), min(len(samples), count - pos)
            if hi <= lo:
                continue
            if np is not None:
                mix[pos + lo : pos + hi] += (
                    np.frombuffer(samples, dtype="=i2")[lo:hi].astype(np.int32)
                    * v
                    // 100
                )
            else:
                for j in range(lo, hi):
                    mix[pos + j] += samples[j] * v // 100
        if stereo:
            for ch, gain in zip(channels, gains):
                if np is not None:
                    ch += (mix * gain).astype(np.int32)
                else:
                    for idx, s in enumerate(mix):
                        ch[idx] += int(s * gain)
    if stereo:
        mix = (
            np.stack(channels, axis=1).ravel()
            if np is not None
            else array.array("i", (s for frame in zip(*channels) for s in frame))
        )
    if np is not None:
        peak = max(int(np.max(np.abs(mix))), 30000)
        data = array.array(
            "h", (mix.astype(np.int64) * 30000 // peak).astype("=i2").tobytes()
        )
    else:
        peak = max(max(mix, default=0), -min(mix, default=0), 30000)
        data = array.array("h", (s * 30000 // peak for s in mix))
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(str(path), "wb") as f:
        f.setparams((2 if stereo else 1, 2, RATE, 0, "NONE", ""))
        f.writeframes(data.tobytes())


def vlq(num):
    if num < 0:
        raise ValueError("Unordered MIDI")
    b = [num & 127]
    while num >= 128:
        num >>= 7
        b.insert(0, 128 | (num & 127))
    return bytes(b)


def midi(path, doc, bpm, rack=None):
    import orchestra

    def chunk(tag, data):
        return tag + struct.pack(">I", len(data)) + data

    roles = [r for r in ROLES if r in doc]
    total = doc["lengthQN"] * PPQ
    buf = chunk(b"MThd", struct.pack(">HHH", 1, 1 + len(roles), PPQ))
    tempo = bytearray([0, 255, 81, 3]) + round(60_000_000 / bpm).to_bytes(3, "big")
    last = 0
    for part in doc.get("sections", []):
        tick = part["startQN"] * PPQ
        name = part["name"].encode("utf8")
        tempo.extend(vlq(tick - last) + bytes([255, 6]) + vlq(len(name)) + name)
        last = tick
    buf += chunk(b"MTrk", tempo + vlq(total - last) + bytes([255, 47, 0]))
    for i, r in enumerate(roles):
        program = orchestra.selected(rack or {}, r)
        ch = 9 if program == 128 or (program is None and r == "drums") else i
        body = bytearray([0, 255, 3, len(r)]) + r.encode()
        pc = PROGRAMS[i] if program is None else (48 if program == 128 else program)
        if pc is not None:
            body.extend([0, 192 + ch, pc])
        events = [
            (round(t * PPQ), 176 + ch, 64, value) for t, value in pedal_events(doc, r)
        ]
        for _, at, d, p, v, _ in played(doc, r):
            start = round(at * PPQ)
            stop = min(total, max(start + 1, round((at + d) * PPQ)))
            events.append((start, 144 + ch, p, v))
            events.append((stop, 128 + ch, p, 0))
        last = 0
        # Release before retrigger. Merge overlapping unisons until the last release.
        held = {}
        for tick, cmd, p, v in sorted(events):
            if cmd != 176 + ch:
                held[p] = held.get(p, 0) + (1 if v else -1)
                if held[p] != int(bool(v)):
                    continue
            body.extend(vlq(tick - last))
            body.extend([cmd, p, v])
            last = tick
        buf += chunk(b"MTrk", body + vlq(total - last) + b"\xff\x2f\0")
    path.write_bytes(buf)


class Output:
    player = None

    def stop(self):
        if sys.platform == "win32":
            import winsound

            winsound.PlaySound(None, 0)
        elif self.player:
            if self.player.poll() is None:
                self.player.terminate()
                try:
                    self.player.wait(timeout=0.3)
                except subprocess.TimeoutExpired:
                    self.player.kill()
                    self.player.wait()
            self.player = None

    def start(self, path, loop):
        self.stop()
        if sys.platform == "win32":
            import winsound

            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME
                | winsound.SND_ASYNC
                | winsound.SND_NODEFAULT
                | (winsound.SND_LOOP if loop else 0),
            )
        else:
            self.player = subprocess.Popen(["/usr/bin/afplay", str(path)])
