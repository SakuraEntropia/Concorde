"""Session-local Music Program revisions and guarded score patches. No audio cache."""

from copy import deepcopy
from dataclasses import dataclass, replace
from time import perf_counter

import edit_contract
import music_program as mp
import session
from session import RequestIssue, ROLES

RULES = "concorde.score-steps/1"
BAR = 4 * mp.GRID
ABSOLUTE = {"transpose", "invert", "retrograde", "augment", "diminish", "rhythm_variation"}
KNOWN = ABSOLUTE | {"create_motif", "place", "repeat", "imitate", "fragment", "velocity_curve"}


def _same(a, b):
    # True, 1 and 1.0 compare equal in Python but have different wire types.
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _reads(op, clip):
    """Projection of the source actually read by this already validated operation."""
    if clip is None:
        return None
    kind = op["op"]
    if kind == "fragment":
        start = op["offset"]
        return clip.track, clip.notes[start:start + op["count"]]
    if kind == "velocity_curve":
        return clip.track, clip.length, tuple(n[:3] for n in clip.notes)
    if kind in ABSOLUTE:
        return clip.track, clip.length, clip.notes
    return clip  # place, repeat and relative imitation


@dataclass(frozen=True)
class Step:
    op: dict
    clip: mp.Clip
    trace: dict
    rows: tuple


@dataclass(frozen=True)
class Stats:
    hits: tuple
    recomputed: tuple
    windows: tuple  # (output ID, track, first tick, exclusive end)
    affected: int
    steps_ms: float
    total_ms: float
    fallback: str


@dataclass(frozen=True)
class Revision:
    project: object
    rules: tuple
    _program: dict
    _steps: dict
    _score: dict

    def packet(self):
        return deepcopy(self._program)


@dataclass(frozen=True)
class Run:
    result: mp.Result
    revision: Revision
    stats: Stats
    changes: dict  # event ID → (old, new), including moves and removals


def _events(score):
    return {n[0]: (r, tuple(n)) for r in ROLES for n in score[r]}


def _changes(before, after):
    old, new = _events(before), _events(after)
    return {k: (old.get(k), new.get(k)) for k in sorted(old.keys() | new.keys())
            if old.get(k) != new.get(k)}


class _Steps:
    def __init__(self, previous):
        self.previous = previous
        self.hits = []
        self.misses = []
        self.windows = []
        self.entries = {}

    def _lookup(self, machine, op):
        name = op.get("id") if isinstance(op, dict) else None
        if not isinstance(name, str) or name in machine.clips:
            return None
        entry = self.previous.get(name)
        if not entry or not _same(op, entry.op):
            return None
        source = entry.trace["input"]
        if source:
            current = machine.clips.get(source)
            if current is None or _reads(op, current) != _reads(op, self.previous[source].clip):
                return None
        return entry

    def _restore(self, machine, entry):
        clip = entry.clip
        record = dict(entry.trace, step=len(machine.trace) + 1)
        name, track = record["output"], clip.track
        if track:
            rows = [list(row) for row in entry.rows]
            try:
                mp.require(len(machine.score[track]) + len(rows) <= mp.MAX_NOTES, "单轨最多 1024 音。")
                # Hits were mutually compatible with the same protected input. Only
                # preceding new writes can introduce a collision, including long notes.
                if any(r == track and a < clip.start + clip.length and b > clip.start
                       for _, r, a, b in self.windows):
                    machine._merge(track, rows)
                else:
                    machine.score[track].extend(rows)
                    machine.ids.update(record["events"])
            except RequestIssue as exc:
                error = RequestIssue(f"第 {record['step']} 步 · {record['op']} [{name}] · {exc}")
                error.trace = (*machine.trace, dict(record, problem=str(exc),
                                                     checks=dict(record["checks"], emit="fail")))
                raise error from exc
        machine.clips[name] = clip
        machine.trace.append(deepcopy(record))
        self.entries[name] = entry
        self.hits.append(name)

    def __call__(self, machine, ops):
        start = perf_counter()
        for op in ops:
            entry = self._lookup(machine, op)
            if entry:
                self._restore(machine, entry)
                continue
            clip = machine.apply(op)
            self.misses.append(op["id"])
            if clip.track:
                self.windows.append((op["id"], clip.track, clip.start, clip.start + clip.length))
        if self.hits:
            for role in ROLES:
                # Only emitted tracks are sorted by the full interpreter.
                if any(c.track == role for c in machine.clips.values()):
                    machine.score[role].sort(key=mp.event_order)
        rows = _events(machine.score)
        for op, record in zip(ops, machine.trace):
            name = op["id"]
            if name in self.entries:
                continue
            self.entries[name] = Step(deepcopy(op), machine.clips[name], deepcopy(record),
                                      tuple(rows[k][1] for k in record["events"]))
        self.ms = (perf_counter() - start) * 1000


def _invalidation(base, project, rules, packet):
    if base is None:
        return "首次执行"
    if base.project is not project:
        return "工程已切换"
    old = base._program
    if not isinstance(packet, dict):
        return "程序结构未知"
    if not _same(old["seed"], packet.get("seed")):
        return "种子已变化"
    if not _same(old["input"], packet.get("input")):
        return "执行参数、锁或曲线快照已变化"
    if base.rules != rules:
        return "规则版本或乐器音域已变化"
    if set(mp.OPERATIONS) != KNOWN:
        return "算子读取范围未知"
    return ""


def execute(packet, *, project, previous=None, doc=None, rules=None):
    """Run a packet in a project session. Only a successful result yields a new revision."""
    start = perf_counter()
    data = packet.get("input") if isinstance(packet, dict) else None
    modern = data.get("modern") if isinstance(data, dict) else None
    version = (mp.SCHEMA, mp.RUNTIME, mp.TRACE, mp.GRID, RULES, rules, session.theory(modern))
    reason = _invalidation(previous, project, version, packet)
    steps = _Steps({} if reason else previous._steps)
    result = mp._execute(packet, doc, steps)
    revision = Revision(project, version, deepcopy(packet), steps.entries, deepcopy(result.score))
    before = previous._score if previous and previous.project is project else {r: [] for r in ROLES}
    changes = _changes(before, result.score)
    stats = Stats(tuple(steps.hits), tuple(steps.misses), tuple(steps.windows),
                  len(changes), steps.ms, (perf_counter() - start) * 1000, reason)
    return Run(result, revision, stats, changes)


@dataclass(frozen=True)
class Selection:
    track: str
    span: tuple  # half-open quarter notes, like Desk.span
    selected: str | None = None

    def contains(self, event):
        role, (key, t, d, *_) = event
        a, b = self.span
        return (role == self.track and (self.selected is None or key == self.selected)
                and round(a * mp.GRID) <= round(t * mp.GRID)
                and round((t + d) * mp.GRID) <= round(b * mp.GRID))


@dataclass(frozen=True)
class Preview:
    run: Run
    selection: Selection
    _original: dict
    _candidate: mp.Result

    @property
    def changes(self):
        return self.run.changes

    def result(self):
        return deepcopy(self._candidate)

    def adopt(self, doc, *, project, selection, bpm, modern):
        mp.require(self.run.revision.project is project and self._original == doc
                   and self.selection == selection and self._candidate.bpm == bpm
                   and self.run.revision._program["input"]["modern"] == modern,
                   "工程、参数或选区已更改，请重新预览。")
        mp.require(self.changes, "没有可采纳的差异。")
        return self.result()


def _patch(live, original, generated, changes, selection):
    current = _events(live)
    locked = {lock["id"] for lock in live["locks"]}
    for key, (old, new) in changes.items():
        mp.require(key not in locked, f"{key} 已锁定，不能修改。")
        mp.require(current.get(key) == old, f"{key} 与人工编辑冲突，已保留现场。")
        for event in (old, new):
            if event:
                mp.require(selection.contains(event), f"{key} 跨越或超出当前轨道选区，请重新选择。")
    score = deepcopy(live)
    role = selection.track
    if live[role] == original[role]:
        rows = deepcopy(generated[role])
    else:
        # A stable time-only merge keeps the relative order of untouched unisons
        # and chords, including manual notes without a program ID.
        rows = [n for n in score[role] if n[0] not in changes]
        rows.extend(n.copy() for n in generated[role] if n[0] in changes)
        rows.sort(key=lambda n: n[1])
    mp.check_overlap(role, rows, locked)
    score[role] = rows
    if "mix" in score and rows and not live[role] and role in generated["mix"]:
        score["mix"].setdefault(role, generated["mix"][role].copy())
    return score


def preview(base, packet, live, *, project, selection, bpm, modern):
    """Three-way patch: old program → new program, applied to the live editor score."""
    start = perf_counter()
    mp.require(base.project is project, "工程已切换，请重新建立音乐程序基线。")
    frozen = base._program["input"]
    mp.require(isinstance(packet, dict) and _same(packet.get("input"), frozen),
               "局部修复不能更改意图、锁、曲线或执行参数。")
    mp.require(live["lengthQN"] == base._score["lengthQN"] and bpm == frozen["bpm"]
               and modern == frozen["modern"], "曲长、速度或检查模式已变化，请重新编译。")
    a, b = selection.span
    mp.require(selection.track in ROLES and 0 <= a < b <= live["lengthQN"]
               and all(round(t * mp.GRID) == t * mp.GRID for t in (a, b)), "选区范围无效。")
    run = execute(packet, project=project, previous=base)
    score = _patch(live, base._score, run.result.score, run.changes, selection)
    checks = run.result.checks
    if score != run.result.score or live != base._score:
        # Recheck the actual overlay against all live locks and global constraints.
        _, _, contract = mp._prepare(packet)
        try:
            contract.preflight(live)
            checks = mp.verify_score(live, score, contract, bpm, modern)
        except edit_contract.TrackIssue as exc:
            raise exc.user_issue() from exc
    result = replace(run.result, score=score, checks=checks)
    stats = replace(run.stats, total_ms=(perf_counter() - start) * 1000)
    return Preview(replace(run, stats=stats), selection, deepcopy(live), result)


def density(packet, selection, notes_per_bar):
    """Set a bar-addressable accompaniment using only existing motif/place operations."""
    track = selection.track
    a, b = selection.span
    mp.require(track in ("keys", "lower", "pluck", "bass"), "请选择和声、副旋律、拨弦或低音轨。")
    mp.require(not selection.selected and a % 4 == b % 4 == 0 and
               0 <= a < b <= packet["input"]["intent"]["bars"] * 4, "密度修复请选择完整小节。")
    mp.require(type(notes_per_bar) is int and notes_per_bar in (1, 2, 4, 8),
               "每小节可选 1、2、4 或 8 音。")
    result = deepcopy(packet)
    ops = result["operations"]
    by_id = {op["id"]: op for op in ops}
    prefix = f"p8_{track}_"

    def pattern(n):
        spacing = BAR // n
        pitch = {"lower": 48, "keys": 60, "bass": 36, "pluck": 60}[track]
        notes = [[i * spacing, min(9, spacing - 1), pitch + (0, 7, 4, 7)[i % 4], 68]
                 for i in range(n)]
        return dict(op="create_motif", id=prefix + str(n), length=BAR, notes=notes)

    motif = pattern(notes_per_bar)
    if motif["id"] in by_id:
        mp.require(by_id[motif["id"]] == motif, "伴奏动机已有自定义编辑，请用程序文件修复。")
    else:
        # A placement may itself be referenced later. Keep it at its original index
        # relative to all consumers, inserting only the new motif before it.
        ops.insert(0, motif)
    for bar in range(int(a // 4), int(b // 4)):
        name = prefix + "bar" + str(bar + 1)
        step = dict(op="place", id=name, motif=motif["id"], track=track, at=bar * BAR)
        if name in by_id:
            old = by_id[name]
            mp.require(any(old == dict(step, motif=p["id"]) and by_id.get(p["id"]) == p
                           for p in map(pattern, (1, 2, 4, 8))), "伴奏片段已自定义，请用程序文件修复。")
            ops[ops.index(old)] = step
        else:
            ops.append(step)
    mp.require(len(ops) <= mp.MAX_STEPS, "伴奏展开超过 128 步，请缩小选区。")
    return result
