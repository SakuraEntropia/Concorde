"""Two-track PCM renderer and Standard MIDI File writer, with native OS playback."""

import array, functools, math, struct, subprocess, sys, wave
from session import NAMES

RATE = 22050


@functools.lru_cache(maxsize=96)
def tone(pitch, frames, voice):
    w = 2 * math.pi * 440 * 2 ** ((pitch - 69) / 12) / RATE
    return array.array(
        "h",
        (
            int(
                8300
                * (
                    math.sin(i * w)
                    + (0.18 if voice else 0.34) * math.sin(i * w * (3 if voice else 2))
                )
                * min(1, i / 120, (frames - i) / 350)
                * math.exp(-(3 if voice else 4) * i / RATE)
            )
            for i in range(frames)
        ),
    )


def render(path, doc, bpm, mute, start=0):
    frame = lambda beat: round(beat * 60 * RATE / bpm)
    data = array.array("h", [0]) * (frame(16) - frame(start))
    for i, r in enumerate(NAMES):
        if mute[i]:
            continue
        for _, at, d, p, v, _ in doc[r]:
            if at < start:
                continue
            pos = frame(at) - frame(start)
            for j, s in enumerate(tone(p, frame(at + d) - frame(at), i)):
                data[pos + j] += s * v // 100
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, RATE, 0, "NONE", ""))
        f.writeframes(data.tobytes())


def vlq(num):
    b = [num & 127]
    while num >= 128:
        num >>= 7
        b.insert(0, 128 | (num & 127))
    return bytes(b)


def midi(path, doc, bpm):
    def chunk(tag, data):
        return tag + struct.pack(">I", len(data)) + data

    buf = chunk(b"MThd", struct.pack(">HHH", 1, 3, 480))
    buf += chunk(
        b"MTrk",
        b"\0\xff\x51\x03"
        + round(60_000_000 / bpm).to_bytes(3, "big")
        + vlq(16 * 480)
        + b"\xff\x2f\0",
    )
    for i, r in enumerate(NAMES):
        body = bytes([0, 255, 3, len(r)]) + r.encode() + bytes([0, 192 + i, i * 10])
        last = 0
        for _, at, d, p, v, _ in doc[r]:
            body += (
                vlq(round(at * 480) - last)
                + bytes([144 + i, p, v])
                + vlq(round(d * 480))
                + bytes([128 + i, p, 0])
            )
            last = round((at + d) * 480)
        buf += chunk(b"MTrk", body + vlq(16 * 480 - last) + b"\xff\x2f\0")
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
