"""Read a MAESTRO MIDI archive without extracting or executing any files."""
import csv
import hashlib
import io
import json
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from zipfile import ZipFile

import mido

PREFIX = "maestro-v3.0.0/"


def load(path):
    global archive
    archive = ZipFile(path)


def performance(meta):
    filename = meta["midi_filename"]
    raw = archive.read(PREFIX + filename)
    mid = mido.MidiFile(file=io.BytesIO(raw))
    ppq = mid.ticks_per_beat
    if mid.type == 2 or ppq <= 0:
        raise ValueError(filename)
    notes, meter, tempo = [], set(), set()
    quality = defaultdict(int)
    for track in mid.tracks:
        tick = 0
        active = defaultdict(deque)
        for msg in track:
            tick += msg.time
            if msg.type == "time_signature":
                meter.add((tick, msg.numerator, msg.denominator))
            if msg.type == "set_tempo":
                tempo.add((tick, msg.tempo))
            if msg.type not in ("note_on", "note_off"):
                continue
            key = (msg.channel, msg.note)
            if msg.type == "note_on" and msg.velocity > 0:
                if active[key]:
                    quality['overlap'] += 1
                active[key].append((tick, msg.velocity))
            elif active[key]:
                onset, velocity = active[key].popleft()
                if tick > onset:
                    notes.append((onset / ppq, (tick - onset) / ppq, msg.note, velocity))
                else:
                    quality['zero_length'] += 1
            else:
                quality['unmatched_off'] += 1
        for queue in active.values():
            if queue:
                quality['unmatched_on'] += len(queue)
    notes.sort(key=lambda n: (n[0], n[2], n[1], n[3]))
    meta = dict(source='maestro', id=filename, composer=meta["canonical_composer"],
                title=meta["canonical_title"], split=meta["split"],
                file_sha256=hashlib.sha256(raw).hexdigest(), ppq=ppq, meter_ticks=sorted(meter),
                tempo_us_per_qn_ticks=sorted(tempo), quality=dict(quality),
                timing="performance_clock", velocity_observed=True)
    return json.dumps(dict(meta, notes=notes), separators=(',', ':'))


def extract(path, target, jobs):
    with ZipFile(path) as z:
        rows = list(csv.DictReader(z.read(PREFIX + "maestro-v3.0.0.csv").decode('utf-8').splitlines()))
    if len(rows) != 1276:
        raise ValueError("Unexpected MAESTRO metadata table size")
    tmp = target.with_suffix(".tmp")
    with tmp.open('w', encoding='utf-8', newline='\n') as f, \
            ProcessPoolExecutor(max_workers=jobs, initializer=load, initargs=(path,)) as executor:
        for i, row in enumerate(executor.map(performance, rows, chunksize=3), 1):
            print(row, file=f)
            if i % 200 == 0:
                print("Read", i, "performances", flush=True)
    tmp.replace(target)
