"""Fail closed on invalid data. Musical advice is always optional."""

from bisect import bisect_left, bisect_right
from copy import deepcopy
from dataclasses import dataclass

import projects
from arrangement import CHORDS, LABELS
from performance import PPQ
from session import ROLES, RequestIssue, review
from variation_generator import grid, protected_notes


@dataclass(frozen=True)
class Advice:
    role: str
    event: str
    beat: float
    pitch: int
    text: str
    suggested: int | None


@dataclass(frozen=True)
class Validation:
    errors: tuple = ()
    advice: tuple = ()
    verdict: str = "unchecked"

    @property
    def ok(self):
        return not self.errors and self.verdict in ("pass", "advisory")


def data_error(base, score, intent):
    if base["locks"] != score.get("locks"):
        return "音符锁已发生变化，请恢复原版。"
    try:
        projects.validate(
            dict(
                schema=projects.SCHEMA,
                score=deepcopy(score),
                bpm=intent.bpm,
                modern=intent.modern,
                control=0,
                loop=False,
                mute=[False] * len(ROLES),
            )
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return "音符时间、音高、重叠或锁定数据有误。请重新选择来源。"
    if grid(score) != (intent.grid or grid(base)):
        return "长度、段落或和声计划不一致，请重新选择来源。"
    if not 0 <= intent.span[0] < intent.span[1] <= score["lengthQN"]:
        return "选区超出工程范围。"
    for role, name in zip(ROLES, LABELS, strict=True):
        if role not in intent.tracks and score[role] != base[role]:
            return f"{name}受保护，不能修改。"
        if sorted(protected_notes(score, intent, role)) != sorted(
            protected_notes(base, intent, role)
        ):
            return f"{name}有锁定音或选区外音符被改动。"
    return ""


def suggestions(base, score, intent, report):
    """Check sustaining notes too. Restrict advice to the auditioned interval."""
    a, b = intent.span
    changed = {r for r in ROLES if base[r] != score[r]}
    warnings = {
        f.get("id"): f
        for f in report["findings"]
        if f["status"] == "warning" and f.get("id")
    }
    locked = {lock["id"] for lock in score["locks"]}
    # These three tracks are validated as monophonic. Both boundary lists are
    # sorted, so exact 480-PPQ overlap queries need no per-tick lookup table.
    sounding = {
        r: ([round(n[1] * PPQ) for n in score[r]],
            [round((n[1] + n[2]) * PPQ) for n in score[r]])
        for r in ("upper", "lower", "bass")
    }
    result = []
    for role, name in zip(ROLES[:-1], LABELS[:-1], strict=True):
        if (
            not changed.intersection((role, "upper", "keys", "bass", "lower"))
            and base["harmony"] == score["harmony"]
        ):
            continue
        for ident, t, d, p, _, _ in score[role]:
            if t + d <= a or t >= b:
                continue
            start, stop = round(max(t, a) * PPQ), round(min(t + d, b) * PPQ)
            if start >= stop:
                continue

            def pitches(r):
                starts, ends = sounding[r]
                first, last = bisect_right(ends, start), bisect_left(starts, stop)
                return {n[3] for n in score[r][first:last]}

            melody = pitches("upper")
            floor = pitches("bass")
            chord = score["harmony"][int(t // 4)]
            tones = {x % 12 for x in CHORDS[chord][1]} if chord in CHORDS else set()
            message = ""
            expected = None
            priority = 0
            if (
                role != "upper"
                and any(abs(p - m) in (1, 11, 13) for m in melody)
                and d >= 0.5
            ):
                message = f"{name}与主旋律靠得很近，可能有摩擦。"
            elif role == "lower" and melody and p >= min(melody):
                message = "对位越过主旋律，可能盖住旋律。"
            elif role == "bass" and pitches("lower") and p >= min(pitches("lower")):
                message = "贝斯进入对位音区，低音可能不清楚。"
            elif (
                role in ("keys", "bass", "pluck")
                and tones and p % 12 not in tones
                and (d >= 1 or t % 4 == 0)
            ):
                message = f"{name}与本小节的和弦不一致。"
                priority = 1
            elif role in changed and ident in warnings:
                warning = warnings[ident]
                expected = warning.get("actual", {}).get("expected")
                if warning["rule"] == "harmony.tendency" and type(expected) is int:
                    message = f"{name}的接法不常见，可以换一个音试试。"
                elif warning["rule"] == "orchestration.range":
                    message = f"{name}超出了常用演奏音区。"
                priority = 2
            if not message:
                continue
            candidate = None
            if (
                role in intent.tracks
                and ident not in locked
                and max(a, intent.controls.preserveFirstBars * 4) <= t < t + d <= b
                and not intent.exact
            ):
                options = [
                    x
                    for x in range(max(36, p - 12), min(84, p + 12) + 1)
                    if x != p
                    and x % 12 in tones
                    and (
                        role == "upper"
                        or all(abs(x - m) not in (1, 11, 13) for m in melody)
                    )
                    and (
                        role != "lower"
                        or (all(x < m for m in melody) and all(x > k for k in floor))
                    )
                    and (role != "bass" or all(x < m for m in pitches("lower")))
                    and (
                        role != "keys"
                        or all(
                            n[3] != x or n[1] + n[2] <= t or n[1] >= t + d
                            for n in score[role]
                        )
                    )
                ]
                if options:
                    if expected is None:
                        candidate = min(options, key=lambda x: abs(x - p))
                    elif expected in options:
                        candidate = expected
            result.append(
                (
                    priority,
                    candidate is None,
                    Advice(role, ident, max(t, a), p, message, candidate),
                )
            )
    return tuple(v[2] for v in sorted(result, key=lambda v: (v[0], v[1], v[2].beat)))


def check(base, score, intent):
    error = data_error(base, score, intent)
    if error:
        return Validation((error,))
    errors = tuple(c.describe() for c in intent.contract.checks(base, score, bpm=intent.bpm)
                   if c.problem)
    if errors:
        return Validation(errors)
    try:
        report = review(score, intent.modern)
        if report.get("verdict") not in ("pass", "advisory"):
            return Validation(("乐谱未通过规则检查，请重新选择来源。",),
                              verdict=report.get("verdict", "unknown"))
        return Validation((), suggestions(base, score, intent, report), report["verdict"])
    except RequestIssue as err:
        return Validation((str(err),))
    except Exception:
        return Validation(("音乐规则检查未完成，请重新选择后再试。",))
