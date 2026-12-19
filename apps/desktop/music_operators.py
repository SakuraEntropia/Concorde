"""Registered operations on immutable, monophonic Music Program clips."""

from dataclasses import dataclass, replace
from hashlib import blake2b
import re

import dynamics
import projects
from session import ROLES, RequestIssue

GRID = 12  # integer ticks per quarter note
MAX_NOTES = 1024  # per track, including locks
NAME = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,31}")


def require(ok, message):
    if not ok:
        raise RequestIssue(message)


def integer(value, low, high, label):
    require(projects.integer(value, low, high), f"{label}须为 {low}–{high} 的整数。")
    return value


def fields(data, *names):
    require(isinstance(data, dict) and set(data) == set(names),
            "字段应为 " + "、".join(names) + "。")


def identifier(value):
    require(isinstance(value, str) and NAME.fullmatch(value), "标识须以字母开头，最长 32 字符。")
    return value


@dataclass(frozen=True)
class Clip:
    length: int
    notes: tuple  # relative tick, duration in ticks, MIDI pitch, velocity
    track: str | None = None  # None denotes an unplaced motif
    start: int = 0


def create_motif(op, clips, *, seed=0):
    fields(op, "op", "id", "length", "notes")
    length = integer(op["length"], 1, 256 * GRID, "动机长度")
    rows = op["notes"]
    require(isinstance(rows, list) and 1 <= len(rows) <= 128, "动机须含 1–128 个音符。")
    notes = []
    end = 0
    for i, row in enumerate(rows, 1):
        label = f"第 {i} 音"
        require(isinstance(row, list) and len(row) == 4, label + "需起点、时值、音高、力度。")
        t, d, p, v = row
        integer(t, end, length - 1, label + "起点（按时间排列，单声部不重叠）")
        integer(d, 1, length - t, label + "时值")
        integer(p, 36, 84, label + "音高")
        integer(v, 1, 127, label + "力度")
        notes.append(tuple(row))
        end = t + d
    return Clip(length, tuple(notes))


def reference(clips, name, motif=False):
    ref = clips.get(identifier(name))
    kind = "动机" if motif else "已放置片段"
    require(ref is not None and (ref.track is None) == motif, f"请引用前面定义的{kind}「{name}」。")
    return ref


def place(op, clips, *, seed=0):
    fields(op, "op", "id", "motif", "track", "at")
    motif = reference(clips, op["motif"], motif=True)
    require(op["track"] in ROLES, "未知轨道，请使用 " + "、".join(ROLES) + "。")
    return replace(motif, track=op["track"], start=integer(op["at"], 0, 256 * GRID - 1, "起点"))


def repeat(op, clips, *, seed=0):
    fields(op, "op", "id", "fragment", "count")
    src = reference(clips, op["fragment"])
    count = integer(op["count"], 1, 32, "新增重复次数")
    require(len(src.notes) * count <= MAX_NOTES, "重复展开超过单轨音符上限。")
    notes = tuple((i * src.length + t, d, p, v)
                  for i in range(count) for t, d, p, v in src.notes)
    return Clip(src.length * count, notes, src.track, src.start + src.length)


def transpose(op, clips, *, seed=0):
    fields(op, "op", "id", "fragment", "at", "semitones")
    src = reference(clips, op["fragment"])
    return shifted(src, op["at"], op["semitones"])


def shifted(src, at, semitones):
    require(src.track != "drums", "鼓组不能按半音移调。")
    shift = integer(semitones, -48, 48, "移调半音数")
    start = integer(at, 0, 256 * GRID - 1, "起点")
    return replace(src, start=start, notes=tuple((t, d, p + shift, v) for t, d, p, v in src.notes))


def destination(op, clips, *params):
    fields(op, "op", "id", "fragment", "at", *params)
    src = reference(clips, op["fragment"])
    return replace(src, start=integer(op["at"], 0, 256 * GRID - 1, "起点"))


def invert(op, clips, *, seed=0):
    src = destination(op, clips, "axis")
    require(src.track != "drums", "鼓组不能做音程倒影。")
    axis = integer(op["axis"], 36, 84, "倒影轴音")
    return replace(src, notes=tuple((t, d, dynamics.invert_pitch(p, axis), v)
                                   for t, d, p, v in src.notes))


def retrograde(op, clips, *, seed=0):
    src = destination(op, clips)
    return replace(src, notes=tuple((t, d, other[2], v)
                                   for (t, d, _, v), other in zip(src.notes, reversed(src.notes))))


def augment(op, clips, *, seed=0):
    src = destination(op, clips, "factor")
    k = integer(op["factor"], 2, 4, "时值倍数")
    return replace(src, length=src.length * k,
                   notes=tuple((t * k, d * k, p, v) for t, d, p, v in src.notes))


def diminish(op, clips, *, seed=0):
    src = destination(op, clips, "factor")
    k = integer(op["factor"], 2, 4, "时值除数")
    # Quantize absolute endpoints together, never accumulate duration errors.
    notes = tuple((t // k, (t + d) // k - t // k, p, v) for t, d, p, v in src.notes)
    require(all(d > 0 for _, d, _, _ in notes), "缩减后有音符不足一格，请减小除数。")
    return replace(src, length=src.length // k, notes=notes)


def imitate(op, clips, *, seed=0):
    fields(op, "op", "id", "fragment", "track", "delay", "semitones")
    src = reference(clips, op["fragment"])
    target = op["track"]
    require(target in ROLES and target not in (src.track, "drums"), "模仿需要另一条非鼓组轨道。")
    delay = integer(op["delay"], 1, 256 * GRID - 1, "模仿延迟")
    return replace(shifted(src, src.start + delay, op["semitones"]), track=target)


def fragment(op, clips, *, seed=0):
    src = destination(op, clips, "offset", "count")
    offset = integer(op["offset"], 0, len(src.notes) - 1, "首音索引")
    count = integer(op["count"], 1, len(src.notes) - offset, "截取音数")
    rows = src.notes[offset:offset + count]
    origin = rows[0][0]
    return replace(src, length=rows[-1][0] + rows[-1][1] - origin,
                   notes=tuple((t - origin, d, p, v) for t, d, p, v in rows))


def velocity_curve(op, clips, *, seed=0):
    src = destination(op, clips, "points")
    points = op["points"]
    require(isinstance(points, list) and 2 <= len(points) <= 65, "力度曲线需要 2–65 个控制点。")
    for point in points:
        integer(point, 1, 127, "力度")
    first, last = src.notes[0][0], src.notes[-1][0]
    return replace(src, notes=tuple(
        (t, d, p, dynamics.sample(points, (t - first) / max(1, last - first)))
        for t, d, p, _ in src.notes
    ))


def vary_pairs(notes, pattern, seed, step_id):
    """Rebalance each pair's sounding time, keeping its gap and end fixed."""
    result = list(notes)
    for i in range(0, len(notes) - 1, 2):
        start, first, p, v = notes[i]
        at, second, q, w = notes[i + 1]
        if start + first > at:
            raise RequestIssue("节奏变奏需要不重叠的单声部。")
        if pattern == "seeded":
            # Independent of earlier calls, parameter edits and PYTHONHASHSEED.
            key = f"{seed}:{step_id}:{i}".encode()
            reverse = blake2b(key, digest_size=1).digest()[0] & 1
        else:
            reverse = pattern == "short_long"
        cell = dynamics.SHORT_LONG if reverse else dynamics.LONG_SHORT
        total = first + second
        width = dynamics.clamp(round(total * cell[0] / sum(cell)), 1, total - 1)
        result[i] = (start, width, p, v)
        result[i + 1] = (at + width - first, total - width, q, w)
    return result


def rhythm_variation(op, clips, *, seed=0):
    src = destination(op, clips, "pattern")
    require(len(src.notes) >= 2, "节奏变奏需要至少两个音符。")
    pattern = op["pattern"]
    require(pattern in ("long_short", "short_long", "seeded"), "节奏型应为 long_short、short_long 或 seeded。")
    return replace(src, notes=tuple(vary_pairs(src.notes, pattern, seed, op["id"])))


OPERATIONS = {fn.__name__: fn for fn in (
    create_motif, place, repeat, transpose, invert, retrograde, augment, diminish,
    imitate, fragment, velocity_curve, rhythm_variation,
)}
