"""Additional POZAlabs ComMU cinematic examples, CC BY-NC-SA 4.0.

From the repository root, after prepare.py. Keep 3/4 and 6/8 in the
model-only split with a visible meter control. For 4/4, use only attacks
outside the first pass's supervised bars. No transposition or stretching.
"""
import ast
import csv
import io
import json
from pathlib import Path
import tarfile

BAR = {"4/4": 48, "3/4": 36, "6/8": 36}
ORIGINAL = Path(".concorde-local/score-data")


def _previous(rows):
    covered = {}
    for row in rows:
        if row["source"] != "commu":
            continue
        name, bar = row["id"].split("/")
        prompt = json.loads(row["prompt"])
        first, stop = prompt["from"], prompt["ticks"]
        if first % 48 or stop % 48:
            raise ValueError("unexpected first-pass ComMU window")
        covered.setdefault(name, set()).update(
            range(int(bar) + first // 48, int(bar) + stop // 48))
    return covered


def _partition(m, holdout):
    if m["chord_progressions"] in holdout:
        if m["split_data"] == "val" and m["time_signature"] != "4/4":
            return "validation"
    elif m["split_data"] == "train":
        return "train"
    return None


def _style(m, harmony, first, stop):
    # ComMU has one label per eighth note for all three meters.
    chords = harmony[first // 6:stop // 6]
    changes = ",".join(f"{j*6}:{ch}" for j, ch in enumerate(chords)
                       if not j or ch != chords[j-1])
    labels = ["cinematic", m["track_role"], m["inst"].split("-")[0], m["audio_key"]]
    if m["time_signature"] != "4/4":
        labels.append("meter=" + m["time_signature"])
    return "|".join(labels + [changes])


def _clips(notes, step, count, covered):
    """Schedule non-overlapping targets; the preceding bar may be context."""
    bars = [[] for _ in range(count)]
    crossed = set()
    for start, pitch, end, velocity in notes:
        if 0 <= start < count * step:
            bars[start // step].append((start, pitch, end, velocity))
            crossed.update(range(start // step + 1, (end - 1) // step + 1))
    index = 0
    while index < count:
        if index in covered or index in crossed:
            index += 1
            continue
        # Short targets recover playable portions of previously rejected
        # out-of-register or dense phrases. Never delete individual pitches.
        prefix = []
        if index and index - 1 not in crossed:
            prior = bars[index-1]
            if prior and all(36 <= n[1] <= 84 for n in prior):
                prefix = prior
        size = 0
        target = []
        for bar in range(index, min(index + (2 if step == 48 else 4), count)):
            if bar in covered or not all(36 <= n[1] <= 84 for n in bars[bar]):
                break
            if len(target) + len(bars[bar]) > 48:
                break
            target.extend(bars[bar])
            size += 1
        if len(target) >= 3:
            if len(prefix) + len(target) > 48 or size >= 4:
                prefix = []
            first = (index - bool(prefix)) * step
            yield first, index * step, (index + size) * step, prefix + target
        index += max(1, size)


def rows():
    # Match the original preparer's exact note grid, role mapping and hashing.
    import prepare

    meta = json.loads((ORIGINAL/"manifest.json").read_text(encoding="utf8"))
    archive_path = prepare.EXTRA / "ComMU.tar"
    if prepare.sha(archive_path) != meta["files"]["ComMU.tar"]:
        raise ValueError("ComMU archive differs from first pass")
    if prepare.sha(ORIGINAL/"train.jsonl") != meta["partitions"]["train"]:
        raise ValueError("first-pass training split changed")
    with (ORIGINAL/"train.jsonl").open(encoding="utf8") as f:
        previous = _previous(map(json.loads, f))
    with tarfile.open(archive_path) as outer:
        with io.TextIOWrapper(outer.extractfile("dataset/commu_meta.csv"),
                              encoding="utf-8-sig") as f:
            selected = [m for m in csv.DictReader(f)
                        if m["genre"] == "cinematic" and m["time_signature"] in BAR]
        blob = outer.extractfile("dataset/commu_midi.tar").read()
    holdout = {m["chord_progressions"] for m in selected
               if m["split_data"] == "val" and int(prepare.fingerprint(m["chord_progressions"]),16)%5 == 0}
    # Visit previously unrepresented sources first when downstream deduplication
    # encounters multiple arrangements of a phrase.
    selected.sort(key=lambda m: m["id"] in previous)
    with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
        for m in selected:
            split = _partition(m, holdout)
            name, key, bpm = m["id"], m["chord_progressions"], int(m["bpm"])
            if not split or not 50 <= bpm <= 190:
                continue
            step = BAR[m["time_signature"]]
            harmony = ast.literal_eval(key)[0]
            count = min(int(m["num_measures"]), len(harmony) * 6 // step)
            covered = previous.get(name, set())
            if all(bar in covered for bar in range(count)):
                continue
            path = "commu_midi/" + m["split_data"] + "/raw/" + name + ".mid"
            try:
                notes = prepare.read_midi(archive.extractfile(path).read())
            except ValueError:
                continue
            role = prepare.role_of(m)
            family = "commu/" + prepare.fingerprint(key)
            for first, start, stop, raw in _clips(notes, step, count, covered):
                events = prepare.clean([(role, a-first, p, e-first, v) for a,p,e,v in raw],
                                       stop-first)
                boundary = start-first
                ctx = [x for x in events if x[1] < boundary]
                answer = [x for x in events if x[1] >= boundary]
                if len(answer) < 3:
                    continue
                uid = f"more-{name}/{start//step}-{(stop-start)//step}"
                yield prepare.make("commu_more", uid, family, split, "score", bpm, stop-first,
                                   boundary, [role], ctx, answer, _style(m, harmony, first, stop))
