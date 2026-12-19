"""Immutable user boundaries. This module never composes notes."""

import re
from dataclasses import dataclass, asdict, replace
from copy import deepcopy
from fractions import Fraction
from performance import PPQ
from session import ROLES

NUM = r"[0-9零一二两三四五六七八九十]+"


def number(s):
    if s.isdecimal():
        return int(s)
    tens, sep, ones = s.replace("两", "二").partition("十")

    def digit(t, default):
        return "零一二三四五六七八九".index(t) if t else default

    return digit(tens, 1) * 10 + digit(ones, 0) if sep else digit(tens, 0)


def time_qn(x):
    if type(x) not in (int, float, str) or len(str(x)) > 24:
        raise ValueError("time in quarter notes")
    try:
        y = float(Fraction(x)) if isinstance(x, str) else x
    except (ZeroDivisionError, ValueError, OverflowError):
        raise ValueError("invalid time fraction") from None
    # Preserve decimal approximations of triplets accepted by older projects.
    if not 0 <= y <= 256 or abs(round(y * PPQ) - y * PPQ) > 0.0004:
        raise ValueError(f"grid: use multiples of 1/{PPQ} beat")
    return round(y * PPQ) / PPQ


def event(row):
    t, d, p, v = row
    if type(p) != int or type(v) != int or not 36 <= p <= 84 or not 1 <= v <= 127:
        raise ValueError("pitch 36..84, velocity 1..127")
    duration = time_qn(d)
    if not duration:
        raise ValueError("duration must be positive")
    return [time_qn(t), duration, p, v]


@dataclass(frozen=True)
class Contract:
    totalBars: int | None = None
    preserveFirstBars: int = 0
    forbidden: tuple = ()
    singleLine: bool = False
    keepLead: bool = False
    noDrumsFirstBars: int = 0
    requireLastBar: bool = False

    def packet(self):
        return asdict(self)

    def merge(self, suggestion):
        if not suggestion:
            return self
        if not isinstance(suggestion, dict):
            raise ValueError("constraints object required")
        total = suggestion.get("totalBars")
        first = suggestion.get("preserveFirstBars", 0)
        banned = suggestion.get("forbidden", [])
        if not isinstance(banned, list) or any(r not in ROLES for r in banned):
            raise ValueError("unknown forbidden track")
        if total is not None and (type(total) != int or not 4 <= total <= 64):
            raise ValueError("invalid totalBars")
        if type(first) != int or not 0 <= first <= 64:
            raise ValueError("invalid preserveFirstBars")
        if total and self.totalBars and total != self.totalBars:
            raise ValueError("respect user totalBars")
        return replace(
            self,
            totalBars=self.totalBars or total,
            preserveFirstBars=max(first, self.preserveFirstBars),
            forbidden=tuple(sorted(set(banned) | set(self.forbidden))),
        )

    def restore(self, src, d):
        stop = self.preserveFirstBars * 4
        if stop > min(src["lengthQN"], d["lengthQN"]):
            raise ValueError("protected region exceeds project")
        for r in ROLES:
            all_lead = self.keepLead and r == "upper"
            if not stop and not all_lead:
                continue
            before = [x for x in src[r] if all_lead or x[1] < stop]
            supplied = [x for x in d[r] if all_lead or x[1] < stop]
            if supplied and [x[1:] for x in supplied] != [x[1:] for x in before]:
                raise ValueError(
                    f"protected {r}: omit all protected events and submit continuation only"
                )
            d[r] = deepcopy(before) + [x for x in d[r] if not all_lead and x[1] >= stop]
        d["harmony"][: self.preserveFirstBars] = src["harmony"][
            : self.preserveFirstBars
        ]

    def verify(self, src, d):
        if self.totalBars is not None and d["lengthQN"] != self.totalBars * 4:
            raise ValueError(f"expected {self.totalBars} bars, got {d['lengthQN']//4}")
        stop = self.preserveFirstBars * 4
        for r in ROLES:
            if r in self.forbidden and d[r]:
                raise ValueError(f"remove forbidden track {r}")
            if self.keepLead and r == "upper" and src[r] != d[r]:
                raise ValueError("lead must stay unchanged")
            if stop and [n for n in src[r] if n[1] < stop] != [
                n for n in d[r] if n[1] < stop
            ]:
                raise ValueError(f"changed protected prefix on {r}")
        if (
            stop
            and d["harmony"][: self.preserveFirstBars]
            != src["harmony"][: self.preserveFirstBars]
        ):
            raise ValueError("harmony changed in protected region")
        if (
            stop
            and self.totalBars
            and self.totalBars * 4 > stop
            and not any(x[1] >= stop for r in ROLES for x in d[r])
        ):
            raise ValueError("continuation is empty")
        if self.noDrumsFirstBars and any(
            n[1] < 4 * self.noDrumsFirstBars for n in d["drums"]
        ):
            raise ValueError(f"no drums before bar {self.noDrumsFirstBars+1}")
        if self.requireLastBar and not any(
            n[1] + n[2] > d["lengthQN"] - 4 for r in ROLES for n in d[r]
        ):
            raise ValueError("last bar entirely silent despite explicit fill request")
        if self.singleLine:
            active = [d[r] for r in ROLES if d[r]]
            if len(active) != 1 or any(
                a[1] + a[2] > b[1] + 1e-9 for a, b in zip(active[0], active[0][1:])
            ):
                raise ValueError("use one monophonic line")


def from_request(text):
    q = re.sub(r"\s+", "", text)
    prefix = re.search(
        rf"(?:保留|锁定|保持|别动|不改|不要动)(?:原来的|我的)?前({NUM})小节|前({NUM})小节(?:原样|不变|别动|不动|不改|保持|保留|不要改)",
        q,
    )
    first = number(prefix[1] or prefix[2]) if prefix else 0
    length = re.search(
        rf"(?:写满|写成|续到|写到|续成|扩到|扩展到|总长|总共|共计|一共|总计|全曲|整首|(?<!续)写(?:一首|一段|个)?|生成(?:一首|一段)?|^|[，。；,])(?:为|共|要)?({NUM})小节(?!后|前|开始|内|处)",
        q,
    )
    total = number(length[1]) if length else None
    extra = re.search(rf"(?:续写|再写|接着写|延长)({NUM})小节", q)
    if total is None and first and extra:
        total = first + number(extra[1])
    fill = bool(re.search(r"写满|填满", q)) and not re.search(
        r"休止|留白|静默|空出|静音|空一|不发声", q
    )
    banned = set()
    no_drums = r"(?:无|没有|不要|别|不|禁用|去掉|移除|禁止)(?:加|用|要|加入|任何|出现|再|有|打)*鼓|no\s*drums?"
    intro = 0
    for part in re.split(r"[，。；,;]", q):
        if not re.search(no_drums, part, re.I):
            continue
        early = re.search(rf"前({NUM})小节", part)
        if early:
            intro = max(intro, number(early[1]))
        elif not re.search(r"第.+小节|前奏|尾声|主歌|副歌", part):
            banned.add("drums")
    if re.search(r"只(?:要|用|留|许)鼓(?:组|点)?(?:[，。；,]|$)", q):
        banned.update(set(ROLES) - {"drums"})
    if re.search(
        r"(?:^|只许|只要|只用|仅用|写一首|全曲|全程|[，。；,]|(?<!前)(?<!第)[0-9〇一二三四五六七八九十]小节的?)钢琴独奏(?:[，。；,]|$)",
        q,
    ):
        banned.update(set(ROLES) - {"upper", "keys"})
    single = bool(re.search(r"只(?:给|要|留|写|用)一条(?:主)?旋律|全曲单声部", q))
    if single:
        banned.add("drums")
    return Contract(
        total,
        first,
        tuple(sorted(banned)),
        single,
        bool(re.search(r"保留主旋律|主旋律(?:完全)?不变", q)),
        intro,
        fill,
    )


def last_delay(doc, role, span, ids, text):
    if not re.fullmatch(
        r"(?:请)?(?:只)?(?:把|让)?(?:第"
        + NUM
        + r"小节(?:的)?)?(?:最后(?:一[个颗]?)?(?:音符|音)|末音)(?:的起音)?(?:往后移|晚|推迟|延后)(?:半|0\.5)拍[。！]?",
        re.sub(r"\s+", "", text),
    ):
        return None
    a, b = span
    result = deepcopy(doc)
    target = [n for n in result[role] if n[0] in ids]
    bar = re.search(rf"第({NUM})小节", text)
    if bar:
        at = (number(bar[1]) - 1) * 4
        target = [n for n in target if at <= n[1] < at + 4]
    if not target:
        raise ValueError("no selected note in that bar")
    n = target[-1]
    if sum(x[1] == n[1] for x in target) > 1:
        raise ValueError("select one note of the chord")
    if any(x["id"] == n[0] for x in doc["locks"]):
        raise ValueError("locked event")
    if not a <= n[1] < n[1] + n[2] + 0.5 <= b + 1e-9:
        raise ValueError("not enough room in selection")
    start, duration = round(n[1] * PPQ) + PPQ // 2, round(n[2] * PPQ)
    n[1] = start / PPQ
    if any(
        x is not n and x[3] == n[3] and round(x[1] * PPQ) < start + duration
        and start < round((x[1] + x[2]) * PPQ)
        for x in result[role]
    ):
        raise ValueError("overlap")
    result[role].sort(key=lambda x: x[1])
    return result
