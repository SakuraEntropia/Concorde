"""Physical 10–19 track MIDI infilling. Run from repository root after fetch.py."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

import mido
import game
import tanner
from fetch import check_tanner
from prepare import EXTRA, LOCAL, pack, sha

OUT = LOCAL / "score-orchestra"
PPQ = 480


def sources():
    """Respect the previous work partitions and reviewed lists of original works."""
    game.verify()
    check_tanner(EXTRA / "tanner")
    for path in sorted((game.ROOT / "musics").glob("d_*.mid")):
        name = path.stem[2:]
        if (
            not re.fullmatch(r"e[1-4]m[1-9]|(?:dm|map)\d\d", name)
            or name in game.EXCLUDE
        ):
            continue
        hold = name == "dm22" or int(sha(path), 16) % 9 == 0
        yield "freedoom/" + name, hold, path.read_bytes()
    for title in sorted(tanner.CINEMATIC | tanner.ENSEMBLE):
        yield "tanner/" + title, title in tanner.VALIDATION, (
            EXTRA / "tanner/midi" / (title + ".mid")
        ).read_bytes()
    path = Path("datasets/symbolic-music-dataset-v1/01-core.zip")
    if sha(path) != "84ad9e23a0b24097a3c0cdf6b1ef3ac1c1c1c5def304ca0da10f452c0ebd8f38":
        raise ValueError("Unexpected BabySlakh archive")
    root = "Symbolic-Music-Dataset-V1.0/"
    with zipfile.ZipFile(path) as z:
        for row in csv.DictReader(
            io.StringIO(z.read(root + "data/catalog.csv").decode("utf-8-sig"))
        ):
            if row["source"] == "BabySlakh" and row["split"] in ("train", "validation"):
                yield "BabySlakh/" + row["id"], row["split"] == "validation", z.read(
                    root + "raw/babyslakh_16k/" + row["name"] + "/all_src.mid"
                )


def read(midi):
    """One physical track remains one model part, regardless of channels or programs."""
    sounding = [
        i
        for i, track in enumerate(midi.tracks)
        if any(m.type == "note_on" and m.velocity > 0 for m in track)
    ]
    if not 10 <= len(sounding) <= 19 or midi.type != 1 or midi.ticks_per_beat <= 0:
        return
    tempo = {0: 120}
    programs = defaultdict(int)
    pending = defaultdict(deque)
    events = {i: [] for i in sounding}
    sequence = []
    for i, track in enumerate(midi.tracks):
        absolute = 0
        for j, m in enumerate(track):
            absolute += m.time
            if m.type in ("program_change", "note_on", "note_off", "set_tempo"):
                sequence.append((absolute, i, j, m))
    for clock, i, _, m in sorted(sequence):
        tick = round(clock * PPQ / midi.ticks_per_beat)
        if m.type == "set_tempo":
            tempo[tick] = round(mido.tempo2bpm(m.tempo))
        elif m.type == "program_change":
            programs[m.channel] = m.program
        elif i in events:
            active = pending[i, m.channel, m.note]
            if m.type == "note_on" and m.velocity:
                active.append(
                    (tick, m.velocity, 128 if m.channel == 9 else programs[m.channel])
                )
            elif active:
                start, velocity, gm = active.popleft()
                events[i].append((start, m.note, max(start + 1, tick), velocity, gm))
    if any(not line for line in events.values()):
        return
    return tempo, {i: sorted(line) for i, line in events.items()}


def excerpt(events, role, start, stop):
    """No false attack for an incoming tie. Stop retriggers at the next attack."""
    kept = {}
    for at, p, end, v, gm in events:
        key = (at, p)
        prior = kept.get(key)
        if prior is None or v > prior[1]:
            kept[key] = min(end, stop), v
    ends = {}
    rows = []
    for (at, p), (end, v) in sorted(kept.items(), reverse=True):
        rows.append([role, at - start, p, min(end, ends.get(p, stop)) - at, v])
        ends[p] = at
    return rows[::-1]


def masks(parts):
    # Alternate individual instrument tasks with joint two-part completion.
    active = sorted(parts)
    for r in active:
        yield (r,)
    if len(active) >= 4:
        yield from zip(active[::2], active[1::2])


def order(note):
    return note[1], note[0], note[2]


def windows(family, split, tempo, events):
    tracks = list(events)
    lines = list(events.values())
    starts = [[e[0] for e in line] for line in lines]
    clocks = sorted(tempo)
    length = max(x[-1] for x in starts)
    for width in (4 * PPQ, 2 * PPQ, 8 * PPQ):
        for at in range(0, length + 1, width):
            stop = at + width
            bpm = tempo[clocks[bisect_right(clocks, at) - 1]]
            if any(at < t < stop and tempo[t] != bpm for t in clocks):
                continue
            parts, tags = {}, []
            for role, line in enumerate(lines):
                begin = bisect_left(starts[role], at)
                chunk = line[begin : bisect_left(starts[role], stop)]
                gm = (chunk[0] if chunk else line[max(0, begin - 1)])[4]
                tags.append([tracks[role], gm])
                if chunk and all(n[4] == gm for n in chunk):
                    parts[role] = excerpt(chunk, role, at, stop)
            if len(parts) < 3:
                continue
            for mask in masks(parts):
                target = [n for r in mask for n in parts[r]]
                if not 2 <= len(target) <= 22:
                    continue
                visible = [notes for role, notes in parts.items() if role not in mask]
                # Take a first attack from every sounding, unmasked part before
                # taking a second. Keep each original location and note length.
                context = []
                for i in range(max(map(len, visible))):
                    context.extend(line[i] for line in visible if i < len(line))
                    if len(context) >= 18:
                        break
                if len(context) < 3:
                    continue
                context = context[: min(18, 36 - len(target))]
                context.sort(key=order)
                target.sort(key=order)
                prompt = dict(
                    task="score",
                    bpm=bpm,
                    ppq=PPQ,
                    ticks=width,
                    **{"from": 0},
                    write=list(mask),
                    tracks=tags,
                    notes=context,
                )
                uid = f"orch/{family}/{at}+{width}/" + "-".join(map(str, mask))
                yield dict(
                    source="orchestra",
                    id=uid,
                    family=family,
                    work=family,
                    split=split,
                    task="score",
                    prompt=pack(prompt),
                    answer=pack(dict(op="add", notes=target)),
                )


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = {"validation": [], "train": []}
    works = {}
    seen = set()
    seen_prompts = set()
    held = set()
    for family, hold, blob in sorted(sources(), key=lambda item: not item[1]):
        digest = hashlib.sha256(blob).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        midi = mido.MidiFile(file=io.BytesIO(blob))
        result = read(midi)
        if not result:
            continue
        tempo, events = result
        split = "validation" if hold else "train"
        count = 0
        for row in windows(family, split, tempo, events):
            key = row["prompt"]
            if key in seen_prompts:
                continue
            target = json.loads(row["answer"])["notes"]
            signature = tuple(
                (x[1] - target[0][1], x[2] - target[0][2], x[3]) for x in target
            )
            if hold:
                held.add(signature)
            elif signature in held:
                continue
            seen_prompts.add(key)
            data[split].append(row)
            count += 1
        if not count:
            continue
        tracks = [
            [i, sorted({e[-1] for e in line}), len(line)] for i, line in events.items()
        ]
        works[family] = dict(
            split=split,
            sha256=digest,
            source_ppq=midi.ticks_per_beat,
            tracks=tracks,
            windows=count,
        )
        print(family, split, len(tracks), count, flush=True)
    manifest = dict(
        ppq=PPQ, weights={"orchestra": 100}, works=works, partitions={}, counts={}
    )
    for split, rows in data.items():
        if not rows:
            raise ValueError("empty partition")
        path = OUT / f"{split}.jsonl"
        with path.open("w", encoding="utf8", newline="\n") as f:
            for r in rows:
                f.write(pack(r) + "\n")
        manifest["partitions"][split] = sha(path)
        manifest["counts"][split] = {"orchestra": len(rows)}
        print(
            split,
            len(rows),
            Counter(len(w["tracks"]) for w in works.values() if w["split"] == split),
        )
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    print("ready", sha(OUT / "manifest.json"))


if __name__ == "__main__":
    main()
