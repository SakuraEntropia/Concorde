"""Auxiliary MAESTRO v3.0.0 continuation examples for noncommercial research.

Google LLC, CC BY-NC-SA 4.0, https://magenta.tensorflow.org/datasets/maestro
The source's 120 BPM is a performance clock. Each tick is 1/24 second, with
no inference about bars or meter. Preserve observed velocities and quantize
onsets and releases independently. Never retrigger notes held into a window.
"""
from bisect import bisect_left
import hashlib
import json
from pathlib import Path


PIECES_SHA256 = "41a3f03b55449826295937c5c676590d5459cfefe0526adf4bc753579c0c784b"
LIMIT = 8


def _pack(data):
    return json.dumps(data, separators=(",", ":"), allow_nan=False)


def _candidate(notes, starts, split_index, cut, half):
    left, right = cut - half, cut + half
    lo = bisect_left(starts, left)
    hi = bisect_left(starts, right)
    if not (5 <= split_index - lo <= 24 and 5 <= hi - split_index <= 24):
        return
    events, active, held = [], [], {}
    for start, pitch, end, velocity in sorted(notes[lo:hi]):
        if not (36 <= pitch <= 84 and 1 <= velocity <= 127):
            return
        active = [x for x in active if x > start]
        if len(active) >= 8 or held.get(pitch, -1) > start:
            return
        active.append(end)
        held[pitch] = end
        events.append([0, start - left, pitch, min(right, end) - start, velocity])
    prefix = events[:split_index - lo]
    suffix = events[split_index - lo:]
    for line in (prefix, suffix):
        if len({n[2] for n in line}) < 3 or line[-1][1] - line[0][1] < half // 3:
            return
    if suffix[0][1] > half + 12 or prefix[-1][1] < half - 18:
        return
    return prefix, suffix


def _windows(row):
    """Pick at most one non-overlapping example per eighth of the performance."""
    if row["source"] != "maestro" or row["split"] not in ("train", "validation"):
        return
    if (row["timing"] != "performance_clock" or not row["velocity_observed"]
            or row["tempo_us_per_qn_ticks"] != [[0, 500000]] or row["excluded"]):
        raise ValueError("unexpected MAESTRO clock or quality flags")
    notes, starts, cuts = [], [], []
    release = 0
    for onset, duration, pitch, velocity in row["notes"]:
        start = round(12 * onset)
        end = max(start + 1, round(12 * (onset + duration)))
        # The prompt ends at a release determined by its own notes. Never
        # expose a target attack or its timing to set the write boundary.
        if notes and release <= start:
            cuts.append((release, len(notes)))
        release = max(end, release)
        notes.append((start, pitch, end, velocity))
        starts.append(start)
    if not notes:
        return
    origin, span = starts[0], release - starts[0]
    bins = min(LIMIT, span // 48)
    for slot in range(bins):
        left = origin + span * slot // bins
        right = origin + span * (slot + 1) // bins
        center = (left + right) // 2
        eligible = cuts[bisect_left(cuts, (left+24,)):bisect_left(cuts, (right-23,))]
        for cut, index in sorted(eligible, key=lambda pair: abs(pair[0] - center)):
            for half in (48, 36, 24, 72):
                if cut - half < left or cut + half > right:
                    continue
                pair = _candidate(notes, starts, index, cut, half)
                if pair:
                    break
            else:
                continue
            prefix, suffix = pair
            prompt = {"task": "continue", "bpm": 120, "ticks": half*2, "from": half,
                      "write": [0], "notes": prefix}
            uid = f"maestro/{row['file_sha256']}/{cut-half}+{half*2}"
            yield dict(source="maestro", id=uid, family=row["family"], split=row["split"],
                       task="continue", prompt=_pack(prompt),
                       answer=_pack({"op": "add", "notes": suffix}))
            break


def rows(root=Path("../extra")):
    """Read the verified split from the local extra corpus. Never parse test notes."""
    path = root / "pieces.jsonl"
    with path.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != PIECES_SHA256:
            raise ValueError("unexpected pieces.jsonl SHA-256")
    with path.open(encoding="utf-8") as src:
        for line in src:
            header, _, payload = line.partition(',"notes":')
            row = json.loads(header + "}")
            if row["source"] == "maestro" and row["split"] in ("train", "validation"):
                row["notes"] = json.loads(payload.rstrip()[:-1])
                yield from _windows(row)
