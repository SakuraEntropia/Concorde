"""Audition a four-bar v3 variation on the ten-track Freedoom DM22 holdout.

From the repository root: python ml/midi/orchestra_demo.py --out ../dm22-v3
The resulting MIDI files contain the complete piece, including the conductor.
"""
import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
import io
import json
from pathlib import Path
import sys
import threading

import mido
import orchestral as orch
from prepare import pack, sha

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT.parent / "extra/freedoom/musics/d_dm22.mid"
SOURCE_SHA = "97eb31c8259e7fa43d70b257e8b506e351556f0b1a1e96fb791739e0820b3000"
CREDIT = 'Freedoom 0.13.0 DM22, "Red Foot" by Kevin "Velvetic" Martins and Simone Alauk'
DRUMS, GUITAR = 1, 5
BARS = range(25, 29)
BAR = 4 * orch.PPQ


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


@dataclass(frozen=True)
class Note:
    track: int
    attack: int
    release: int
    at: int
    length: int
    pitch: int
    velocity: int


def indexed_notes(midi, track):
    """Remember individual message IDs, preserving original order and note-off style."""
    pending = defaultdict(deque)
    clock = 0
    notes = []
    for index, msg in enumerate(midi.tracks[track]):
        clock += msg.time
        if msg.type not in ("note_on", "note_off"):
            continue
        key = (msg.channel, msg.note)
        if msg.type == "note_on" and msg.velocity:
            pending[key].append((clock, index, msg.velocity))
        else:
            require(pending[key], "unmatched release")
            at, attack, velocity = pending[key].popleft()
            notes.append(Note(track, attack, index, at, clock - at, msg.note, velocity))
    require(not any(pending.values()), "missing note-off")
    return sorted(notes, key=lambda n: (n.at, n.track, n.pitch))


def slot(note, role, start):
    dt = note.at - start
    if note.track == DRUMS:
        # Only shape the open hats. No drum can change instrument or onset.
        if note.pitch != 46:
            return
        pitches = [note.pitch]
        velocities = [77, 83, 89, 95] if dt < 1440 else [88, 95, 101]
    else:
        # Keep the quarter-note pulse and the last landing exactly as recorded.
        if dt % orch.PPQ == 0 or note.at + note.length == BARS[-1] * BAR:
            return
        # Neighbours of the original Eb–F–Gb figure. Only a pickup may depart
        # from its anchor. On two pickups ask specifically for a passing tone.
        pitches = [note.pitch]
        if dt % orch.PPQ == 360:
            passing = start // BAR + 1 in (25, 27) and dt == 1320
            pitches = [
                p
                for p in (61, 63, 65, 66, 68)
                if abs(p - note.pitch) <= 2 and (not passing or p != note.pitch)
            ]
        velocities = [84, 89, 95, 99] if dt % 240 else [89, 95, 100, 104]
    return [role, dt, pitches, note.length, velocities]


def plan(midi):
    require(midi.type == 1 and midi.ticks_per_beat == 480, "expected type 1, 480 PPQ")
    parsed = orch.read(midi)
    require(parsed and len(parsed[1]) == 10, "expected ten sounding physical tracks")
    tempo, parts = parsed
    require(tempo == {0: 90}, "unexpected DM22 tempo map")
    physical = list(parts)
    tags = [[i, line[0][4]] for i, line in parts.items()]
    require(
        all(len({n[4] for n in line}) == 1 for line in parts.values()),
        "program changed",
    )
    require(
        tags[physical.index(DRUMS)][1] == 128 and tags[physical.index(GUITAR)][1] == 28,
        "incorrect target instruments",
    )
    target_notes = indexed_notes(midi, DRUMS) + indexed_notes(midi, GUITAR)
    guitar = [n for n in target_notes if n.track == GUITAR]
    require(
        all(a.at + a.length <= b.at for a, b in zip(guitar, guitar[1:])),
        "expected monophonic guitar",
    )
    jobs, bindings = [], []
    for bar in BARS:
        start = (bar - 1) * BAR
        stop = start + BAR
        visible = []
        for role, (index, line) in enumerate(parts.items()):
            segment = [n for n in line if start <= n[0] < stop]
            require(segment, "expected all ten instruments in the selection")
            if index not in (DRUMS, GUITAR):
                visible.append(orch.excerpt(segment, role, start, stop))
        # Sparse context from every protected track, distributed throughout the bar.
        context = [
            line[i]
            for line in visible
            for i in sorted({0, len(line) // 2, len(line) - 1})
        ]
        scoped = []
        for n in target_notes:
            if start <= n.at < n.at + n.length <= stop:
                s = slot(n, physical.index(n.track), start)
                if s:
                    scoped.append((s, n))
        scoped.sort(key=lambda pair: (pair[0][1], pair[0][0], pair[1].pitch))
        require(0 < len(scoped) <= 32, "invalid slot count")
        q = dict(
            task="score",
            bpm=tempo[0],
            ppq=orch.PPQ,
            ticks=BAR,
            **{"from": 0},
            write=sorted({s[0] for s, _ in scoped}),
            tracks=tags,
            notes=sorted(context, key=orch.order),
        )
        jobs.append(dict(prompt=pack(q), slots=[s for s, _ in scoped]))
        bindings.append([n for _, n in scoped])
    return jobs, bindings


def decisions(reply, expected, jobs, bindings):
    require(
        isinstance(reply, dict) and reply.get("sha256") == expected,
        "incorrect v3 adapter",
    )
    generated = reply.get("generated")
    require(
        isinstance(generated, list) and len(generated) == len(jobs) == len(bindings),
        "missing window",
    )
    proposals = {}
    for text, job, indices in zip(generated, jobs, bindings):
        require(isinstance(text, str), "missing model response")
        answer = json.loads(text)
        require(
            isinstance(answer, dict)
            and set(answer) == {"op", "notes"}
            and answer["op"] == "add",
            "unexpected model operation",
        )
        notes = answer["notes"]
        require(
            isinstance(notes, list) and len(notes) == len(indices) == len(job["slots"]),
            "missing note",
        )
        for row, s, note in zip(notes, job["slots"], indices):
            require(
                isinstance(row, list)
                and len(row) == 5
                and all(isinstance(x, int) and not isinstance(x, bool) for x in row),
                "invalid note",
            )
            role, at, p, d, v = row
            require(
                [role, at, d] == [s[0], s[1], s[3]] and p in s[2] and v in s[4],
                "model exceeded its pitch, velocity or time permission",
            )
            require(note not in proposals, "duplicate note")
            proposals[note] = (p, v)
    return proposals


def verify(before, after, changes):
    """Audit *all* MIDI messages after writing and re-reading the new file."""
    require(
        before.type == after.type
        and before.ticks_per_beat == after.ticks_per_beat == orch.PPQ
        and len(before.tracks) == len(after.tracks),
        "MIDI header changed",
    )
    permitted = {}
    for n, (p, v) in changes.items():
        require(
            n.track in (DRUMS, GUITAR) and (n.track != DRUMS or p == n.pitch),
            "protected instrument",
        )
        permitted[n.track, n.attack] = dict(note=p, velocity=v)
        permitted[n.track, n.release] = dict(note=p)
    checked = 0
    for index, (src, dst) in enumerate(zip(before.tracks, after.tracks)):
        require(len(src) == len(dst), "MIDI message count changed")
        for i, (a, b) in enumerate(zip(src, dst)):
            diff = permitted.pop((index, i), None)
            require(
                (a.copy(**diff) if diff else a) == b,
                f"unexpected change at track {index} event {i}",
            )
            checked += 1
    require(not permitted, "missing MIDI message")
    for track in (DRUMS, GUITAR):
        src, dst = indexed_notes(before, track), indexed_notes(after, track)
        require(len(src) == len(dst), "unmatched notes")
        for a, b in zip(src, dst):
            require(
                (a.attack, a.release, a.at, a.length)
                == (b.attack, b.release, b.at, b.length),
                "timing changed",
            )
    return checked


def run(out):
    sys.path.insert(0, str(ROOT / "apps/desktop"))
    try:
        import local_midi
    finally:
        sys.path.pop(0)
    require(sha(SOURCE) == SOURCE_SHA, "expected Freedoom 0.13.0 DM22")
    notice = (ROOT / "ml/models/concorde-midi-v2/notices/Freedoom-BSD.txt").read_text(
        "utf8"
    )
    out.mkdir(exist_ok=True, parents=True)
    original, changed, report = (
        out / name for name in ("dm22-original.mid", "dm22-v3.mid", "verification.json")
    )
    require(
        not any(p.exists() for p in (original, changed, report)),
        "choose a fresh output directory",
    )
    data = SOURCE.read_bytes()
    before = mido.MidiFile(file=io.BytesIO(data))
    jobs, bindings = plan(before)
    expected = local_midi.checksum(local_midi.MODELS["v3"])
    client = local_midi.Client("v3")
    try:
        reply = client.call({"jobs": jobs}, cancel=threading.Event())
    finally:
        client.close()
    changes = decisions(reply, expected, jobs, bindings)
    midi = mido.MidiFile(file=io.BytesIO(data))
    diff = []
    for n, (p, v) in changes.items():
        track = midi.tracks[n.track]
        track[n.attack].note = track[n.release].note = p
        track[n.attack].velocity = v
        if (p, v) != (n.pitch, n.velocity):
            diff.append(
                dict(
                    track=n.track,
                    attack_event=n.attack,
                    release_event=n.release,
                    at=n.at,
                    duration=n.length,
                    before=[n.pitch, n.velocity],
                    after=[p, v],
                )
            )
    require(diff, "the model returned the original without edits")
    buffer = io.BytesIO()
    midi.save(file=buffer)
    buffer.seek(0)
    checked = verify(before, mido.MidiFile(file=buffer), changes)
    original.write_bytes(data)
    changed.write_bytes(buffer.getvalue())
    summary = dict(
        source=CREDIT,
        model=local_midi.MODELS["v3"],
        adapter_sha256=expected,
        original_sha256=sha(original),
        modified_sha256=sha(changed),
        ppq=orch.PPQ,
        bars_inclusive=[BARS[0], BARS[-1]],
        sounding_tracks=10,
        protected_tracks=[
            i for i in range(len(before.tracks)) if i not in (DRUMS, GUITAR)
        ],
        permitted_attacks=len(changes),
        verified_messages=checked,
        unchanged_timing=True,
        changed_attacks=len(diff),
        track_changes=Counter(d["track"] for d in diff),
        pitch_changes=sum(d["before"][0] != d["after"][0] for d in diff),
        velocity_changes=sum(d["before"][1] != d["after"][1] for d in diff),
    )
    details = dict(
        summary,
        source_notice=notice,
        constraints="Open hats: velocity only. Clean guitar: weak-beat dynamics and "
        "neighbouring notes. Require a different pickup at tick 1320 of bars 25 and 27.",
        changes=diff,
    )
    report.write_text(
        json.dumps(details, indent=2, ensure_ascii=False), encoding="utf8"
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().out), indent=2))
