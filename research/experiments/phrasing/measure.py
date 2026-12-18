"""python measure.py catalog.csv POP909_parent groove_parent.
Needs mido. Analyze training tracks only. No note sequences are exported.
"""

import csv, hashlib, sys
from pathlib import Path
from statistics import median
from collections import defaultdict, Counter
from itertools import pairwise
import mido, random


def notes(track):
    t = 0
    for m in track:
        t += m.time
        if m.type == "note_on" and m.velocity:
            yield t, m.note, m.velocity


def returns(mid, rng=None):
    line = next(t for t in mid.tracks if t.name == "MELODY")
    attacks = {}
    for t, p, _ in notes(line):
        attacks[t] = max(p, attacks.get(t, p))
    first = {}
    ppq = mid.ticks_per_beat
    events = sorted(attacks.items())
    if rng:
        shuffled = [p for t, p in events]
        rng.shuffle(shuffled)
        events = [(t, p) for (t, _), p in zip(events, shuffled)]
    eligible = repeated = varied = 0
    for i in range(len(events) - 5):
        times, pitches = zip(*events[i : i + 6])
        if len(set(pitches)) < 3 or times[-1] - times[0] > 8 * ppq:
            continue
        eligible += 1
        shape = tuple(p - pitches[0] for p in pitches)
        spacing = tuple(b - a for a, b in pairwise(times))
        start, ref = first.setdefault(shape, (times[-1], spacing))
        if times[0] <= start:
            continue
        repeated += 1
        varied += any(abs(x - y) >= ppq / 4 for x, y in zip(ref, spacing))
    return eligible, repeated, varied


def groove(mid):
    if any(
        (m.numerator, m.denominator) != (4, 4)
        for t in mid.tracks
        for m in t
        if m.type == "time_signature"
    ):
        return
    ppq = mid.ticks_per_beat
    bars = defaultdict(dict)
    for track in mid.tracks:
        for t, p, v in notes(track):
            key = "kick" if p in (35, 36) else "snare" if p in (37, 38, 40) else None
            if key is None:
                continue
            bar, step = divmod(round(4 * t / ppq), 16)
            k = (key, step)
            if k not in bars[bar] or v > bars[bar][k][0]:
                bars[bar][k] = (v, round((t / ppq - 4 * bar - step / 4) * 1000))
    pairs = []
    for bar, d in bars.items():
        e = bars.get(bar + 1, {})
        if len(d) < 3 or len({k[0] for k in d}) < 2 or set(d) != set(e):
            continue
        pairs.append(
            (
                median(abs(d[k][0] - e[k][0]) for k in d),
                median(abs(d[k][1] - e[k][1]) for k in d),
            )
        )
    return pairs


def analyze(catalog, pop, drums):
    sample = set(Path(__file__).with_name("sample.txt").read_text().splitlines())
    summary = Counter()
    diffs = []
    rates = []
    gen = random.Random(82)
    for row in csv.DictReader(open(catalog, encoding="utf-8-sig")):
        if row["id"] not in sample:
            continue
        if row["source"] not in ("POP909", "Groove"):
            continue
        base = pop if row["source"] == "POP909" else drums
        path = Path(base) / row["file"]
        if not path.is_file():
            raise FileNotFoundError(path)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha"]
        summary[row["source"] + " verified"] += 1
        if row["split"] != "train":
            continue
        mid = mido.MidiFile(path)
        if row["source"] == "POP909":
            valid, found, changed = returns(mid)
            null = [returns(mid, gen) for _ in range(5)]
            if valid and found:
                rates.append(
                    (
                        found / valid,
                        changed / found,
                        median(r / max(1, v) for v, r, c in null),
                    )
                )
            summary["POP train"] += 1
            summary["return"] += int(found > 0)
            summary["rhythm change"] += int(changed > 0)
        else:
            pairs = groove(mid)
            if pairs is None:
                continue
            summary["Groove train 4/4"] += 1
            if not pairs:
                continue
            summary["repeated skeleton"] += 1
            summary["adjacent pairs"] += len(pairs)
            diffs.append(tuple(median(x) for x in zip(*pairs)))
    print(dict(summary))
    print(
        "within melody median recurrence, modified rhythm among recurrences, shuffled recurrence",
        [round(median(xs), 4) for xs in zip(*rates)],
    )
    if diffs:
        print(
            "median per take (velocity, thousandths of QN)",
            [median(x) for x in zip(*diffs)],
        )


if __name__ == "__main__":
    analyze(*sys.argv[1:])
