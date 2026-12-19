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
import music_keywords
from performance import PPQ
from score_checks import Check
from session import ROLES, Rejected, RequestIssue, make_proposal


@dataclass(frozen=True)
class Selection:
    """Bind approval (including replay) to the exact reviewed local edit."""

    source: dict
    role: str
    replacement: list

    def checks(self, src, candidate, *, bpm=None):
        if src == self.source and candidate == dict(src, **{self.role: self.replacement}):
            return ()
        return (Check("lock", self.role, 1, self.source["lengthQN"] // 4, "project",
                      "选区保护", "选区或原稿已更改，请恢复已试听的版本。"),)

    def verify(self, src, candidate, *, bpm=None):
        checks = self.checks(src, candidate, bpm=bpm)
        if checks:
            raise ec.TrackIssue(checks[0].describe(), checks)
        return checks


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
    if "前半留白" in q:
        start += (stop - start + 1) // 2
        if start >= stop:
            raise RequestIssue("请至少选择两格，给后半段留出起音位置。")
    center = dict(upper=69, lower=59, bass=43, keys=56, pluck=65, drums=42)[role]
    quiet = bool(re.search("柔|轻|弱|低力度|soft", q))
    sustain = "长音" in q and role != "drums"
    steps = (2*PPQ, 3*PPQ, 4*PPQ) if sustain else (PPQ, PPQ // 2, PPQ * 2)
    for i, step in enumerate(steps):
        ids = _ids(doc, role)
        notes = []
        for j, tick in enumerate(range(start, stop, step)):
            # Leave a breath instead of adding an isolated short attack to a pad.
            if sustain and notes and stop - tick < 2 * PPQ:
                break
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


def _swell(rows, rising):
    """Offer three dynamic ranges. Notes sharing an onset share its target level."""
    times = sorted({n[1] for n in rows})
    if len(times) < 2:
        raise RequestIssue("渐强或渐弱至少需要两个可改的起音位置。")
    middle = round(sum(n[4] for n in rows) / len(rows))
    for depth in (8, 14, 21):
        center = min(127-depth, max(1+depth, middle))
        slope = depth if rising else -depth
        level = {t: center + round(slope*(2*(t-times[0])/(times[-1]-times[0])-1))
                 for t in times}
        notes = [[*n[:4], level[n[1]], n[5]] for n in rows]
        yield notes, f"按起拍{'渐强' if rising else '渐弱'}，力度从 {level[times[0]]} 到 {level[times[-1]]}。"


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
    up = re.search("上行|向上进行|ascendingline", q)
    down = re.search("下行|向下进行|descendingline", q)
    if up or down:
        if (up and down) or role in ("drums", "keys") or len({n[1] for n in rows}) < 2:
            raise RequestIssue("请在旋律声部选择至少两个音，并指定一个方向。")
        pitches = sorted((n[3] for n in rows), reverse=bool(down))
        yield [[*n[:3], pitch, *n[4:]] for n, pitch in zip(rows, pitches)], (
            f"将选中的音高按{'下行' if down else '上行'}排列，保留起拍、时值和力度。"
        )
        return
    fixed = re.search(r"(力度|音高|velocity|pitch)(?:改|调|设)?(?:成|到|为|=)?(\d+)", q)
    if fixed:
        field = 4 if fixed[1] in ("力度", "velocity") else 3
        notes = deepcopy(rows)
        for n in notes:
            n[field] = int(fixed[2])
        yield notes, f"把选中音的{'力度' if field == 4 else '音高'}设为 {fixed[2]}。"
        return
    falling = re.search(r"渐弱|逐渐减弱|decrescendo|diminuendo", q)
    rising = re.search(r"渐强|逐渐加强|(?<!de)crescendo", q)
    if rising and falling:
        raise RequestIssue("请把渐强和渐弱分成两个选区分别试听。")
    if rising or falling:
        yield from _swell(rows, bool(rising))
        return
    if re.search(r"发展动机|动机发展|develop(?:the)?motif|motifdevelopment", q):
        if role in ("drums", "keys"):
            raise RequestIssue("请在旋律声部上选择需要发展的动机。")
        attacks = sorted({n[1] for n in rows})
        if len(attacks) < 3:
            raise RequestIssue("发展动机至少需要三个可改的起音位置。")
        head = [n for n in rows if n[1] < attacks[2]]
        tail = [n for n in rows if n[1] >= attacks[2]]
        for index in range(3):
            yield head + _retune(doc, role, tail, index), "保留前两次起音，后续旋律改用邻近和弦音。"
        return
    soft = re.search(r"柔|轻一|轻点|弱一|弱点|减弱|减轻|降低力度|soft|quiet", q)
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
    if re.search(r"长音|拉长|延长|连奏|legato", q):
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
    elif not re.search(r"变奏|改写|换个音|换音|改音|重新写|旋律|改编|改一下|修改|润色|variation|rewrite", q):
        raise RequestIssue("未识别局部改法，原谱已保留。试试「发展动机」「断奏」或「渐强」。")
    for index in range(3):
        yield _retune(doc, role, rows, index), (
            "沿用节奏和力度，换用邻近的和弦音。" if role != "drums" else "保留节奏，替换鼓组音色。"
        )


def _preserve(q):
    fields = {"音高": (3,), "力度": (4,), "节奏": (1, 2), "时值": (2,)}
    keep = set()
    prefix = r"(?:保留|保持|不要动|不要改(?:变)?|不改(?:变)?|别动)"
    names = "|".join(fields)

    def preserve_list(match):
        for name in re.findall(names, match[0]):
            keep.update(fields[name])
        return ""

    q = re.sub(rf"{prefix}(?:{names})(?:(?:和|与|及|，)(?:{names}))*", preserve_list, q)
    for field, columns in fields.items():
        pattern = rf"{field}(?:保持)?不变"
        if re.search(pattern, q):
            keep.update(columns)
            q = re.sub(pattern, "", q)
        if re.search(rf"只改{field}", q):
            keep.update({1, 2, 3, 4} - set(columns))
    return q.strip("，"), keep


def candidates(doc, request, role, span, block, modern, suggest=False):
    """Return checked, detached proposals. Empty explicit blocks are insertion-only."""
    a, b = span
    if role not in ROLES or not 0 <= a < b <= doc["lengthQN"]:
        raise RequestIssue("请重新选择轨道和时间范围。")
    q, keep = _preserve(intent.normalize(request))
    if not q and not suggest:
        raise RequestIssue("请输入修改要求。")
    if re.search(r"不|禁止|别|避免|勿|without|don['’]?t|donot|^no(?=crescendo|diminuendo|staccato)", q):
        raise RequestIssue("请锁定需要保留的音符，再选择要改写的部分。")
    # Share the vocabulary with the keyword panel and whole-score parser.
    for hit in reversed(tuple(music_keywords.scan(q))):
        if hit.id in ("dynamics.crescendo", "dynamics.decrescendo"):
            q = q[:hit.start] + music_keywords.BY_ID[hit.id].zh + q[hit.end:]
    if re.search("渐慢|渐快|ritardando|rallentando|accelerando|改变速度|改速度", q):
        raise RequestIssue("工程使用固定速度，选区内暂不支持改变速度。")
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
    if not rows and re.search("移|逆行|倒影|删除|静音|最后|末音|升高|降低|第.+音|推迟|提前|延后|缩短|"
                              "渐强|渐弱|crescendo|diminuendo|断奏|staccato|发展动机|动机发展|motif", q):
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
