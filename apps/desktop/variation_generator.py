"""Scoped, deterministic arrangements on the original project's time grid."""

import re
from copy import deepcopy
from dataclasses import dataclass, replace
from itertools import groupby
from random import Random

import intent as musical
import score_checks
from arrangement import CHORDS, material, scope, style_for
from performance import PPQ
from session import ROLES, Rejected, RequestIssue, make_proposal

ALIASES = (
    ("主旋律", "旋律", "上声部", "melody"),
    ("对位", "下声部", "低声部", "counterpoint"),
    ("和声", "钢琴", "键盘", "伴奏和弦", "piano"),
    ("贝斯", "低音", "贝司", "bass"),
    ("拨弦", "琶音", "pluck"),
    ("鼓", "打击乐", "drum"),
)
BARS = re.compile(r"第\s*(\d+)\s*(?:[-—–~至到]\s*(?:第)?\s*(\d+))?\s*小节")
EXACT = re.compile(
    r"移调|逆行|反转|上移|下移|升高|降低|降八度|升八度|最高点|小二度|摩擦|模仿|倒影|reverse|transpose|invert|imitate",
    re.I,
)


@dataclass(frozen=True)
class Scope:
    text: str
    span: tuple
    tracks: tuple
    focus: str
    modern: bool
    bpm: int
    exact: str = ""
    controls: musical.Intent = musical.Intent()
    origins: tuple = ()
    references: tuple = ()
    whole: bool = False
    grid: tuple = ()

    @property
    def contract(self):
        contract = self.controls.contract()
        return replace(contract, origins=self.origins,
                       preferences=contract.preferences + self.references)


def grid(score):
    return (score["lengthQN"], score["genre"],
            tuple(tuple(sorted(s.items())) for s in score["sections"]),
            tuple(score["harmony"]))


def confirmed(generation, span, focus, control, protected, modern, bpm, operation=""):
    """Composer has already decided what to accept. Never re-parse the raw draft."""
    controls = generation.intent
    allowed = set(scope(control, focus)).difference(protected)
    if controls.keepLead:
        allowed.discard("upper")
    if operation:
        if focus not in allowed or span is None:
            raise RequestIssue("精确操作需要选中可修改的声部和范围。")
        allowed = {focus}
    if not allowed:
        raise RequestIssue("所有目标轨道均受保护，请先解除一项保护。")
    return Scope(generation.request, span, tuple(r for r in ROLES if r in allowed),
                 focus, modern, controls.bpm or bpm, operation, controls,
                 generation.origins, generation.references, span is None)


def interpret(text, span, focus, control, protected, modern, bpm):
    q = text.lower().strip()
    if not q or len(q) > 512:
        raise RequestIssue("请用 1–512 字描述想听的变化。")
    a, b = span
    matches = list(BARS.finditer(q))
    if len(matches) > 1:
        raise RequestIssue("请在标尺上选一段连续的小节。")
    if matches:
        start, end = matches[0].groups()
        a, b = max(a, (int(start) - 1) * 4), min(b, int(end or start) * 4)
        if b <= a:
            raise RequestIssue("指定的小节与当前选区没有交集。")
        q = BARS.sub("", q)
    allowed = set(scope(control, focus)).difference(protected)
    mentioned = set()
    for clause in re.split(r"[，,。！；;]|但是?|同时|然后", q):
        roles = {
            r
            for r, names in zip(ROLES, ALIASES, strict=True)
            if any(s in clause for s in names)
        }
        if re.search(
            r"保留|锁定|保持|不变|不动|别动|别改|不要动|不要改|不改|保护|keep |preserve ",
            clause,
        ):
            if not roles and re.search("保留|锁定|不要动|不要改|不改|保护", clause):
                raise RequestIssue("没有识别出要保留的轨道，请使用「锁轨」指定。")
            allowed -= roles
        elif re.search(
            r"只(?:改|动|写|增强|调整|修改|重新|处理|要|生成|让)|仅(?:改|调整|修改)|only ",
            clause,
        ):
            if not roles:
                raise RequestIssue("请标明只想改哪条轨道，或用锁轨按钮限制范围。")
            allowed &= roles
            mentioned |= roles
        else:
            mentioned |= roles
    tracks = tuple(r for r in ROLES if r in allowed)
    if not tracks:
        raise RequestIssue("指定声部均受保护，请调整锁轨或可修改范围。")
    exact = ""
    if EXACT.search(q) and not (
        re.search("编配|编曲|生成", q)
        and not re.search("移调|上移|下移|升高|降低|八度|transpose", q)
    ):
        target = next(iter(mentioned)) if len(mentioned) == 1 else focus
        if re.search("模仿|倒影|小二度|最高点|摩擦|imitate|invert", q):
            target = "lower"
        if target not in allowed or len(mentioned) > 1:
            raise RequestIssue("请选中一条可修改的目标声部再执行精确指令。")
        focus, tracks = target, (target,)
        exact = q.replace("移调", "transpose")
    controls = musical.parse(q, partial=True)
    return Scope(text, (a, b), tracks, focus, modern, bpm, exact, controls)


def protected_notes(doc, intent, role):
    a, b = intent.span
    locked = {item["id"] for item in doc["locks"]}
    return [
        n
        for n in doc[role]
        if role not in intent.tracks or n[0] in locked
        or n[1] < max(a, intent.controls.preserveFirstBars * 4)
        or (not intent.whole and n[1] + n[2] > b + 1e-9)
    ]


def patterns(role, chord, mode, revision, progress, quiet, dance):
    """Relative beat, duration, pitch and velocity. Leave headroom for pickups."""
    root, intervals = CHORDS[chord]
    tones = sorted(60 + x for x in intervals)
    turn = revision % 3
    if mode == 0:
        hits = [(0, 1.5, 2, 3.5), (0, 0.75, 2.5, 3), (0, 1, 1.75, 2.5, 3.5)][turn]
        level = 104
    elif mode == 1:
        hits = [(0, 2.5), (0, 3), (0, 1.5, 3)][turn]
        level = 76
    else:
        hits = [
            (0, 2, 3.5, 1, 3, 1.5, 2.5, 0.5),
            (0, 2.5, 3, 1.5, 2, 0.75, 3.75, 1),
            (0, 3, 1.5, 2, 3.5, 0.5, 2.5, 1),
        ][turn]
        hits = sorted(hits[: 2 + round(6 * progress)])
        level = 60 + round(49 * progress)
    if dance and mode == 0:
        hits = sorted(set(hits) | {0, 1, 2, 3})
    if quiet:
        level -= 26
    for i, t in enumerate(hits):
        gap = (hits[i + 1] if i + 1 < len(hits) else 4) - t
        v = level - (0 if t in (0, 2) else 11)
        if role == "drums":
            yield t, 0.25, 36 if t not in (1, 3) else 38, v + 7
            if mode == 0 and t in (0, 2):
                yield t + 0.5, 0.25, 42, v - 30
        elif role == "bass":
            p = 36 + root
            if i and (i + turn) % 3 == 2:
                p += 12 if mode == 0 else 7
            yield t, gap if mode == 1 else min(0.75, gap), p, v - 3
        elif role == "keys":
            if mode == 1:
                if i == 0:
                    for j, p in enumerate(tones):
                        delay = j * (0.25, 0.5, 0.75)[turn]
                        yield delay, 4 - delay, p - 12 if j == 0 else p, v - 14
                continue
            if mode == 0 and i % 2:
                continue
            for p in tones:
                yield t, min(gap, 0.5 if mode == 0 else 1), p, v - 25
        elif role == "pluck":
            if mode == 0 and t in (0, 2):
                continue
            yield (
                t,
                min(gap, 1.5 if mode == 1 else 0.5),
                tones[(i + turn + mode) % len(tones)] + (12 if mode == 1 else 0),
                v - 17,
            )
    if role == "drums":
        if mode == 0:
            for t in (1, 3):
                if t not in hits:
                    yield t, 0.25, 38, level - 4
        if mode != 1:
            for i in range(8 if mode == 0 else 2 + round(progress * 6)):
                t = i * 0.5
                if mode == 0 and t in (0.5, 2.5):
                    continue
                yield t, 0.25, 42, level - 35 + (i % 2) * 7


def fit_events(events, budget):
    """Thin at onset boundaries across the entire span, never split a chord."""
    if len(events) <= budget:
        return events
    groups = [list(g) for _, g in groupby(events, key=lambda n: n[1])]
    count = min(len(groups), budget // max(map(len, groups)))
    if count < 2:
        return next((group for group in groups if len(group) <= budget), [])
    return [
        note
        for i in range(count)
        for note in groups[round(i * (len(groups) - 1) / (count - 1))]
    ]


def arrange_take(template, intent, mode, revision, seed):
    """Vary articulation and rhythm on the confirmed arrangement's shared grid."""
    out = deepcopy(template)
    if mode == 0 and not revision:
        return out
    rng = Random(seed)
    for role in intent.tracks:
        fixed = {n[0] for n in protected_notes(template, intent, role)}
        notes = []
        budget = 1024 - len(out[role])
        for t, onset in groupby(out[role], key=lambda n: n[1]):
            group = list(onset)
            editable = [n for n in group if n[0] not in fixed]
            notes.extend(group)
            if not editable:
                continue
            progress = t / out["lengthQN"]
            # Keep chord attacks together, including the first required entrance.
            if mode == 1:
                for n in editable:
                    n[2] = max(1, round(n[2] * PPQ * rng.choice((.5, .75)))) / PPQ
                    n[4] = max(1, n[4] - 12)
                continue
            repeat = rng.random() < (.4 if mode == 0 else .1 + .8 * progress)
            if mode == 2:
                for n in editable:
                    n[4] = max(1, min(127, n[4] + round(32 * progress) - 14))
            if (repeat and len(group) == len(editable) and budget >= len(group)
                    and min(n[2] for n in group) >= .5):
                start = round(t * PPQ)
                cut = round(min(n[2] for n in group) * PPQ / 2)
                for i, n in enumerate(group):
                    notes.append([f"take-{role}-{start}-{i}", (start + cut) / PPQ,
                                  (round(n[2] * PPQ) - cut) / PPQ, n[3], max(1, n[4] - 8), 0])
                    n[2] = cut / PPQ
                budget -= len(group)
        out[role] = sorted(notes, key=lambda n: (n[1], n[3]))
    return out


def variation(base, intent, mode, revision=0):
    if intent.exact:
        try:
            score, _, _, _ = make_proposal(
                deepcopy(base), intent.exact, intent.focus, intent.span, intent.modern
            )
        except Rejected as err:
            raise RequestIssue(err.hint) from None
        return score
    a, b = intent.span
    if "N" in base["harmony"]:
        raise RequestIssue("当前工程缺少和弦标记，请选择整曲生成。")
    silent = [w for w in score_checks.windows(
        intent.contract, base["lengthQN"] // 4, base["sections"]
    ) if not w.play]
    style = style_for(intent.text)
    quiet = style == 1 or any(
        w in intent.text for w in ("柔和", "舒缓", "平静", "轻柔")
    )
    dance = style == 2 or any(
        w in intent.text for w in ("震撼", "强烈", "力量", "有力")
    )
    # Use the existing phrase planner for pitched lines. Keep A's form and
    # chord plan shared, including bars where a protected part is still sounding.
    melodic = tuple(r for r in intent.tracks if r in ("upper", "lower"))
    lines = (
        material(base, intent.controls, melodic, intent.span)
        if melodic
        else {}
    )
    out = deepcopy(base)
    prefix = f"take-{mode}-{revision}"
    for role in intent.tracks:
        keep = protected_notes(out, intent, role)
        if (
            out[role]
            and len(keep) == len(out[role])
            and any(a <= n[1] < b for n in keep)
        ):
            continue
        fresh = []
        if role in melodic:
            for i, (_, t, d, p, v, _) in enumerate(lines[role]):
                if not a <= t < b:
                    continue
                progress = (t - a) / (b - a)
                if mode == 1 and i % 2 == 1:
                    continue
                accent = (12, -10, round(40 * progress) - 16)[mode] - (
                    18 if quiet else 0
                )
                if revision and (i + revision) % 3 == 0:
                    tones = CHORDS[out["harmony"][int(t // 4)]][1]
                    p = min(
                        (
                            60 + t0 + shift
                            for t0 in tones
                            for shift in (-12, 0, 12)
                            if 36 <= 60 + t0 + shift <= 84
                        ),
                        key=lambda x: abs(x - (p + (-4 if revision % 2 else 4))),
                    )
                count = (
                    2
                    if d >= 0.5
                    and (
                        (mode == 2 and progress >= 0.5)
                        or (mode == 0 and i % 3 == revision % 3)
                    )
                    else 1
                )
                subdivision = int(d * 4 / count) / 4
                for j in range(count):
                    fresh.append(
                        (t + j * subdivision, subdivision, p, v + accent - 9 * j)
                    )
        else:
            for bar in range(int(a // 4), int((b - 0.25) // 4) + 1):
                start = bar * 4
                progress = max(0, min(1, (start - a) / max(4, b - a - 4)))
                for t, d, p, v in patterns(
                    role, out["harmony"][bar], mode, revision, progress, quiet, dance
                ):
                    if mode == 2 and b - a <= 4:
                        v += round(12 * t)
                    fresh.append((start + t, d, p, v))
        notes = []
        fixed = {n[0] for n in keep}

        # Stable identity at a shared attack makes articulation and pitch
        # changes visible in the existing A/B piano roll.
        def key(t, p, role=role):
            return (t, p if role in ("keys", "drums") else None)

        existing = {key(n[1], n[3]): n[0] for n in out[role] if n[0] not in fixed}
        for i, (t, d, p, v) in enumerate(sorted(fresh)):
            if t < max(a, intent.controls.preserveFirstBars * 4) or t + d > b or d <= 0:
                continue
            if any(
                t < n[1] + n[2]
                and n[1] < t + d
                and (role not in ("keys", "drums") or n[3] == p)
                for n in keep
            ):
                continue
            ident = existing.pop(key(t, p), f"{role}-{prefix}-{i}")
            notes.append([ident, t, d, p, max(1, min(v, 127)), 0])
        # Don't erase an entire line if the requested gesture cannot fit.
        notes = fit_events(notes, 1024 - len(keep))
        rules = [w for w in silent if w.role == role]
        fresh = notes or [n for n in out[role] if n[0] not in fixed]
        fresh = [n for n in fresh if not any(w.overlaps(n) for w in rules)]
        out[role] = sorted(keep + fresh, key=lambda n: (n[1], n[3]))
    return out
