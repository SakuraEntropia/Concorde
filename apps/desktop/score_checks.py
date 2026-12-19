"""Shared one-based, inclusive bar windows for planning and checking actual scores."""

import re
from collections import Counter
from itertools import zip_longest
from dataclasses import dataclass
from music_keywords import CURVES
from session import RequestIssue, ROLES

TRACK_NAMES = {
    "upper": "钢琴（主旋律）", "lower": "副旋律（第二轨）", "keys": "弦乐（和声轨）",
    "bass": "贝斯", "pluck": "吉他（拨弦轨）", "drums": "鼓组",
}


@dataclass(frozen=True)
class Check:
    kind: str
    target: str
    first: int
    last: int
    source: str
    label: str
    problem: str = ""

    @property
    def strict(self):
        return self.kind != "preference"

    @property
    def status(self):
        return "仅供参考" if not self.strict else "未满足" if self.problem else "已满足"

    def describe(self):
        span = str(self.first) if self.first == self.last else f"{self.first}–{self.last}"
        return f"{self.status} · 第{span}小节 · {self.label}" + (
            f"　{self.problem}" if self.problem else ""
        )


@dataclass(frozen=True)
class Window:
    role: str
    first: int
    last: int
    play: bool
    label: str
    key: str

    def overlaps(self, note):
        return note[1] < self.last * 4 and note[1] + note[2] > (self.first - 1) * 4 + 1e-9


def windows(contract, bars, sections):
    """None sections / bars defer unknown positions until a concrete form exists."""
    end = bars or 64
    for role in contract.forbidden:
        yield Window(role, 1, end, False, TRACK_NAMES[role] + "全曲禁用", "forbidden:" + role)
    if contract.singleLine:
        for role in ROLES[1:]:
            yield Window(role, 1, end, False, "全曲单声部", "singleLine")
    for cue in contract.cues:
        role, action, at = cue
        name = TRACK_NAMES[role]
        key = cue_key(cue)
        if action == "required":
            continue
        if isinstance(at, int) and not 1 <= at <= end:
            raise RequestIssue(f"{name}第{at}小节超出曲长，请调整进出位置或增加小节数。")
        if action in ("onlyIn", "enterIn"):
            if sections is None:
                continue
            matches = [s for s in sections if s["name"] == at]
            if not matches:
                raise RequestIssue(f"{name}找不到指定段落「{at}」，请修改段落表或进出要求。")
            if action == "onlyIn":
                for s in sections:
                    yield Window(role, s["startQN"] // 4 + 1, s["endQN"] // 4,
                                 s["name"] == at, f"{name}只在「{at}」演奏", key)
                continue
            at = matches[0]["startQN"] // 4 + 1
            action = "enter"
        if action == "enter":
            label = f"{name}第{at}小节首次进入"
            if at > 1:
                yield Window(role, 1, at - 1, False, label, key)
            yield Window(role, at, at, True, label, key)
        elif action == "exit":
            yield Window(role, at, end, False, f"{name}第{at}小节退出", key)
        elif action in ("muteFirst", "muteBar"):
            first = 1 if action == "muteFirst" else at
            when = "前" if action == "muteFirst" else "第"
            yield Window(role, first, at, False, f"{name}{when}{at}小节静音", key)
        elif action in ("onlyFirst", "onlyLast"):
            if action == "onlyLast" and not bars:
                continue
            first, last = (1, at) if action == "onlyFirst" else (end, end)
            for other in ROLES:
                yield Window(other, first, last, other == role, f"只留{name}", key)


def cue_key(cue):
    return "cues:" + ":".join(map(str, cue))


def directives(contract, bars, sections, src=None):
    """Reject incompatible windows and immutable events before generating any music."""
    rules = {}
    labels = {}
    end = bars or 64
    locked = {x["id"] for x in src["locks"]} if src else set()
    fixed = {r: [] for r in ROLES}
    stop = contract.preserveFirstBars * 4
    if src:
        if stop > min(src["lengthQN"], end * 4):
            raise RequestIssue("保护范围超出原曲或新曲，请缩短保留范围或增加小节数。")
        for r in ROLES:
            fixed[r] = [n for n in src[r] if n[0] in locked or n[1] < stop
                        or r == "upper" and contract.keepLead]
            for n in fixed[r]:
                if n[1] + n[2] > end * 4 + 1e-9:
                    raise RequestIssue(f"{TRACK_NAMES[r]}第{bar_of(n)}小节的锁定音超出新曲，请增加小节数或解锁。")
    for w in windows(contract, bars, sections):
        role = w.role
        name = TRACK_NAMES[role]
        mask = rules.setdefault(role, {})
        for t in range((w.first - 1) * 4, w.last * 4):
            if t in mask and mask[t] != w.play:
                raise RequestIssue(f"{name}第{t // 4 + 1}小节「{labels[role, t]}」与「{w.label}」冲突，"
                                   "请调整范围或拒绝一项。")
            mask[t] = w.play
            labels[role, t] = w.label
        if src:
            note = next((n for n in fixed[role] if w.overlaps(n)), None)
            frozen = w.last * 4 <= stop or role == "upper" and contract.keepLead
            if (not w.play and note) or (w.play and frozen and not note):
                at = bar_of(note) if note else w.first
                raise RequestIssue(f"{name}第{at}小节的锁定或保留内容与「{w.label}」冲突，"
                                   "请调整进出小节或解除对应保护。")
    silent = {r for r in ROLES if all(rules.get(r, {}).get(t) is False for t in range(0, end * 4, 4))}
    for r, _ in contract.requiredEntries:
        # A nominally open bar may be frozen and empty in the original.
        start = end * 4 if contract.keepLead and r == "upper" else stop
        editable = any(rules.get(r, {}).get(t, True) for t in range(start, end * 4, 4))
        if r in silent or (src and not editable and not fixed[r]):
            raise RequestIssue(f"{TRACK_NAMES[r]}必须出现与静音或保留要求冲突，请调整范围或取消其中一项。")
    if silent == set(ROLES):
        raise RequestIssue("全曲所有轨道均静音，请取消至少一轨的禁用。")
    return rules


def bar_of(note):
    return int(note[1] // 4) + 1


def curves(windows, bars, tension=None):
    result = [(1, bars, tension)] if tension else []
    for scope, curve in windows:
        if not isinstance(scope, str) or curve not in CURVES:
            raise RequestIssue("无效的张力范围或曲线。")
        if m := re.fullmatch(r"第?([0-9]{1,2})(?:[-~至到–—]第?([0-9]{1,2}))?小节", scope):
            a, b = int(m[1]), int(m[2] or m[1])
        elif m := re.fullmatch(r"(前|后|最后)([0-9]{1,2})小节", scope):
            n = int(m[2])
            a, b = (1, n) if m[1] == "前" else (bars - n + 1, bars)
        elif scope in ("前半段", "后半段"):
            a, b = (1, bars // 2) if scope == "前半段" else (bars // 2 + 1, bars)
        else:
            raise RequestIssue("请用小节范围指定张力变化。")
        if not 1 <= a <= b <= bars:
            raise RequestIssue(f"「{scope}{curve}」超出曲长，请修改小节范围。")
        for lo, hi, other in result:
            if other != curve and max(lo, a) <= min(hi, b):
                raise RequestIssue(f"第{max(lo,a)}–{min(hi,b)}小节「{other}」与「{curve}」冲突，"
                                   "请错开范围或拒绝一项。")
        result.append((a, b, curve))
    return result


def _locks(src, score):
    """Index IDs once, even when every note in a large project is locked."""
    def records(doc):
        return Counter((x["id"], x["field"], x["value"]) for x in doc["locks"])

    before, after = records(src), records(score)
    if not before and not after:
        return
    changed = {key for key, _, _ in (before - after) | (after - before)}
    locked = {key for key, _, _ in before}
    ids = Counter(n[0] for r in ROLES for n in score[r])
    for r in ROLES:
        actual = {n[0]: n for n in score[r]}
        for n in src[r]:
            key = n[0]
            if key not in locked:
                continue
            at = bar_of(n)
            ok = (actual.get(key) == n and ids[key] == 1 and key not in changed
                  and n[1] + n[2] <= score["lengthQN"] + 1e-9)
            yield Check("lock", r, at, at, "project", f"{TRACK_NAMES[r]}锁定音 {key}",
                        "" if ok else f"第{at}小节锁定音或锁定记录已改变，请恢复原轨。")
    if changed - locked:
        yield Check("lock", "score", 1, score["lengthQN"] // 4, "project",
                    "工程锁定记录", "请移除新增的锁定记录。")


def inspect(contract, src, score, bpm=None):
    """Report every requirement against the assembled score, never the plan."""
    end = score["lengthQN"] // 4
    origins = dict(contract.origins)

    def row(kind, target, first, last, key, label, problem=""):
        return Check(kind, target, first, last, origins.get(key, "explicit"), label, problem)

    if contract.bpm is not None and bpm is not None:
        yield row("range", "bpm", 1, end, "bpm", f"速度 {contract.bpm} BPM",
                  "" if bpm == contract.bpm else f"实际为 {bpm} BPM，请恢复确认的速度。")
    if contract.totalBars:
        label = f"全曲 {contract.totalBars} 小节"
        ok = score["lengthQN"] == contract.totalBars * 4 and len(score["harmony"]) == contract.totalBars
        yield row("range", "score", 1, contract.totalBars, "bars", label,
                  "" if ok else f"实际长度或和声表不符（{end} 小节），请调整总长。")
    start = 0
    for i, (name, size) in enumerate(contract.sections):
        part = score["sections"][i] if i < len(score["sections"]) else {}
        ok = (part.get("name"), part.get("startQN"), part.get("endQN")) == (
            name, start * 4, (start + size) * 4)
        if i == len(contract.sections) - 1:
            ok = ok and len(score["sections"]) == i + 1
        yield row("range", "sections", start + 1, start + size, "sections",
                  f"段落「{name}」{size} 小节",
                  "" if ok else f"第{start + 1}小节起应为「{name}」{size}小节，请按段落表调整。")
        start += size

    for role, at in contract.requiredEntries:
        name = TRACK_NAMES[role]
        first = min((bar_of(n) for n in score[role]), default=None)
        when = f"第{at}小节首次进入" if at else "全曲至少发声一次"
        actual = f"实际在第{first}小节起音" if first else "全曲未发声"
        key = cue_key((role, "enter", at) if at else (role, "required", ""))
        yield row("require", role, at or 1, at or end, key, name + when,
                  "" if first and at in (None, first) else
                  f"{name}应{when}，{actual}。请调整首次起音或取消要求。")

    try:
        for w in windows(contract, end, score["sections"]):
            if w.key.startswith(f"cues:{w.role}:enter:"):
                continue  # Exact first attack checked above, including silence before it.
            note = next((n for n in score[w.role] if w.overlaps(n)), None)
            problem = ""
            if w.play and not note:
                problem = f"第{w.first}–{w.last}小节未发声，请补入音符或修改范围。"
            elif not w.play and note:
                problem = f"{TRACK_NAMES[w.role]}第{max(w.first, bar_of(note))}小节仍发声，请移除或缩短音符。"
            yield row("require" if w.play else "forbid", w.role, w.first, w.last,
                      w.key, w.label, problem)
    except RequestIssue as exc:
        yield row("range", "score", 1, end, "sections", "进出范围", str(exc))

    if contract.noDrumsFirstBars and not any(r == "drums" and op in ("enter", "muteFirst")
                                            for r, op, _ in contract.cues):
        count = contract.noDrumsFirstBars
        yield row("forbid", "drums", 1, count, "noDrumsFirstBars", f"鼓组前{count}小节静音",
                  "请移除这段的鼓组音符。" if any(n[1] < 4 * count for n in score["drums"]) else "")

    stop = contract.preserveFirstBars * 4
    for role in ROLES:
        lead = role == "upper" and contract.keepLead
        if lead or stop:
            before, after = ([n for n in d[role] if lead or n[1] < stop] for d in (src, score))
            diff = next((a or b for a, b in zip_longest(before, after) if a != b), None)
            if diff is None:
                diff = next((n for n in before if n[1] + n[2] > score["lengthQN"] + 1e-9), None)
            at = bar_of(diff) if diff else 1
            yield row("lock", role, 1, end if lead else stop // 4,
                      "keepLead" if lead else "preserveFirstBars",
                      "保留主旋律" if lead else "保留开头 · " + TRACK_NAMES[role],
                      "" if diff is None
                      else f"{TRACK_NAMES[role]}第{at}小节保护内容不符，请恢复原轨或增加曲长。")
    if stop:
        ok = (stop <= min(src["lengthQN"], score["lengthQN"]) and
              src["harmony"][:stop // 4] == score["harmony"][:stop // 4])
        yield row("lock", "harmony", 1, stop // 4, "preserveFirstBars", "保留开头和声",
                  "" if ok else "请恢复原和声并检查保护范围。")
        if contract.totalBars and contract.totalBars * 4 > stop:
            yield row("require", "score", stop // 4 + 1, end, "preserveFirstBars", "续写",
                      "" if any(n[1] >= stop for r in ROLES for n in score[r]) else "请在保护范围之后加入音符。")

    yield from _locks(src, score)
    if contract.requireLastBar:
        ok = any(n[1] + n[2] > score["lengthQN"] - 4 for r in ROLES for n in score[r])
        yield row("require", "score", end, end, "requireLastBar", "写满末小节",
                  "" if ok else f"第{end}小节静音，请补入音符或取消写满。")
    if contract.singleLine:
        active = [score[r] for r in ROLES if score[r]]
        ok = len(active) == 1 and all(a[1]+a[2] <= b[1]+1e-9 for a, b in zip(active[0], active[0][1:]))
        yield row("range", "score", 1, end, "singleLine", "全曲单声部",
                  "" if ok else "请只保留一条不重叠的旋律。")
    try:
        for (scope, _), (first, last, curve) in zip(
            contract.tensionWindows, curves(contract.tensionWindows, end)
        ):
            yield row("preference", "tension", first, last, "curve:" + scope, curve)
    except RequestIssue as exc:
        yield row("range", "tension", 1, end, "tension", "张力范围", str(exc))
    for key, label, first, last in contract.preferences:
        yield row("preference", key, first, last or end, key, label)
