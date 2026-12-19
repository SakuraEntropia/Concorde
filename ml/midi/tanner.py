"""Two-bar score infilling from Tanner Helland's free music for games and film.

Music by Tanner Helland, https://github.com/tannerhelland/free-music, CC BY 4.0.
Changes: part grouping, score-grid quantization, windowing and role masking.
The source MIDI files and their LICENSE.md remain unmodified.
"""
from collections import Counter, defaultdict, deque
from itertools import combinations
import json
import random
from statistics import median

import mido


# Reviewed title allowlist. Exclude arrangements, remixes, the Christmas carol,
# mixed or non-4/4 scores, excessive BPM, pitch-bend writing and piano-only files.
# The style is a coarse score-level instrument palette, not a genre annotation.
CINEMATIC = {
    "Assault on Mist Castle", "Crossroads", "Destiny", "Faith", "Find You",
    "Halls of Despair", "Hidden Tears", "Home", "Lost Islands",
    "March of the Zargansk", "Nevermore", "Now or Never", "Remember",
    "Retribution", "The Journey (Kroc's Theme)",
}
ENSEMBLE = {
    "A Memory Away", "Clowns", "Daybreak", "Deeper", "Defiance",
    "Deserve to be Loved", "Familiar Roads", "Fate", "Purgatory's Mansion",
    "Reign of Anarchy", "Surreptitious", "Syntheticity", "Unknown", "Wild Waters",
}
VALIDATION = {"Home", "March of the Zargansk", "Wild Waters", "Deserve to be Loved"}
WINDOW = 96


def _role(channel, gm):
    if channel == 9:
        return 2
    if gm is None:
        return None
    if gm < 24:
        return 0  # keyboards and chromatic mallets
    if gm in range(24, 32) or gm in (45, 46, 104, 105, 106, 107):
        return 5  # guitars, pizzicato, harp, other plucked strings
    if gm in range(32, 40) or gm == 43:
        return 1
    if gm in range(56, 88):
        return 3  # winds, brass, synth lead
    if gm in range(40, 45) or gm in range(48, 55) or gm in range(88, 96):
        return 4  # sustained section, including choirs and pads
    return None  # e.g. pitched timpani and effects are not GM drum keys


def _score(path):
    midi = mido.MidiFile(path)
    ppq = midi.ticks_per_beat
    if midi.type != 1 or ppq <= 0:
        raise ValueError(path)
    absolute = 0
    tempos, programs = {}, {}
    active = defaultdict(deque)
    parts = defaultdict(list)
    meter = False
    for msg in midi.merged_track:
        absolute += msg.time
        if msg.type == "time_signature":
            if (msg.numerator, msg.denominator) != (4, 4):
                raise ValueError(f"meter: {path}")
            meter = True
        elif msg.type == "set_tempo":
            tempos[absolute] = round(mido.tempo2bpm(msg.tempo))
        elif msg.type == "program_change":
            programs[msg.channel] = msg.program
        elif msg.type == "note_on" and msg.velocity:
            role = _role(msg.channel, programs.get(msg.channel))
            active[msg.channel, msg.note].append((absolute, role, msg.velocity))
        elif msg.type in ("note_on", "note_off"):
            queue = active[msg.channel, msg.note]
            if queue:
                onset, role, velocity = queue.popleft()
                if role is not None and absolute > onset:
                    parts[role, msg.channel].append((onset, absolute, msg.note, velocity))
    if not meter or 0 not in tempos or any(not 50 <= bpm <= 190 for bpm in tempos.values()):
        raise ValueError(f"meter or tempo absent or out of range: {path}")
    return ppq, absolute, tempos, parts


def _window(role, events, offset, ppq):
    # Check the original clock *before* rounding. Never reattack a tie-in.
    end = offset + 8 * ppq
    grouped = {}
    for onset, release, pitch, velocity in events:
        if onset >= end or release <= offset:
            continue
        if onset < offset:
            if role != 2 and release > offset + ppq / 12:
                return []
            continue
        if not 36 <= pitch <= 84:
            return []
        start = round((onset - offset) * 12 / ppq)
        if start >= WINDOW:
            continue
        stop = min(WINDOW, max(start + 1, round((release - offset) * 12 / ppq)))
        prior_end, prior_vel = grouped.get((start, pitch), (0, 0))
        grouped[start, pitch] = max(stop, prior_end), max(velocity, prior_vel)
    notes = []
    following = {}
    for (start, pitch), (stop, vel) in sorted(grouped.items(), reverse=True):
        stop = min(stop, following.get(pitch, WINDOW))
        following[pitch] = start
        notes.append([role, start, pitch, stop - start, vel])
    return notes[::-1]


def _candidates(parts):
    for target, hidden in parts.items():
        if len({n[1] for n in hidden}) < 2:
            continue
        # Omit rhythm-only accompaniment prompts and trivial pitch doubling.
        for size in (1, 2):
            for roles in combinations(sorted(parts.keys() - {target}), size):
                visible = [n for role in roles for n in parts[role]]
                if roles == (2,) or len(visible) + len(hidden) > 58:
                    continue
                sounding = {(s, p % 12) for r, s, p, _, _ in visible if r != 2}
                if len(sounding) < 3:
                    continue
                if target != 2 and sum((n[1], n[2] % 12) in sounding for n in hidden) >= .8*len(hidden):
                    continue
                visible.sort(key=lambda n: (n[1], n[0], n[2]))
                yield target, visible, hidden


def _dump(obj):
    return json.dumps(obj, separators=(",", ":"))


def rows(root):
    """Yield at most 40 distinct windows per song, with a fixed work-level split."""
    seen = set()
    for title in sorted(CINEMATIC | ENSEMBLE):
        ppq, length, tempos, raw = _score(root / "midi" / (title + ".mid"))
        style = "cinematic" if title in CINEMATIC else "ensemble"
        family = "tanner/" + title
        split = "validation" if title in VALIDATION else "train"
        counts = Counter()
        # Shuffle bar offsets to cover the whole score even when capped.
        rng = random.Random(family)
        offsets = list(range(0, length - 8*ppq + 1, 4*ppq))
        rng.shuffle(offsets)
        for offset in offsets:
            bpm = tempos[max(t for t in tempos if t <= offset)]
            if any(offset < t < offset + 8*ppq and b != bpm for t, b in tempos.items()):
                continue
            # Use one complete channel per role. Do not merge unrelated
            # individual voices just because they map to the same GM family.
            parts = {}
            for (role, channel), events in sorted(raw.items()):
                notes = _window(role, events, offset, ppq)
                if len(notes) < 2 or len(notes) > 55:
                    continue
                if role == 1 and median(n[2] for n in notes) > 60:
                    continue
                if role not in parts or len(notes) > len(parts[role]):
                    parts[role] = notes
            options = list(_candidates(parts))
            rng.shuffle(options)
            # Balance requested roles within each song, favoring rich context.
            options.sort(key=lambda x: (counts[x[0]] + 4*(x[0] == 2),
                                        -len({n[0] for n in x[1]})))
            for target, visible, hidden in options:
                signature = _dump([target, visible, hidden])
                if signature in seen:
                    continue
                seen.add(signature)
                prompt = {"task": "score", "bpm": bpm, "ticks": WINDOW, "from": 0,
                          "write": [target], "notes": visible, "style": style}
                yield dict(source="tanner", id=f"{family}/bar{offset//(4*ppq)}-r{target}",
                           family=family, split=split, task="score", prompt=_dump(prompt),
                           answer=_dump({"op": "add", "notes": hidden}))
                counts[target] += 1
                break
            if sum(counts.values()) == 40:
                break
