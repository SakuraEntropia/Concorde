"""Versioned local project files. Parsing data never executes native plugins."""

import json
import os
from pathlib import Path
import sys
import tempfile

from arrangement import CHORDS
from song_form import legacy, GENRES
from session import ROLES
from plugin_host import validate_rack
from performance import PPQ

SCHEMA = "concorde.project/1"
LIMIT = 48_000_000


def require(value):
    if not value:
        raise ValueError("Invalid project")


def integer(x, low, high):
    return type(x) is int and low <= x <= high


def validate(data):
    require(isinstance(data, dict) and data.get("schema") == SCHEMA)
    protected = data.get("trackLocks", [])
    require(isinstance(protected, list) and all(r in ROLES for r in protected))
    require(len(set(protected)) == len(protected))
    validate_rack(data.get("rack", {}))
    if "music_ir" in data:
        from music_ir import MusicIR
        MusicIR.from_packet(data["music_ir"])
    require(integer(data.get("bpm"), 50, 190) and integer(data.get("control"), 0, 100))
    require(data["control"] % 20 == 0)
    require(type(data.get("modern")) is bool and type(data.get("loop")) is bool)
    mute = data.get("mute")
    require(
        isinstance(mute, list)
        and len(mute) == len(ROLES)
        and all(type(x) is bool for x in mute)
    )
    doc = data.get("score")
    require(isinstance(doc, dict))
    length = doc.get("lengthQN")
    require(integer(length, 16, 256) and length % 4 == 0)
    if "sections" not in doc and "genre" not in doc:
        doc.update(legacy(length))
    if "automation" in doc:
        import automation

        automation.validate(doc["automation"])
    if "mix" in doc:
        import mixing

        mixing.checked(doc["mix"])
    if "shape" in doc:
        from dynamics import DEFAULT

        shape = doc["shape"]
        require(isinstance(shape, dict) and set(shape) == set(DEFAULT))
        require(
            all(
                integer(shape[k], 0, 9999 if k == "take" else 100)
                for k in DEFAULT
                if k != "curve"
            )
        )
        curve = shape["curve"]
        require(
            isinstance(curve, list)
            and len(curve) in (0, 65)
            and all(integer(x, 0, 100) for x in curve)
        )
    if "performance" in doc:
        perf = doc["performance"]
        require(isinstance(perf, dict) and set(perf) == {"timing", "pedal", "legato"})
        require(
            integer(perf["timing"], 0, 100)
            and all(type(perf[k]) is bool for k in ("pedal", "legato"))
        )
    if "keyAreas" in doc:
        areas = doc["keyAreas"]
        require(isinstance(areas, list) and len(areas) <= 64)
        last = 0
        for area in areas:
            require(isinstance(area, list) and len(area) == 3)
            a, b, key = area
            require(
                integer(a, last, length - 1)
                and integer(b, a + 1, length)
                and key == "G:maj"
            )
            last = b
    require(
        set(doc) - {"automation", "shape", "performance", "keyAreas", "mix"}
        == {*ROLES, "harmony", "locks", "lengthQN", "genre", "sections"}
    )
    require(
        doc["genre"] in GENRES
        and isinstance(doc["sections"], list)
        and 1 <= len(doc["sections"]) <= 12
    )
    at = 0
    for part in doc["sections"]:
        require(
            isinstance(part, dict)
            and set(part) == {"name", "role", "theme", "startQN", "endQN", "energy"}
        )
        require(
            all(
                isinstance(part[f], str)
                and 1 <= len(part[f]) <= 32
                and part[f].isprintable()
                for f in ("name", "theme", "role")
            )
        )
        require(integer(part["energy"], 0, 100) and integer(part["startQN"], at, at))
        require(integer(part["endQN"], at + 4, length) and part["endQN"] % 4 == 0)
        at = part["endQN"]
    require(at == length)
    chords = doc["harmony"]
    require(
        isinstance(chords, list)
        and len(chords) == length // 4
        and all(isinstance(x, str) and (x in CHORDS or x == "N") for x in chords)
    )
    notes = {}
    for r in ROLES:
        require(isinstance(doc[r], list) and len(doc[r]) <= 1024)
        prior = -1
        ends = []
        for event in doc[r]:
            require(isinstance(event, list) and len(event) == 6)
            ident, t, d, p, v, tie = event
            require(
                isinstance(ident, str) and 0 < len(ident) <= 80 and ident not in notes
            )
            require(
                all(
                    type(x) in (float, int)
                    and 0 <= x <= length
                    and abs(x * PPQ - round(x * PPQ)) < 1e-6
                    for x in (t, d)
                )
            )
            at, duration = round(t * PPQ), round(d * PPQ)
            require(
                prior <= at
                and duration > 0
                and at + duration <= length * PPQ
                and integer(p, 36, 84)
                and integer(v, 1, 127)
                and integer(tie, 0, 0)
            )
            ends = [end for end in ends if end > at]
            require(len(ends) < (8 if r in ("keys", "drums") else 1))
            ends.append(at + duration)
            prior = at
            notes[ident] = event
    locks = doc["locks"]
    require(isinstance(locks, list) and len(locks) <= 2 * len(notes))
    seen = set()
    for lock in locks:
        require(isinstance(lock, dict) and set(lock) == {"id", "field", "value"})
        key, field = lock["id"], lock["field"]
        require(
            isinstance(key, str)
            and key in notes
            and field in ("pitch", "velocity")
            and (key, field) not in seen
        )
        seen.add((key, field))
        require(
            integer(lock["value"], 1, 127)
            and lock["value"] == notes[key][3 if field == "pitch" else 4]
        )
    if "history" in data:
        from version_manager import validate_graph

        validate_graph(data["history"])
    return data


def read(path):
    with Path(path).open("rb") as f:
        raw = f.read(LIMIT + 1)
    require(len(raw) <= LIMIT)
    try:
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, dict) and "history" in data:
            from version_manager import expand

            expand(data)
        return validate(data)
    except (AttributeError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise ValueError("Invalid project data") from exc


def atomic(path, data):
    path = Path(path)
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    require(len(raw) <= LIMIT)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def save(path, data):
    validate(data)
    if "history" in data:
        from version_manager import compact

        data = compact(data)
    atomic(path, data)


def recent_path():
    base = (
        Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        if sys.platform == "win32"
        else Path.home() / "Library" / "Application Support"
    )
    return base / "Concorde" / "recent.json"


def recent():
    try:
        rows = json.loads(recent_path().read_text(encoding="utf-8"))
        if isinstance(rows, list):
            return [
                Path(p) for p in rows if isinstance(p, str) and p and chr(0) not in p
            ][:8]
    except (OSError, ValueError, RecursionError):
        pass
    return []


def remember(path):
    try:
        dest = recent_path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic(dest, [str(path)] + [str(p) for p in recent() if p != path][:7])
    except (OSError, ValueError):
        pass
