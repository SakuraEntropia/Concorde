"""Legal alternatives for the MIDI model. No provider, GUI or score state here."""

from copy import deepcopy
from dataclasses import dataclass
from itertools import count
import re

from arrangement import CHORDS
from assistant_engine import Edit
import deepseek
import edit_contract as ec
import intent
from performance import PPQ
from session import ROLES, Rejected, RequestIssue, make_proposal


@dataclass(frozen=True)
class Selection:
    """Bind approval (including replay) to the exact reviewed local edit."""

    source: dict
    role: str
    replacement: list

    def verify(self, src, candidate):
        if src != self.source or candidate != dict(
            src, **{self.role: self.replacement}
        ):
            raise ValueError("selection or protected score changed")


def _tick(qn):
    return round(qn * PPQ)


def _ids(doc, role):
    existing = {n[0] for r in ROLES for n in doc[r]}
    for i in count():
        key = f"midi-{role}-{i}"
        if key not in existing:
            yield key


def _tones(doc, role, at, center):
    if role == "drums":
        return [36, 38, 42, 46]
    _, tones = CHORDS.get(doc["harmony"][int(at // 4)], (0, (0, 2, 4, 5, 7, 9, 11)))
    pcs = {p % 12 for p in tones}
    return sorted(
        (n for n in range(36, 85) if n % 12 in pcs), key=lambda n: abs(n - center)
    )


def _insert(doc, role, span, q):
    start, stop = map(_tick, span)
    center = dict(upper=69, lower=59, bass=43, keys=56, pluck=65, drums=42)[role]
    quiet = bool(re.search("柔|轻|弱|soft", q))
    for i, step in enumerate((PPQ, PPQ // 2, PPQ * 2)):
        ids = _ids(doc, role)
        notes = []
        for j, tick in enumerate(range(start, stop, step)):
            pitches = _tones(doc, role, tick / PPQ, center)
            pitch = pitches[(j + i) % 3 if tick % (4 * PPQ) else 0]
            velocity = (54 if quiet else 76) - (j % 4) * 3
            duration = min(stop - tick, step, PPQ // 4 if role == "drums" else step)
            notes.append([next(ids), tick / PPQ, duration / PPQ, pitch, velocity, 0])
        yield notes, f"在空白选区补入 {len(notes)} 个音，间隔 {step / PPQ:g} 拍。"


def _dynamics(rows, amount):
    return [[*n[:4], max(1, min(127, n[4] + amount)), n[5]] for n in rows]


def _shorter(rows, ratio):
    return [[*n[:2], max(1, round(_tick(n[2]) * ratio)) / PPQ, *n[3:]] for n in rows]


def _transpose(q):
    q = re.sub(rf"({ec.NUM})个?(?=八度|全音)", lambda m: str(ec.number(m[1])), q)
    match = re.search(r"(上移|升高|下移|降低|升|降|提高音区|transpose)([+-]?\d+)?(个?半音|全音|八度)?", q)
    if match is None:
        return None
    verb, number, unit = match.groups()
    if verb in ("升", "降") and not (number or unit):
        return None
    if re.match(r"[.\d]|[一二三四五六七八九]?度|个?拍", q[match.end() :]):
        raise RequestIssue("请用半音数指定移调距离。")
    step = int(number or 1) * {"八度": 12, "全音": 2}.get(unit, 1)
    return -abs(step) if verb in ("下移", "降低", "降") else step


def _narrow(rows, q):
    """Choose a requested last/ordinal note *before* filtering locked rows."""
    bar = re.search(r"第(\d+)小节", q)
    if bar:
        start = (int(bar[1]) - 1) * 4
        rows = [n for n in rows if start <= n[1] < start + 4]
        if not rows:
            raise RequestIssue("指定小节内没有选中的音符。")
    ordinal = re.search(rf"第({ec.NUM})[个颗]?音", q)
    if ordinal:
        index = ec.number(ordinal[1]) - 1
    elif re.search("最后(?:一[个颗]?)?音|末音|尾音", q):
        index = len(rows) - 1
    else:
        return rows
    if not 0 <= index < len(rows):
        raise RequestIssue("选区中没有指定的音符。")
    if sum(n[1] == rows[index][1] for n in rows) > 1:
        raise RequestIssue("和弦含多个同时起奏的音，请单独选中要改的音。")
    return [rows[index]]


def _retune(doc, role, rows, index):
    """Keep simultaneous voices distinct, including unselected chord members."""
    moving = {n[0] for n in rows}
    fixed = (
        [n for n in doc[role] if n[0] not in moving]
        if role in ("keys", "drums")
        else []
    )
    ends = {}
    notes = deepcopy(rows)
    for n in notes:
        at, stop = _tick(n[1]), _tick(n[1] + n[2])
        reserved = {
            x[3] for x in fixed if _tick(x[1]) < stop and at < _tick(x[1] + x[2])
        }
        choices = [
            p
            for p in _tones(doc, role, n[1], n[3])
            if p != n[3] and p not in reserved and ends.get(p, 0) <= at
        ]
        if choices:
            n[3] = choices[index % len(choices)]
        ends[n[3]] = stop
    return notes


def _variants(doc, q, role, span, rows, modern, suggest):
    ids = {n[0] for n in rows}
    shift = re.search(r"(推迟|延后|往后移|提前|提早|往前移|晚|延长|缩短)(\d+)(?:ticks?|格|/480拍)", q, re.I)
    if shift:
        verb, amount = shift[1], int(shift[2])
        delta = amount * (-1 if verb in ("提前", "提早", "往前移", "缩短") else 1)
        field = 2 if verb in ("延长", "缩短") else 1
        notes = deepcopy(rows)
        for n in notes:
            n[field] = (_tick(n[field]) + delta) / PPQ
        yield notes, f"{verb} {amount} tick，保留音高和力度。"
        return
    last = ec.last_delay(doc, role, span, ids, q)
    if last is not None:
        yield [n for n in last[role] if n[0] in ids], "仅把末音推迟半拍，保留时值和力度。"
        return
    if re.search(r"晚.{0,5}拍|推迟|延后|往后移|提早|提前|往前移", q):
        raise RequestIssue("目前可以指定「只把最后一个音晚半拍」。请留出半拍空隙。")
    if re.search(r"删除|删掉|静音|清空|全部休止|remove|mute", q):
        yield [], f"移除选中的 {len(rows)} 个音，留出休止。"
        return
    if re.search(r"倒影|模仿|复调|最高点|摩擦|小二度|canon|imitate|invert", q):
        result, target, summary, _ = make_proposal(doc, q, role, span, modern)
        if target != role or any(
            a != b and a[0] not in ids for a, b in zip(doc[role], result[role])
        ):
            raise RequestIssue("请在第二轨选中可修改的回答音。")
        yield [n for n in result[role] if n[0] in ids], summary
        return
    if re.search(r"逆行|反转|reverse|retrograde", q):
        yield [
            [*n[:3], p[3], *n[4:]] for n, p in zip(rows, reversed(rows))
        ], "逆行选中音高，保留节奏与力度。"
        return
    fixed = re.search(r"(力度|音高|velocity|pitch)(?:改|调|设)?(?:成|到|为|=)?(\d+)", q)
    if fixed:
        field = 4 if fixed[1] in ("力度", "velocity") else 3
        notes = deepcopy(rows)
        for n in notes:
            n[field] = int(fixed[2])
        yield notes, f"把选中音的{'力度' if field == 4 else '音高'}设为 {fixed[2]}。"
        return
    soft = re.search(r"柔|轻一|轻点|弱一|弱点|减弱|降低力度|soft|quiet", q)
    loud = re.search(r"加强|有力|强一|响一|重一|提高力度|loud", q)
    if soft or loud:
        for delta in (6, 12, 20):
            yield _dynamics(rows, -delta if soft else delta), (
                f"把力度{'降低' if soft else '提高'}约 {delta}，保持音高和节奏。"
            )
        return
    step = _transpose(q)
    if step is not None:
        yield [[*n[:3], n[3] + step, *n[4:]] for n in rows], f"移调 {step:+d} 半音，保留节奏和力度。"
        return
    if re.search(r"简化|稀疏|疏一|少一|减少|只在转折处", q):
        for stride in (2, 3, 4):
            yield rows[::stride], f"每组 {stride} 个音保留第一个，给其余声部留出空间。"
        return
    if re.search(r"密一|密集|加密|更多|多一|增加音|加花|细分", q):
        for skip in (1, 2, 3):
            new, names = [], _ids(doc, role)
            for i, note in enumerate(rows):
                n = note.copy()
                new.append(n)
                length = _tick(n[2])
                if i % skip == 0 and length >= 2:
                    n[2] = (length // 2) / PPQ
                    new.append(
                        [
                            next(names),
                            (_tick(n[1]) + length // 2) / PPQ,
                            (length - length // 2) / PPQ,
                            n[3],
                            max(1, n[4] - 8),
                            0,
                        ]
                    )
            yield new, f"把 {len(new) - len(rows)} 个音分成两次起奏，第二次稍轻。"
        return
    if re.search(r"长音|拉长|延长|连奏", q):
        for limit in (1, 2, 4):
            notes = deepcopy(rows)
            for n in notes:
                stop = next((x[1] for x in doc[role] if x[1] > n[1]), span[1])
                room = _tick(min(stop, span[1])) - _tick(n[1])
                n[2] = max(n[2], min(room, _tick(n[2]) + limit * (PPQ // 2)) / PPQ)
            yield notes, f"沿用起拍，把音符向后延长至多 {limit / 2:g} 拍。"
        return
    if re.search(r"(?<!简)短|节奏感|换节奏|改节奏|改时值|跳音|留白|断奏|呼吸|停顿|staccato", q):
        for ratio in (0.5, 0.67, 0.83):
            yield _shorter(rows, ratio), f"时值约缩至 {ratio:.0%}，在起音之间留出空隙。"
        return
    if "只改力度" in q:
        for amount in (-10, 6, -4):
            yield _dynamics(rows, amount), f"仅调整选中音的力度，变化约 {amount:+d}。"
        return
    if suggest or "建议" in q:
        yield _dynamics(rows, -10), "选中声部放轻一些，给其他声部留出空间。"
        yield _shorter(rows, 0.75), "略缩短音符，给下一次起奏留出呼吸。"
    for index in range(3):
        yield _retune(doc, role, rows, index), (
            "沿用节奏和力度，换用邻近的和弦音。" if role != "drums" else "保留节奏，替换鼓组音色。"
        )


def _preserve(q):
    fields = {"音高": (3,), "力度": (4,), "节奏": (1, 2), "时值": (2,)}
    keep = set()
    q = re.sub(r"(保留|保持|不要动|不改|别动)(音高|力度|节奏|时值)(?:和|及|，)(?=音高|力度|节奏|时值)", r"\1\2，\1", q)
    for field, columns in fields.items():
        pattern = rf"(?:保留|保持|不要动|不改|别动){field}|{field}(?:保持)?不变"
        if re.search(pattern, q):
            keep.update(columns)
            q = re.sub(pattern, "", q)
        if re.search(rf"只改{field}", q):
            keep.update({1, 2, 3, 4} - set(columns))
    return q, keep


def candidates(doc, request, role, span, block, modern, suggest=False):
    """Return checked, detached proposals. Empty explicit blocks are insertion-only."""
    a, b = span
    if role not in ROLES or not 0 <= a < b <= doc["lengthQN"]:
        raise RequestIssue("请重新选择轨道和时间范围。")
    q, keep = _preserve(intent.normalize(request))
    if not q and not suggest:
        raise RequestIssue("请输入修改要求。")
    if re.search(r"不要|禁止|不许|别动|不改|保持不变", q):
        raise RequestIssue("请锁定需要保留的音符，再选择要改写的部分。")
    locked = {lock["id"] for lock in doc["locks"]}
    scoped = [
        n
        for n in doc[role]
        if a <= n[1] and n[1] + n[2] <= b + 1e-9 and (block is None or n[0] in block)
    ]
    rows = [n for n in scoped if not n[5] and n[0] not in locked]
    if block is not None and {n[0] for n in rows} != set(block):
        raise RequestIssue("选区内有锁定、连音、越界或已失效的音符。请重新选择。")
    if not rows and any(n[1] < b and n[1] + n[2] > a + 1e-9 for n in doc[role]):
        raise RequestIssue("选区中没有可改动的音符，跨界音符和锁定音已保留。")
    if not rows and re.search("移|逆行|倒影|删除|静音|最后|末音|升高|降低|第.+音|推迟|提前|延后|缩短", q):
        raise RequestIssue("请先选择要修改的音符。")
    before = deepcopy(doc)
    answers = []
    try:
        if rows:
            targets = _narrow(scoped, q)
            if targets != scoped:
                rows = [n for n in targets if not n[5] and n[0] not in locked]
                if not rows:
                    raise RequestIssue("指定的音符已受保护。")
        ids = {n[0] for n in rows}
        variants = (
            _variants(doc, q, role, span, rows, modern, suggest)
            if rows
            else _insert(doc, role, span, q)
        )
        for notes, summary in variants:
            if keep and (
                len(rows) != len(notes)
                or any(a[k] != b[k] for a, b in zip(rows, notes) for k in keep | {0})
            ):
                continue
            if not all(a <= n[1] < n[1] + n[2] <= b + 1e-9 for n in notes):
                continue
            # Keep unselected chord members in their original order, even at equal starts.
            new = {n[0]: n for n in notes}
            track = [
                new.pop(n[0], n) for n in doc[role] if n[0] not in ids or n[0] in new
            ]
            track.extend(new.values())
            track.sort(key=lambda n: n[1])
            if track == doc[role] or any(e.score[role] == track for e in answers):
                continue
            score = deepcopy(dict(doc, **{role: track}))
            ends = {}
            for _, t, duration, pitch, _, _ in track:
                if _tick(t) < ends.get(pitch, 0):
                    break
                ends[pitch] = _tick(t + duration)
            else:
                try:
                    deepseek.validate(score)
                except ValueError:
                    continue
                edit = Edit(score, role, summary)
                edit.contract = Selection(before, role, deepcopy(track))
                edit.contract.verify(doc, score)
                answers.append(edit)
    except Rejected as ex:
        raise RequestIssue(ex.hint) from None
    except RequestIssue:
        raise
    except ValueError:
        raise RequestIssue("请检查选区是否为改写留出了足够的时间和音域。") from None
    if not answers:
        raise RequestIssue("没有满足要求的改法，请检查音域、选区和重叠音符。")
    return answers
