"""python reading.py path/to/03-songs.zip. Read aggregate relationships, never export note sequences."""

import sys, zipfile, json, hashlib, statistics as st
from collections import Counter, defaultdict
from pathlib import Path


def source(path):
    if (
        hashlib.sha256(Path(path).read_bytes()).hexdigest()
        != "59dd11676638dff723092122ac5deaf2068a0786a33f10e9caafbc388bd74e8a"
    ):
        raise ValueError("Unexpected archive")
    with zipfile.ZipFile(path) as z:
        with z.open("Symbolic-Music-Dataset-V1.0/data/songs.jsonl") as f:
            for line in f:
                yield json.loads(line)


def windows(d):
    # Non-overlapping four-bar spans. Quantize note attacks, not durations.
    groups = defaultdict(lambda: defaultdict(list))
    for r, t, p, l, v, *_ in d["events"]:
        q = round(t * 4 / d["ppq"] - d.get("offset", 0))
        if q < 0 or q >= d.get("limit", 1e8):
            continue
        groups[q // 64][r].append((q % 64, p, v))
    return groups


def compare(d, role, others):
    first = {}
    for bar, tracks in sorted(windows(d).items()):
        if (bar + 1) * 64 > d.get("limit", d["endTick"] * 4 / d["ppq"]) + 0.5:
            continue

        def notes(t, r):
            return sorted((k, p) for k, p, v in t.get(r, []))

        sig = tuple(notes(tracks, role))
        if len(set(k for k, p in sig)) < 6 or len({p for k, p in sig}) < 3:
            continue
        if sig not in first:
            first[sig] = (bar, tracks)
            continue
        old, prev = first[sig]
        diff = [r for r in others if notes(prev, r) != notes(tracks, r)]
        yield old * 4 + 1, bar * 4 + 1, diff, prev, tracks


def analyze(path):
    hist = Counter()
    for d in source(path):
        src = d["source"]
        hist["records"] += 1
        hist["notes"] += len(d["events"])
        hist[src] += 1
        if d["split"] != "train" or d["flags"]:
            continue
        if src == "POP909":
            role, others = 3, [0, 4]
        elif src == "BabySlakh":
            role, others = 1, [0, 2, 5]
        elif d.get("signature") == "4-4":
            role, others = 2, []
        else:
            continue
        hist[src + " pool"] += 1
        matches = list(compare(d, role, others))
        if matches:
            hist[src + " recurring"] += 1
            if any(x[2] for x in matches):
                hist[src + " new background"] += 1
            if any(not x[2] for x in matches):
                hist[src + " same background"] += 1
            if src == "Groove":
                if any(sorted(a[2]) != sorted(b[2]) for _, _, _, a, b in matches):
                    hist["Groove different velocity"] += 1
        if d["id"] == "P067":

            def lead(bar):
                return [
                    (t - 4 * bar * d["ppq"], p, l, v)
                    for r, t, p, l, v, *_ in d["events"]
                    if r == 3
                    and 0 <= round(4 * t / d["ppq"] - d["offset"]) - 16 * bar < 64
                ]

            assert lead(4) == lead(12) and len(lead(4)) == 26
            for bar in (4, 12):
                for r, t, p, l, v, *_ in d["events"]:
                    at = (t / d["ppq"] - d["offset"] / 4) - 4 * bar
                    if 0 <= at < 16 and (r == 4 or (r == 3 and l / d["ppq"] > 2)):
                        print(
                            d["id"],
                            bar + 1,
                            "role",
                            r,
                            "relative QN",
                            round(at, 3),
                            "duration",
                            round(l / d["ppq"], 3),
                        )
        if d["id"] == "S007":
            g = windows(d)
            for r in (0, 1, 2, 5):
                a, b = (Counter((q, p) for q, p, v in g[i][r]) for i in (1, 6))
                print(
                    d["id"],
                    r,
                    sum(a.values()),
                    sum(b.values()),
                    "common",
                    sum((a & b).values()),
                    "drums added",
                    Counter(p for q, p in (b - a).elements()) if r == 2 else None,
                )
        if d["id"] == "G0529":
            g = windows(d)[0][2]
            a, b = ([((q % 16), p, v) for q, p, v in g if q // 16 == i] for i in (0, 1))
            assert Counter((q, p) for q, p, v in a) == Counter((q, p) for q, p, v in b)
            for bar in (a, b):
                print(d["id"], "hat velocities", [v for q, p, v in bar if p == 42])
    print(dict(hist))


if __name__ == "__main__":
    analyze(sys.argv[1])
