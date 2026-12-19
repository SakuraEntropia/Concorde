"""Download pinned sources, verify bytes, normalize notes and quarantine split conflicts."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import tarfile
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path("../extra")

SOURCES = {
    'maestro': {
        'archive': 'maestro.zip',
        'url': 'https://storage.googleapis.com/magentadata/datasets/maestro/v3.0.0/maestro-v3.0.0-midi.zip',
        'about': 'https://magenta.tensorflow.org/datasets/maestro',
        'use': 'Google LLC, MAESTRO v3.0.0 MIDI, CC BY-NC-SA 4.0',
        'sha256': '70470ee253295c8d2c71e6d9d4a815189e35c89624b76d22fce5a019d5dde12c',
    },
    'jsb': {
        'archive': 'jsb_chorales.tgz',
        'url': 'https://raw.githubusercontent.com/ageron/handson-ml2/7b7e23e7267356f8355580877eff98c43cda1bd0/datasets/jsb_chorales/jsb_chorales.tgz',
        'about': 'https://github.com/ageron/handson-ml2/tree/7b7e23e7267356f8355580877eff98c43cda1bd0/datasets/jsb_chorales',
        'use': 'Bach compositions identified as public domain by publisher. CSV host Apache-2.0. See README for scope.',
        'sha256': '594e5e25a3ff8af64687c378628970c6435fddd3093d96df2fa8ca9505ce30fe',
    },
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


SIZES = {"maestro": 58416533, "jsb": 117661}
RECORDS = {
    "pieces.jsonl": "41a3f03b55449826295937c5c676590d5459cfefe0526adf4bc753579c0c784b",
    "manifest.json": "04818dd4f46fd85094f89babd0da294e85ef4277e945c3f7f90da206ca458ef3",
    "LICENSE-MAESTRO.txt": "7d41f85a2d305eff78241dd95a41262ee0c62ccc5e7627fa220abe91265587ae",
}


def file_hash(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing or unsafe file: {path}")
    if path.name == "manifest.json":
        # Permit CRLF and JSON key reordering without changing the metadata.
        obj = json.loads(path.read_text(encoding="utf-8"))
        return digest(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())
    with path.open('rb') as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check(path, expected):
    if file_hash(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")


def publish(staged, dest):
    # Both operations fail rather than clobbering a concurrently created file.
    if os.name == "nt":
        staged.rename(dest)
    else:
        os.link(staged, dest)


def ensure(root, name, offline):
    src = SOURCES[name]
    path = root / src["archive"]
    if not offline and not path.exists() and not path.is_symlink():
        with tempfile.TemporaryDirectory(dir=root) as stage:
            tmp = Path(stage) / path.name
            with urlopen(src["url"], timeout=120) as response, tmp.open("xb") as dst:
                while chunk := response.read(1024 * 1024):
                    if dst.tell() + len(chunk) > SIZES[name]:
                        raise ValueError(f"Oversized download: {name}")
                    dst.write(chunk)
            check(tmp, src["sha256"])
            publish(tmp, path)
    check(path, src["sha256"])
    return path


def jsb_rows(path):
    with tarfile.open(path) as t:
        files = sorted((x for x in t if x.isfile() and x.name.endswith(".csv")), key=lambda x: x.name)
        if len(files) != 382:
            raise ValueError("Unexpected chorus count")
        for member in files:
            data = t.extractfile(member).read()
            csv_rows = csv.reader(io.StringIO(data.decode("utf-8")))
            if next(csv_rows) != ["note0", "note1", "note2", "note3"]:
                raise ValueError("Unexpected JSB schema")
            matrix = [list(map(int, row)) for row in csv_rows]
            if not all(len(row) == 4 and all(0 <= p <= 127 for p in row) for row in matrix):
                raise ValueError("Invalid piano roll")
            notes = []
            for voice in zip(*matrix):
                prev, start = 0, 0
                for i, pitch in enumerate((*voice, 0)):
                    if pitch != prev:
                        if prev:
                            notes.append((start / 4, (i - start) / 4, prev, 80))
                        prev, start = pitch, i
            notes.sort(key=lambda n: (n[0], n[2], n[1], n[3]))
            split, filename = member.name.split('/')
            yield dict(source='jsb', split='validation' if split == 'valid' else split,
                       id=filename[:-4], file_sha256=digest(data),
                       velocity_observed=False, timing="sixteenth_grid_meter_unknown",
                       notes=notes), [row[0] for row in matrix if row[0]]


def melody(pitches):
    it = iter(pitches)
    previous = next(it)
    for pitch in it:
        if pitch != previous:
            yield pitch - previous + 127
        previous = pitch


def signatures(pitches, jsb=False):
    # Use actual ordered pitches, invariant to a global transposition. Remove low-information scales.
    offsets = bytes(melody(pitches))
    size = 6 if jsb else 13
    mask = 0 if jsb else 7
    from zlib import crc32
    result = set()
    for j in range(len(offsets) - size + 1):
        span = offsets[j:j + size]
        if crc32(span) & mask == 0 and len(set(span)) >= (3 if jsb else 5):
            result.add(span)
    return result


def normalize(title):
    basic = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode().lower()
    return re.sub(r"[^a-z0-9]", "", basic)


def title_key(row):
    composer = row['composer'].split(' / ')[0]
    title = row['title'].lower()
    # Group entire numbered works, including related movements and different performers.
    for match in (r'\bbwv\.?\s*(\d+)', r'\bhob\.?\s*xvi\s*:\s*(\d+)', r'\bk[v]?\.?\s*(\d+)',
                  r'\bd\.?\s*(\d{3})', r'\bop\.?\s*(\d+)'):
        number = re.search(match, title)
        if number:
            return (composer, match, number[1])
    return (composer, normalize(title))


class Families:
    def __init__(self):
        self.parents = {}
        self.keys = {}
        self.samples = defaultdict(list)
        self.lengths = {}
        self.links = Counter()

    def find(self, id_):
        if self.parents[id_] != id_:
            self.parents[id_] = self.find(self.parents[id_])
        return self.parents[id_]

    def join(self, a, b, reason):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.parents[max(a, b)] = min(a, b)
            self.links[reason] += 1

    def register(self, row, pitches, is_jsb):
        id_ = row["id"]
        if id_ in self.parents:
            raise ValueError("Duplicate source id")
        self.parents[id_] = id_
        if not is_jsb:
            for key in (title_key(row), (row['composer'], normalize(row['title']))):
                self.join(id_, self.keys.setdefault(key, id_), 'catalogue')
        for key in (row['file_sha256'], row['note_sha256']):
            self.join(id_, self.keys.setdefault(key, id_), 'identical')
        sigs = signatures(pitches, is_jsb)
        self.lengths[id_] = len(sigs)
        counts = Counter()
        for s in sigs:
            hits = self.samples[s]
            if len(hits) < 30:
                counts.update(hits)
                hits.append(id_)
        for other, n in counts.items():
            shorter = min(len(sigs), self.lengths[other])
            threshold = max(5, 0.38 * shorter) if is_jsb else max(7, 0.025 * shorter)
            if n >= threshold:
                self.join(id_, other, 'interval_overlap')


def build(stage, maestro_zip, jsb_tgz, jobs):
    # The offline verifier only needs the standard library.
    if __package__:
        from .read_performance import extract
    else:
        from read_performance import extract
    cache = stage / "maestro.jsonl"
    extract(maestro_zip, cache, jobs)
    with ZipFile(maestro_zip) as z:
        (stage / 'LICENSE-MAESTRO.txt').write_bytes(z.read("maestro-v3.0.0/LICENSE"))
    families = Families()
    records = {}
    jsb_data = {}

    def ingest(row, melody_line=None):
        notes = row.pop("notes")
        if not notes or not all(0 <= onset and duration > 0 and 0 <= key <= 127 and 1 <= velocity <= 127
                                for onset, duration, key, velocity in notes):
            raise ValueError("Invalid note")
        row["events"] = len(notes)
        row["note_sha256"] = digest(json.dumps(notes, separators=(',', ':')).encode())
        families.register(row, melody_line if melody_line is not None else (n[2] for n in notes),
                          melody_line is not None)
        records[row['id']] = row

    for row, soprano in jsb_rows(jsb_tgz):
        jsb_data[row['id']] = row["notes"]
        ingest(row, soprano)
    with cache.open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            ingest(json.loads(line))
            if i % 300 == 0:
                print("Indexed", i, "performances", flush=True)
    if len(records) != 1276 + 382:
        raise ValueError("Unexpected performance count")
    partitions = defaultdict(set)
    for id_, row in records.items():
        head = families.find(id_)
        row["family"] = row['source'] + '-' + digest(head.encode())[:20]
        partitions[row["family"]].add(row["split"])
    files_seen, accepted, notes_seen = set(), Counter(), Counter()
    quarantined = Counter()
    groups = set()
    staged = stage / "pieces.tmp"
    with staged.open("w", encoding='utf-8', newline='\n') as dst:
        with cache.open(encoding='utf-8') as f:
            for id_, row in records.items():
                if row["source"] == 'maestro':
                    line = next(f)
                    if not line.startswith('{"source":"maestro","id":' + json.dumps(id_) + ','):
                        raise ValueError("Source order mismatch")
                    payload = line.partition(',"notes":')[2]
                else:
                    payload = json.dumps(jsb_data[id_], separators=(',', ':')) + "}\n"
                if len(partitions[row['family']]) > 1:
                    reason = "split_collision"
                elif row['note_sha256'] in files_seen:
                    reason = "duplicate"
                elif any(row.get("quality", {}).values()):
                    reason = "ambiguous_midi"
                elif any((num, den) != (4, 4) for tick, num, den in row.get('meter_ticks', [])):
                    reason = "other_meter"
                else:
                    reason = None
                row["excluded"] = reason
                if reason:
                    quarantined[row['source'] + "/" + reason] += 1
                    continue
                files_seen.add(row['note_sha256'])
                key = row['source'] + '/' + row['split']
                accepted[key] += 1
                notes_seen[key] += row['events']
                groups.add(row['family'])
                dst.write(json.dumps(row, separators=(',', ':'))[:-1] + ',"notes":' + payload)
    report = dict(schema='concorde.extra/1', sources=SOURCES, included=dict(accepted),
                  excluded=dict(quarantined), notes=dict(notes_seen), groups=len(groups),
                  group_links=dict(families.links), pieces_sha256=file_hash(staged))
    manifest = dict(report, rows=list(records.values()))
    (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    staged.replace(stage / 'pieces.jsonl')
    print(json.dumps(report, indent=2))


def run(root, workers, verify=False, offline=False):
    if not verify:
        root.mkdir(exist_ok=True, parents=True)
    archives = {name: ensure(root, name, verify or offline) for name in SOURCES}
    missing = []
    for filename, expected in RECORDS.items():
        path = root / filename
        if verify or path.exists() or path.is_symlink():
            check(path, expected)
        else:
            missing.append(filename)
    if missing:
        with tempfile.TemporaryDirectory(dir=root) as temp:
            stage = Path(temp)
            build(stage, archives["maestro"], archives["jsb"], workers)
            for filename, expected in RECORDS.items():
                check(stage / filename, expected)
            for filename in missing:
                publish(stage / filename, root / filename)
    print("Verified 1,090 MAESTRO performances and 174 JSB rows.")
    print("MAESTRO train 849 / validation 114 / reserved test 127.")
    print("pieces.jsonl SHA-256", RECORDS["pieces.jsonl"])


if __name__ == "__main__":
    opts = argparse.ArgumentParser(description=__doc__)
    opts.add_argument("--workers", type=int, default=6)
    opts.add_argument("--output", type=Path, default=ROOT, help="Default ../extra from the repository root")
    opts.add_argument("--verify", action="store_true", help="Check local files only. Never write or download.")
    opts.add_argument("--offline", action="store_true", help="Build from existing archives. Never download.")
    args = opts.parse_args()
    if args.output == ROOT and not Path("ml/midi/performance_data/build.py").is_file():
        opts.error("run from the Concorde repository root, or specify --output")
    if args.workers < 1:
        opts.error("--workers must be positive")
    try:
        run(args.output, args.workers, args.verify, args.offline)
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Cannot prepare performance data: {exc}") from exc
