"""Make compact, auditable first-draft examples. Run from the repository root."""
import ast
import csv
import hashlib
import io
import json
import tarfile
import zipfile
from collections import Counter, defaultdict, deque
from pathlib import Path
import mido
import motif
import tanner

LOCAL = Path(".concorde-local")
EXTRA = Path("../extra")
V1 = LOCAL / "Symbolic-Music-Dataset-V1.0/data"
DATA = LOCAL / "score-data"
COUNTS = Counter()


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pack(x):
    return json.dumps(x, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def fingerprint(x):
    return hashlib.sha256(pack(x).encode()).hexdigest()


def read_midi(blob):
    midi = mido.MidiFile(file=io.BytesIO(blob))
    if midi.ticks_per_beat <= 0 or midi.type == 2:
        raise ValueError("clock")
    notes = []
    for track in midi.tracks:
        active = defaultdict(deque)
        t = 0
        for ev in track:
            t += ev.time
            if ev.type not in ("note_on", "note_off"):
                continue
            q = active[ev.channel, ev.note]
            if ev.type == "note_on" and ev.velocity:
                q.append((t, ev.velocity))
            elif q:
                start, vel = q.popleft()
                scale = 12 / midi.ticks_per_beat
                notes.append((round(start * scale), ev.note, round(t * scale), vel))
            else:
                raise ValueError("unpaired")
        if any(active.values()):
            raise ValueError("unpaired")
    return sorted(notes)


def clean(events, ticks):
    # Quantize endpoints, retain attacks, and end retriggered notes at the next attack.
    by_key = {}
    out = []
    for role, at, pitch, end, velocity in sorted(events, key=lambda n: (n[1], n[0], n[2], -n[4])):
        if at < 0 or at >= ticks or not 1 <= velocity <= 127:
            continue
        if not 36 <= pitch <= 84:
            return None
        prev = by_key.get((role, pitch))
        if prev is not None:
            if prev[1] == at:
                COUNTS["unison_merged"] += 1
                continue
            prev[3] = min(prev[3], at - prev[1])
        item = [role, at, pitch, max(1, min(end, ticks) - at), velocity]
        by_key[role, pitch] = item
        out.append(item)
    return out


def make(source, uid, family, split, task, bpm, ticks, start, write, context, target, style=None):
    obj = dict(task=task, bpm=bpm, ticks=ticks, **{"from": start}, write=write, notes=context)
    if style:
        obj["style"] = style
    return dict(source=source, id=uid, family=family, split=split, task=task,
                prompt=pack(obj), answer=pack(dict(op="add", notes=target)))


def role_of(m):
    role, inst = m["track_role"], m["inst"]
    if role == "bass":
        return 1
    if role == "main_melody":
        return 3
    if "guitar" in inst or inst.startswith("harp"):
        return 5
    if inst.startswith(("acoustic_piano", "celesta", "vibraphone", "orgel", "bell")):
        return 0
    return 4


def commu():
    with tarfile.open(EXTRA / "ComMU.tar") as outer:
        table = list(csv.DictReader(io.TextIOWrapper(outer.extractfile("dataset/commu_meta.csv"),
                                                   encoding="utf-8-sig")))
        blob = outer.extractfile("dataset/commu_midi.tar").read()
    selected = [m for m in table if m["genre"] == "cinematic" and m["time_signature"] == "4/4"]
    COUNTS["commu_cinematic"] = sum(m["genre"] == "cinematic" for m in table)
    COUNTS["commu_44"] = len(selected)
    # No work ID in ComMU. Hold entire progressions out, even at other tempi.
    # Never move a published validation example into the training set.
    eligible = {m["chord_progressions"] for m in selected if m["split_data"] == "val"}
    holdout = {k for k in eligible if int(fingerprint(k), 16) % 5 == 0}
    with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
        for m in selected:
            name, key, bpm = m["id"], m["chord_progressions"], int(m["bpm"])
            split = "validation" if key in holdout else "train"
            if m["split_data"] != {"train": "train", "validation": "val"}[split]:
                COUNTS["quarantine_progression"] += 1
                continue
            if not 50 <= bpm <= 190:
                COUNTS["commu_tempo"] += 1
                continue
            path = "commu_midi/" + m["split_data"] + "/raw/" + name + ".mid"
            try:
                notes = read_midi(archive.extractfile(path).read())
            except ValueError:
                COUNTS["commu_bad_midi"] += 1
                continue
            role = role_of(m)
            harmony = ast.literal_eval(key)[0]
            bars = int(m["num_measures"])
            if len(harmony) < bars * 8:
                COUNTS["commu_short_harmony"] += 1
                continue
            for bar in range(0, bars - 1, 4):
                size = 4 if bars - bar >= 4 else 2
                raw = [x for x in notes if bar * 48 <= x[0] < (bar+size)*48]
                width = 2 if len(raw) > 50 else size
                for i in range(bar, bar + size, width):
                    start, ticks = i * 48, width * 48
                    events = clean([(role, a-start, p, e-start, v) for a, p, e, v in raw
                                    if start <= a < start+ticks], ticks)
                    if not events or not 3 <= len(events) <= 54:
                        COUNTS["commu_range_or_density"] += 1
                        continue
                    uid = f"{name}/{i}"
                    boundary = ticks // 2 if int(fingerprint(uid), 16) % 2 else 0
                    prefix = [x for x in events if x[1] < boundary]
                    target = [x for x in events if x[1] >= boundary]
                    if (len(target) < 2 or not prefix or
                            any(n[1]+n[3] > boundary for n in prefix)):
                        prefix, target, boundary = [], events, 0
                    # 8 chord labels per 4/4 bar. Compress repetitions to change times.
                    chords = harmony[i*8:(i+width)*8]
                    changes = ",".join(f"{j*6}:{ch}" for j,ch in enumerate(chords)
                                       if j == 0 or ch != chords[j-1])
                    style = "|".join(["cinematic", m["track_role"], m["inst"].split("-")[0],
                                      m["audio_key"], changes])
                    yield make("commu", uid, "commu/"+fingerprint(key), split, "score",
                               bpm, ticks, boundary, [role], prefix, target, style)


def v1():
    roles = {"melody_to_keys": ([3], [0]), "band_infill": ([0, 5], [1, 2]),
             "drum_groove": ([], [2]), "drum_fill": ([], [2])}
    with open(V1 / "catalog.csv", encoding="utf-8-sig") as f:
        catalog = {m["id"]: m for m in csv.DictReader(f)}
    works = defaultdict(set)
    for m in catalog.values():
        works[m["sha"]].add(m["split"])
        works[m["source"], m["name"]].add(m["split"])
    for split in ("train", "validation"):
        for kind in ("clips4", "fills"):
            with open(V1 / split / (kind+".jsonl"), encoding="utf8") as f:
                for line in f:
                    r = json.loads(line)
                    m = catalog[r["song"]]
                    if (r["split"] != split or m["split"] != split or len(works[m["sha"]]) != 1
                            or len(works[m["source"], m["name"]]) != 1):
                        COUNTS["v1_family"] += 1
                        continue
                    bpm = round(r["tempo"][0][1])
                    if not 50 <= bpm <= 190:
                        COUNTS["v1_tempo"] += 1
                        continue
                    read, write = roles[r["task"]]
                    if not all(r["mask"][k] for k in write):
                        continue
                    length = round(r["units"] * 3)
                    ticks = 96 if kind == "clips4" else length
                    for begin in range(0, length, ticks):
                        ev = [(k, round(a*3)-begin, p, round((a+d)*3)-begin, v)
                              for k,a,p,d,v,_,tie in r["events"] if not tie & 1 and k in read+write]
                        events = clean(ev, ticks)
                        if not events or len(events) > 55:
                            COUNTS["v1_range_or_density"] += 1
                            continue
                        ctx = [x for x in events if x[0] in read]
                        ans = [x for x in events if x[0] in write]
                        if ((read and not ctx) or len(ans)<2 or set(write)!={n[0] for n in ans}):
                            continue
                        yield make(m["source"], r["id"]+f"/{begin}", m["source"]+"/"+r["song"],
                                   split, r["task"], bpm, ticks, 0, write, ctx, ans, r["style"])


def signature(row):
    # Include rhythm and spans, ignore dynamics and global transposition.
    if row["source"] == "original":
        return row["family"], row["prompt"]
    notes = json.loads(row["answer"])["notes"]
    root = notes[0][2]
    sig = [(a-notes[0][1], p-root if k!=2 else p, d, k==2) for k,a,p,d,v in notes]
    return fingerprint(sig), fingerprint([sig, row["prompt"]])


def main():
    DATA.mkdir(exist_ok=True, parents=True)
    v1zip = Path("datasets/symbolic-music-dataset-v1")
    files = {z.name:sha(z) for z in sorted(v1zip.glob("*.zip"))}
    for name, h in files.items():
        if f"{h}  {name}" not in (v1zip/"README.md").read_text(encoding="utf8"):
            raise ValueError(name)
        with zipfile.ZipFile(v1zip/name) as archive:
            for path in archive.namelist():
                if path.endswith((".jsonl", ".csv")) and "/data/" in path and "/test/" not in path:
                    local = LOCAL / path
                    if not local.exists():
                        archive.extract(path, LOCAL)
                    if sha(local) != hashlib.sha256(archive.read(path)).hexdigest():
                        raise ValueError(path)
    files["ComMU.tar"] = sha(EXTRA / "ComMU.tar")
    if files["ComMU.tar"] != "9e6d5675402e401cb6c0413e232f55f04e1bf3d6ef53a218b3f8acb99c210f56":
        raise ValueError("unexpected ComMU archive")
    files["tanner"] = {p.name:sha(p) for p in sorted((EXTRA/"tanner/midi").rglob("*.mid"))}
    rows = list(commu()) + list(tanner.rows(EXTRA/"tanner")) + list(v1()) + list(motif.rows())
    seen, owners = set(), defaultdict(set)
    signed = [(row, *signature(row)) for row in rows]
    for row, key, _ in signed:
        owners[key].add(row["split"])
    groups = {}
    manifest = {"files":files, "counts":{}, "partitions":{}, "audit":COUNTS}
    for split in ("train", "validation"):
        path = DATA / (split+".jsonl")
        counts = Counter()
        with open(path, "w", encoding="utf8", newline="\n") as out:
            for row, key, pair in signed:
                if row["split"] != split:
                    continue
                if len(owners[key])>1 or pair in seen:
                    COUNTS["quarantine_collision_or_duplicate"] += 1
                    continue
                seen.add(pair)
                if groups.setdefault(row["family"],split) != split:
                    raise ValueError("family contamination")
                counts[row["source"]] += 1
                out.write(pack(row)+"\n")
        manifest["counts"][split] = counts
        manifest["partitions"][split] = sha(path)
        assert counts["commu"] and counts["tanner"]
    (DATA / "manifest.json").write_text(json.dumps(manifest, indent=2),encoding="utf8")
    print(manifest["counts"], COUNTS)


if __name__ == "__main__":
    main()
