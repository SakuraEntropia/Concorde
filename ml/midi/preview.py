"""Validate a model proposal against a trusted request and audition a copy.

Time is in twelfths of a quarter note. Only the caller supplies the path.
The model cannot set permissions, modify input notes or select plugin paths.
"""

import json
from pathlib import Path
import sys
import tempfile

TASKS = {
    # Visible roles, required output roles. Score has a single dynamic target.
    "melody_to_keys": ({3}, [0]),
    "band_infill": ({0, 5}, [1, 2]),
    "drum_groove": (set(), [2]),
    "drum_fill": (set(), [2]),
    "continue": ({0}, [0]),
    "score": (set(range(6)), None),
}
DEFAULT_PROGRAMS = (0, 33, None, 40, 48, 25)
# GM is zero-based. Synth timbres are approximations. ComMU's suffixes
# distinguish different performances of the same instrument.
PROGRAMS = {
    "acoustic_piano": 0, "electric_piano": 4, "celesta": 8, "glockenspiel": 9,
    "orgel": 10, "vibraphone": 11, "marimba": 12, "xylophone": 13, "bell": 14,
    "accordion": 21, "nylon_guitar": 24, "acoustic_guitar": 25,
    "electric_guitar_clean": 27, "electric_guitar_distortion": 30,
    "acoustic_bass": 32, "electric_bass": 33, "synth_bass": 38,
    "synth_bass_wobble": 39, "string_violin": 40, "string_viola": 41,
    "string_cello": 42, "string_double_bass": 43, "harp": 46, "timpani": 47,
    "string_ensemble": 48, "choir": 52, "synth_voice": 54, "trombone": 57,
    "tuba": 58, "horn": 60, "brass_ensemble": 61, "oboe": 68,
    "bassoon": 70, "clarinet": 71, "flute": 73, "synth_pad": 89,
    "synth_bell": 98, "synth_pluck": 45,
}


def _check(condition, why):
    if not condition:
        raise ValueError(why)


def _unique(pairs):
    result = dict(pairs)
    _check(len(result) == len(pairs), "duplicate JSON key")
    return result


def _object(text):
    _check(type(text) is str and len(text) <= 1_000_000, "invalid packet size")
    try:
        obj = json.loads(text, object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("excessive nesting") from exc
    _check(type(obj) is dict, "JSON object required")
    return obj


def _parse(prompt, answer):
    q, a = _object(prompt), _object(answer)
    fields = {"task", "bpm", "ticks", "from", "write", "notes"}
    _check(q.keys() - {"style"} == fields and type(q.get("style", "")) is str, "request fields")
    _check(a.keys() == {"op", "notes"} and a["op"] == "add", "only add is permitted")
    task, write, first, end = q["task"], q["write"], q["from"], q["ticks"]
    _check(type(task) is str and task in TASKS, "unknown task")
    visible, required = TASKS[task]
    _check(type(q["bpm"]) is int and 50 <= q["bpm"] <= 190, "tempo")
    _check(type(end) is int and 0 < end <= 256 * 12, "window length")
    _check(type(first) is int and 0 <= first < end, "write boundary")
    if task not in ("continue", "score"):
        _check(first == 0, "unexpected offset")
    _check(type(write) is list and all(type(r) is int and 0 <= r <= 5 for r in write),
           "write roles")
    _check(write == required if required is not None else len(write) == 1, "unauthorized roles")

    latest = {}
    for rows, generated in ((q["notes"], False), (a["notes"], True)):
        _check(type(rows) is list and len(rows) <= 6144, "note array")
        previous = ()
        for row in rows:
            _check(type(row) is list and len(row) == 5 and all(type(v) is int for v in row),
                   "five integer fields required")
            r, start, pitch, duration, velocity = row
            if generated:
                _check(r in write and start >= first, "outside write scope")
            else:
                _check(r in visible and (r not in write or start < first), "context leak")
            _check(0 <= start < start + duration <= end, "invalid time span")
            _check(36 <= pitch <= 84 and 1 <= velocity <= 127, "invalid MIDI value")
            order = (start, r, pitch)
            _check(previous < order, "noncanonical order or duplicate")
            previous = order
            _check(start >= latest.get((r, pitch), 0), "overlapping unison")
            latest[r, pitch] = start + duration
    _check({n[0] for n in a["notes"]} == set(write), "missing target role")
    return q, a["notes"]


def validate(prompt, answer):
    """Return only authorized new notes. Invalid JSON or music raises ValueError."""
    return _parse(prompt, answer)[1]


def _arrange(q, additions):
    # Allocate the desktop's single polyphonic melodic lane to the strings
    # when possible. Never drop notes or merge instruments to fit that lane.
    tracks = [[] for _ in range(6)]
    for origin, notes in (("src", q["notes"]), ("add", additions)):
        for i, (r, start, pitch, duration, velocity) in enumerate(notes):
            tracks[r].append([f"{origin}{i}", start / 12, duration / 12, pitch, velocity, 0])
    names = ["keys", "bass", "drums", "upper", "lower", "pluck"]
    poly = [r for r, notes in enumerate(tracks) if r != 2 and any(
        round((a[1] + a[2]) * 12) > round(b[1] * 12) for a, b in zip(notes, notes[1:]))]
    if len(poly) == 1:
        # A single polyphonic violin or harp line still needs the keys lane.
        lane = poly[0]
        names[0], names[lane] = names[lane], "keys"
    elif tracks[4] and not tracks[0]:
        names[0], names[4] = "lower", "keys"
    programs = list(DEFAULT_PROGRAMS)
    style = q.get("style", "").split("|")
    if q["task"] == "score" and len(style) >= 3:
        target = q["write"][0]
        if target != 2:
            inst = style[2].split("-", 1)[0]
            programs[target] = PROGRAMS.get(inst, programs[target])
    parts = dict(zip(names, tracks))
    mapping = {str(i): name for i, name in enumerate(names) if tracks[i]}
    return parts, {name: programs[i] for i, name in enumerate(names) if tracks[i]}, mapping


def _review(session, parts, ticks):
    # analyze accepts arbitrary scores, including score/continue tasks that
    # the V1-specific review command cannot retrieve by clip ID.
    instruments = {}
    for name, notes in parts.items():
        if notes:
            instruments[name] = {"voices": 8 if name in ("keys", "drums") else 1}
            if name != "drums":
                instruments[name]["range"] = [36, 84]
    policy = {"orchestration.capacity": "soft"}
    if set(instruments) - {"drums"}:
        policy["orchestration.range"] = "hard"
    result = session.compile_score({
        "lengthQN": ticks / 12, "parts": {r: parts[r] for r in instruments},
        "theory": {"enabled": ["orchestration"], "instruments": instruments, "policy": policy},
    }, mode="analyze")
    _check(result["verdict"] in ("pass", "advisory"), "compiler rejected preview")
    return result


def export_midi(prompt, answer, path, *, instruments=None):
    """Create a new .mid file and return a JSON-compatible verification report.

    This never applies edits to a project. Desktop polyphony limits may prevent
    reimport of a legal multitrack SMF. Report that explicitly for the caller.
    """
    q, additions = _parse(prompt, answer)
    _check(not any(part.startswith("meter=") and part!="meter=4/4"
                   for part in q.get("style","").split("|")),
           "the desktop exporter only supports 4/4")
    path = Path(path)
    _check(path.suffix.lower() in (".mid", ".midi"), "MIDI path required")
    # Match the desktop's flat-module layout without loading the GUI or plugins.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "desktop"))
    try:
        import audio
        import midi_import
        import orchestra
        import session
    finally:
        sys.path.pop(0)
    parts, programs, mapping = _arrange(q, additions)
    for role, gm in (instruments or {}).items():
        _check(type(role) is int and role != 2 and str(role) in mapping
               and type(gm) is int and 0 <= gm <= 127, "GM assignment")
        programs[mapping[str(role)]] = gm
    review = _review(session, parts, q["ticks"])
    rack = {r: {"instrument": orchestra.slot(p)} for r, p in programs.items() if p is not None}
    # The native writer takes a whole-QN end marker. Never pad individual notes.
    doc = dict(parts, lengthQN=(q["ticks"] + 11) // 12)
    report = {"desktop": True, "programs": programs, "roleMap": mapping, "review": review,
              "notes": len(q["notes"]) + len(additions), "added": len(additions),
              "tailPaddingTicks": doc["lengthQN"] * 12 - q["ticks"]}
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "candidate.mid"
        audio.midi(staged, doc, q["bpm"], rack)
        try:
            back = midi_import.read(staged)
        except ValueError as exc:
            if review["verdict"] != "advisory" and all(len(t) <= 1024 for t in parts.values()):
                raise
            report.update(desktop=False, reason=str(exc))
        else:
            _check(back["bpm"] == q["bpm"], "tempo changed during export")
            for r, notes in parts.items():
                _check([n[1:] for n in back["score"][r]] == [n[1:] for n in notes],
                       f"{r} changed during export")
        with path.open("xb") as out:
            out.write(staged.read_bytes())
    return report
