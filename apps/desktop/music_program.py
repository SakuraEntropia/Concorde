"""Bounded whole-song programs. Only registered operations can emit desktop notes."""

from copy import deepcopy
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
import subprocess

import edit_contract
from intent import Intent
import mixing
import projects
import semantic_intent
import session
from session import ROLES, RequestIssue
from song_form import legacy

SCHEMA = "concorde.program/1"
RUNTIME = "concorde.program-runtime/1"
GRID = 12  # integer ticks per quarter note
LIMIT = 1_000_000
MAX_STEPS = 128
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


def create_motif(op, clips):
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


def place(op, clips):
    fields(op, "op", "id", "motif", "track", "at")
    motif = reference(clips, op["motif"], motif=True)
    require(op["track"] in ROLES, "未知轨道，请使用 " + "、".join(ROLES) + "。")
    return replace(motif, track=op["track"], start=integer(op["at"], 0, 256 * GRID - 1, "起点"))


def repeat(op, clips):
    fields(op, "op", "id", "fragment", "count")
    src = reference(clips, op["fragment"])
    count = integer(op["count"], 1, 32, "新增重复次数")
    require(len(src.notes) * count <= MAX_NOTES, "重复展开超过单轨音符上限。")
    notes = tuple((i * src.length + t, d, p, v)
                  for i in range(count) for t, d, p, v in src.notes)
    return Clip(src.length * count, notes, src.track, src.start + src.length)


def transpose(op, clips):
    fields(op, "op", "id", "fragment", "at", "semitones")
    src = reference(clips, op["fragment"])
    require(src.track != "drums", "鼓组不能按半音移调。")
    shift = integer(op["semitones"], -48, 48, "移调半音数")
    start = integer(op["at"], 0, 256 * GRID - 1, "起点")
    return replace(src, start=start, notes=tuple((t, d, p + shift, v) for t, d, p, v in src.notes))


OPERATIONS = {fn.__name__: fn for fn in (create_motif, place, repeat, transpose)}


class Machine:
    """Apply one operation atomically. Forward references and cycles are impossible."""

    def __init__(self, source, modern=True):
        self.score = deepcopy(source)
        self.clips = {}
        self.ranges = session.theory(modern)["instruments"]
        self.locked = {lock["id"] for lock in source["locks"]}
        self.ids = {n[0] for r in ROLES for n in source[r]}

    def apply(self, op):
        step = len(self.clips) + 1
        label = f"第 {step} 步"
        try:
            require(step <= MAX_STEPS, "操作超过上限。")
            require(isinstance(op, dict), "操作必须为对象。")
            name = identifier(op.get("id"))
            kind = identifier(op.get("op"))
            label += f" · {kind} [{name}]"
            require(name not in self.clips, "操作 ID 重复。")
            require(kind in OPERATIONS, "未登记的操作。")
            clip = OPERATIONS[kind](op, self.clips)
            require(clip.start + clip.length <= self.score["lengthQN"] * GRID,
                    "片段终点超出曲长。")
            if clip.track:
                self._emit(name, clip)
            self.clips[name] = clip
            return clip
        except RequestIssue as exc:
            raise RequestIssue(f"{label} · {exc}") from exc

    def _emit(self, name, clip):
        track = clip.track
        existing = self.score[track]
        require(len(existing) + len(clip.notes) <= MAX_NOTES, "单轨最多 1024 音。")
        lo, hi = self.ranges.get(track, {}).get("range", (36, 84))
        added = []
        for i, (t, d, p, v) in enumerate(clip.notes, 1):
            key = f"mp:{name}:{i}"
            require(key not in self.ids, f"事件 {key} 与原有 ID 冲突。")
            integer(p, lo, hi, f"{track} 第 {i} 音的音高")
            added.append([key, (clip.start + t) / GRID, d / GRID, p, v, 0])
        rows = sorted(existing + added, key=lambda n: (n[1], n[3], n[0]))
        active = []
        poly = track in ("keys", "drums")
        for key, t, d, p, _, _ in rows:
            tick = round(t * GRID)
            active = [a for a in active if a[0] > tick]
            if len(active) >= (8 if poly else 1) or any(a[1] == p for a in active):
                locked = key in self.locked or any(a[2] in self.locked for a in active)
                reason = "与锁定音冲突" if locked else "音符重叠或超过复音上限"
                raise RequestIssue(f"{track} 第 {tick // (4 * GRID) + 1} 小节{reason}。")
            active.append((tick + round(d * GRID), p, key))
        self.score[track] = rows
        self.ids.update(n[0] for n in added)


def _fixed(doc):
    """Snapshot only protected notes and editor curves, never providers, paths or racks."""
    ids = {x["id"] for x in doc["locks"]}
    data = {r: [n for n in doc[r] if n[0] in ids] for r in ROLES}
    data.update({k: doc[k] for k in ("locks", "automation", "shape") if k in doc})
    return deepcopy(data)


def _supported(intent):
    supported = {"bars", "bpm", "singleLine", "requireLastBar", "forbidden", "cues"}
    defaults = Intent().packet()
    other = [k for k, v in intent.packet().items() if k not in supported and v != defaults.get(k)]
    if other:
        labels = dict(genre="类型", density="密度", light="明暗", space="留白", timing="律动偏移",
                      tension="张力", tensionWindows="分段张力", legato="连奏", pedal="踏板",
                      syncopation="切分", ornament="装饰音", techniques="、".join(intent.techniques),
                      sections="段落表", preserveFirstBars="保留开头", keepLead="保留主旋律")
        details = "、".join(f"{labels.get(k, k)}（{k}）" for k in other)
        raise RequestIssue(f"音乐程序暂不支持{details}，请修改要求或使用原生成入口。")
    require(intent.bars and intent.bars % 2 == 0, "请确认 4–64 之间的偶数小节，例如「8小节」。")
    require("upper" not in intent.forbidden and all(
        cue in (("upper", "enter", 1), ("upper", "required", "")) for cue in intent.cues
    ), "音乐程序仅编写从第 1 小节进入的主旋律，暂不支持该轨道要求。")


def compile_program(draft, doc, *, bpm=108, modern=True, seed=0):
    """Project only accepted semantic decisions. Freeze all composition choices."""
    generation = draft.compile()
    intent = generation.intent
    if generation.references:
        raise RequestIssue("音乐程序暂不支持「" + "、".join(
            row[1] for row in generation.references) + "」，请拒绝这些要求或使用原生成入口。")
    _supported(intent)
    integer(seed, 0, 2**32 - 1, "种子")
    intent.contract().preflight(doc)
    # Original two-bar phrase. Its final rest is part of the fragment.
    notes = [[0, 9, 64, 88], [12, 6, 67, 74], [18, 18, 71, 93], [36, 9, 69, 77],
             [48, 18, 62, 84], [66, 6, 65, 73], [72, 18, 64, 80]]
    size = 8 * GRID
    phrases = intent.bars // 2
    first = phrases // 2
    ops = [dict(op="create_motif", id="theme", length=size, notes=notes),
           dict(op="place", id="a", motif="theme", track="upper", at=0)]
    if first > 1:
        ops.append(dict(op="repeat", id="a_echo", fragment="a", count=first - 1))
    ops.append(dict(op="transpose", id="b", fragment="a", at=first * size,
                    semitones=(5, -5, 7, -7)[seed % 4]))
    if phrases - first > 1:
        ops.append(dict(op="repeat", id="b_echo", fragment="b", count=phrases - first - 1))
    return dict(schema=SCHEMA, runtime=RUNTIME, ticksPerQN=GRID, seed=seed,
                input=dict(intent=intent.packet(), origins=dict(generation.origins),
                           bpm=intent.bpm or bpm, modern=modern, fixed=_fixed(doc)),
                operations=ops)


def _validate_score(score, bpm, modern):
    projects.validate(dict(schema=projects.SCHEMA, score=score, control=0, modern=modern,
                           bpm=bpm, mute=[False] * len(ROLES), loop=False))


@dataclass(frozen=True)
class Result:
    score: dict
    bpm: int
    checks: tuple


def _prepare(program):
    fields(program, "schema", "runtime", "ticksPerQN", "seed", "input", "operations")
    require(program["schema"] == SCHEMA and program["runtime"] == RUNTIME,
            "无法识别音乐程序或执行环境版本。")
    integer(program["ticksPerQN"], GRID, GRID, "每四分音符格数")
    integer(program["seed"], 0, 2**32 - 1, "种子")
    ops = program["operations"]
    require(isinstance(ops, list) and 1 <= len(ops) <= MAX_STEPS, "程序须含 1–128 步。")
    data = program["input"]
    fields(data, "intent", "origins", "bpm", "modern", "fixed")
    origins = data["origins"]
    require(isinstance(origins, dict) and len(origins) <= 64 and all(
        isinstance(k, str) and len(k) <= 80 and v in semantic_intent.SOURCES
        for k, v in origins.items()), "意图来源无效。")
    packet = data["intent"]
    require(isinstance(packet, dict) and all(
        len(v) <= 64 for v in packet.values() if isinstance(v, list)
    ), "意图列表超出上限。")
    intent = Intent.from_packet(packet)
    _supported(intent)
    contract = replace(intent.contract(), origins=tuple(origins.items()))
    fixed = data["fixed"]
    require(isinstance(fixed, dict) and set(fixed) - {"shape", "automation"} == {*ROLES, "locks"},
            "锁定输入字段无效。")
    length = intent.bars * 4
    source = dict(**legacy(length), lengthQN=length, harmony=["N"] * intent.bars, **fixed)
    _validate_score(source, data["bpm"], data["modern"])
    require(_fixed(source) == fixed, "输入快照只允许锁定音。")
    contract.preflight(source)
    return data, source, contract


def execute(program, doc=None):
    """Return a detached candidate. Supplying the live score also checks for stale locks."""
    try:
        data, source, contract = _prepare(program)
    except RequestIssue:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError, OverflowError) as exc:
        raise RequestIssue("音乐程序输入快照无效，请检查意图、锁定音和工程参数。") from exc
    if doc is not None:
        require(_fixed(doc) == data["fixed"], "工程锁定音或曲线已变化，请重新编译。")
    machine = Machine(source, data["modern"])
    for op in program["operations"]:
        machine.apply(op)
    require(any(c.track for c in machine.clips.values()), "程序没有放置任何片段。")
    score = machine.score
    score["mix"] = mixing.plan(score)
    try:
        checks = contract.verify(doc if doc is not None else source, score, bpm=data["bpm"])
        _validate_score(score, data["bpm"], data["modern"])
        report = session.review(score, data["modern"])
        require(report["schema"] == "concorde.lmt/1" and report["verdict"] in ("pass", "advisory"),
                "乐谱未通过编译器检查，请检查音符与编译器版本。")
    except edit_contract.TrackIssue as exc:
        # A missing entrance has no single producer. For forbidden tracks,
        # report the first emitting step alongside the original checks.
        targets = {c.target for c in exc.checks if c.problem and c.kind == "forbid"}
        for i, op in enumerate(program["operations"], 1):
            if machine.clips[op["id"]].track in targets:
                issue = edit_contract.TrackIssue(f"第 {i} 步 · {op['op']} [{op['id']}] · {exc}", exc.checks)
                raise issue.user_issue() from exc
        raise exc.user_issue() from exc
    except RequestIssue:
        raise
    except (ValueError, OSError, subprocess.TimeoutExpired, KeyError) as exc:
        raise RequestIssue("乐谱或编译器检查失败，原工程已保留。") from exc
    return Result(score, data["bpm"], checks)


def _unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "程序 JSON 有重复字段。")
    return obj


def read(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "音乐程序文件超过 1 MB。")
    try:
        program = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        # Reject non-finite numbers and isolated surrogate escapes before display.
        json.dumps(program, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return program
    except RequestIssue:
        raise
    except (ValueError, RecursionError) as exc:
        raise RequestIssue("音乐程序需要有效的 UTF-8 JSON 文件。") from exc


def save(path, program):
    require(len(json.dumps(program, ensure_ascii=False, allow_nan=False).encode("utf-8")) <= LIMIT,
            "音乐程序文件超过 1 MB。")
    projects.atomic(path, program)
