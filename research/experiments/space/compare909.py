"""python3 compare909.py path/to/POP909. Requires only Python 3.10+.
Counts unique BRIDGE attacks per quarter note during MELODY sound and internal rests.
MIDI key-down, no pedal. Input is the canonical NNN/NNN.mid only, IDs 001 through 239.
"""

import io, struct, sys, statistics, hashlib, csv
from collections import Counter
from pathlib import Path


def parse(path):
    f = io.BytesIO(path.read_bytes())

    def chunk(tag):
        assert f.read(4) == tag
        return f.read(int.from_bytes(f.read(4), "big"))

    fmt, n, ppq = struct.unpack(">HHH", chunk(b"MThd"))
    assert fmt in (0, 1) and 0 < ppq < 32768
    tracks = {}
    for i in range(n):
        stream = io.BytesIO(chunk(b"MTrk"))

        def b():
            return stream.read(1)[0]

        def vlq():
            x = 0
            for j in range(4):
                a = b()
                x = (x << 7) | (a & 127)
                if a < 128:
                    return x
            raise ValueError

        name = ""
        status = None
        t = 0
        active = Counter()
        starts = set()
        spans = []
        while stream.tell() < len(stream.getbuffer()):
            t += vlq()
            a = b()
            if a == 255:
                code = b()
                data = stream.read(vlq())
                if code == 3:
                    name = data.decode().strip()
                continue
            if a in (240, 247):
                stream.read(vlq())
                continue
            if a >= 128:
                status = a
                a = b()
            kind = status >> 4
            if kind in (12, 13):
                continue
            v = b()
            if kind not in (8, 9):
                continue
            key = status & 15, a
            if kind == 9 and v:
                if not active:
                    start = t
                starts.add(t)
                active[key] += 1
            else:
                assert active[key] > 0, (path, t, key)
                active[key] -= 1
                if not active[key]:
                    del active[key]
                if not active and t > start:
                    spans.append((start, t))
        assert not active
        if name:
            tracks[name] = (sorted(starts), spans)
    return ppq, tracks


def tally(path, threshold=4):
    ppq, tracks = parse(path)
    m = tracks["MELODY"][1]
    b = tracks["BRIDGE"][0]
    if not m:
        return None
    total = m[-1][1] - m[0][0]
    b = [t for t in b if m[0][0] <= t < m[-1][1]]
    i = 0
    counts = [0, 0, 0]
    lengths = [sum(y - x for x, y in m), 0, 0]
    for (_, e), (s, _) in zip(m, m[1:]):
        lengths[1 if s - e < threshold * ppq else 2] += s - e
    assert sum(lengths) == total
    for t in b:
        while t >= m[i][1]:
            i += 1
        k = 0 if t >= m[i][0] else (1 if m[i][0] - m[i - 1][1] < threshold * ppq else 2)
        counts[k] += 1
    return [
        path.stem,
        hashlib.sha256(path.read_bytes()).hexdigest(),
        *[t / ppq for t in lengths],
        *counts,
    ]


if __name__ == "__main__":
    threshold = float(sys.argv[2]) if len(sys.argv) > 2 else 4
    rows = [
        tally(p, threshold)
        for p in sorted(Path(sys.argv[1]).glob("[0-9][0-9][0-9]/*.mid"))
        if p.stem == p.parent.name and 1 <= int(p.stem) <= 239
    ]
    if not rows or not all(rows):
        raise ValueError("Check the root path, NNN/NNN.mid files and MELODY tracks.")
    with open(f"bridge909-{threshold:g}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "id",
                "sha256",
                "melodyQN",
                "shortGapQN",
                "longGapQN",
                "onMelody",
                "inShort",
                "inLong",
            ]
        )
        w.writerows(rows)
    if len(rows) != 239:
        print("WARNING: partial sample")
    print(len(rows), rows[0][0], rows[-1][0], len(set(x[1] for x in rows)))
    for i in range(3):
        time = sum(r[i + 2] for r in rows)
        n = sum(r[i + 5] for r in rows)
        print(i, n, time, n / time if time else None)
    for k in ([1], [2], [1, 2]):
        data = [
            (r[5] / r[2], sum(r[i + 5] for i in k) / sum(r[i + 2] for i in k))
            for r in rows
            if sum(r[i + 2] for i in k) > 0
        ]
        print(
            k,
            len(data),
            sum(b > a for a, b in data),
            sum(b == a for a, b in data),
            statistics.median(b - a for a, b in data) if data else None,
        )
