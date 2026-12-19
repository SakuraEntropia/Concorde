"""Controllable phrase rhythm and register on a twelve-pulse quarter-note grid."""

from hashlib import blake2b
import re

from session import RequestIssue
import automation
from performance import PPQ
from music_keywords import PRESETS


DEFAULT = dict(curve=[], take=0, density=50, light=50, space=50, timing=0)


def clamp(x, a=0, b=100):
    return min(b, max(a, x))


def sample(line, x):
    pos = clamp(x, 0, 1) * (len(line) - 1)
    i = int(pos)
    return round(line[i] + (line[min(i + 1, len(line) - 1)] - line[i]) * (pos - i))


def invert_pitch(pitch, axis):
    return 2 * axis - pitch


def levels(doc, text, form, *, intent=None):
    knobs = {**DEFAULT, **doc.get("shape", {})}
    points = automation.enabled(doc, "tension")
    if points:
        knobs["curve"] = [automation.read(points, i / 64) for i in range(65)]
    line = knobs["curve"]
    if not line:
        line = next((v for k, v in PRESETS.items() if k in text), [])
    if intent is not None:
        for name in ("density", "light", "space", "timing"):
            value = getattr(intent, name)
            if value is not None:
                knobs[name] = value
    else:
        _legacy_knobs(text, knobs)
    count = form["lengthQN"] // 4
    windows = intent.curves(count) if intent and intent.tensionWindows else ()
    energy = []
    for s in form["sections"]:
        a, b = s["startQN"] // 4, s["endQN"] // 4
        for bar in range(a, b):
            pos = (bar - a + 1) / (b - a)
            if line:
                value = (
                    automation.read(points, bar / count)
                    if points
                    else sample(line, bar / (count - 1))
                )
            else:
                ramp = (
                    pos
                    if s["role"] in ("build", "layer", "develop")
                    else 1 - pos
                    if s["role"] in ("close", "dissolve")
                    else 1 - abs(pos - 0.65) * 2
                )
                value = s["energy"] + round((ramp - 0.5) * 18)
            if not knobs["curve"]:
                for first, last, curve in windows:
                    if first <= bar + 1 <= last:
                        value = sample(PRESETS[curve], (bar + 1 - first) / max(1, last - first))
            energy.append(clamp(value))
        if line or windows:
            s["energy"] = round(sum(energy[a:b]) / (b - a))
    return knobs, energy, bool(line or windows)


def _legacy_knobs(text, knobs):
    for key, up, down in (
        ("light", "明亮", "暗淡|阴暗|暗色"),
        ("space", "空旷|空间感|留白", "紧凑"),
        ("density", "密集|高密度", "稀疏|低密度"),
    ):
        if re.search(up, text):
            knobs[key] = 85
        if re.search(down, text):
            knobs[key] = 15
    if "紧张" in text:
        knobs["density"] = max(68, knobs["density"])
    for key, alias in [
        ("density", "密度"),
        ("space", "空间感|留白"),
        ("light", "明暗|亮度"),
        ("timing", "律动偏移"),
    ]:
        value = re.search(r"(?:" + alias + r")\s*[=:：]?\s*(\d+)", text)
        if value:
            if int(value[1]) > 100:
                raise RequestIssue("调节数值请使用 0 到 100。")
            knobs[key] = int(value[1])


def harmonize(chords, text, energy, span, knobs):
    """Write complete harmonic gestures within the permitted whole bars."""
    a, b = (span[0] + 3) // 4, span[1] // 4
    end = b
    changes = []
    if (
        knobs["curve"]
        and not any(k in text for k in ("转调", "副属", "借用", "重复"))
        and knobs["light"] >= 30
    ):
        # One harmonic arrival at a marked release, never stack changes on every peak.
        candidates = [
            j
            for j in range(a, b - 2)
            if energy[j] >= 75 and energy[j] - energy[j + 1] >= 18
        ]
        if candidates:
            j = max(candidates, key=lambda j: energy[j] - energy[j + 1])
            chords[j : j + 2] = ["D:7", "G:maj"]
    if "转调" in text:
        if b - a < 4:
            raise RequestIssue("转到 G 大调至少需要四个完整小节。")
        a0 = a + (b - a) // 2 - 1 if b - a >= 6 else a
        end = a0
        n = min(b - a0, 5)
        chords[a0 : a0 + n] = (
            ["D:7", "G:maj", "A:min7", "D:7", "G:maj"]
            if n == 5
            else ["G:maj", "A:min7", "D:7", "G:maj"]
        )
        changes.append([4 * a0, 4 * (a0 + n), "G:maj"])
        if b - a0 > n:
            # Close the modulation without flattening the remaining progression.
            stop = min(a0 + n + 2, b)
            chords[a0 + n : stop] = ["G:7", "C:maj"][-(stop - a0 - n) :]
    gestures = []
    if "副属" in text:
        gestures.append(["E:7", "A:min7"])
    if "借用" in text or knobs["light"] < 30:
        gestures.append(["F:min", "C:maj"])
    if end - a < 2 * len(gestures):
        if "借用" in text or "副属" in text:
            raise RequestIssue("和声变化需要更长的可改写片段。")
        gestures = []
    for i, gesture in enumerate(gestures):
        # Reserve a destination for every dominant and borrowed chord.
        last = end - 2 * (len(gestures) - i)
        at = max(range(a, last + 1), key=lambda j: energy[j] - energy[j + 1])
        chords[at : at + 2] = gesture
        a = at + 2
    return changes


# Signed durations in twelfths of a quarter. Negative spans are actual rests.
# A cell fills two beats. Its answering half can be exchanged independently.
LONG_SHORT = (18, 6)
SHORT_LONG = (6, 18)
CELLS = {
    "配乐": ((24,), LONG_SHORT, (12, -6, 6), (12, 6, 6), (6, 6, 6, 6)),
    "抒情": ((18, -6), (24,), (12, 12), (18, 6), (6, 6, 12)),
    "流行": ((12, -6, 6), SHORT_LONG, (12, 6, 6), (6, 6, 12), (6, 6, 6, 6)),
    "电子": (
        (6, -6, 6, -6),
        (6, 6, -6, 6),
        (6, 6, 6, 6),
        (6, 3, 3, 6, 6),
        (3, 3, 6, 3, 3, 6),
    ),
    "摇滚": ((12, 12), (6, 18), (12, 6, 6), (6, 6, 12), (6, 6, 6, 6)),
    "古典": ((24,), (12, 12), (12, 6, 6), (6, 6, 12), (6, 6, 6, 6)),
    "现代": ((24,), (12, 12), (6, 12, 6), (6, 6, 12), (6, 6, 6, 6)),
    "不限定类型": ((12, -12), (18, 6), (6, 12, 6), (12, 6, 6), (6, 6, 6, 6)),
}


def rhythm(genre, energy, knobs, text, bar, pos, ending, salt):
    cells = CELLS[genre]
    degree = clamp(
        round((energy + knobs["density"] - 50 - (knobs["space"] - 50) * 0.35) / 27),
        0,
        4,
    )
    first = cells[clamp(degree + (salt % 3) - 1, 0, 4)]
    second = cells[clamp(degree + ((salt // 3) % 3) - 1, 0, 4)]
    if "扩展" in text or "增值" in text:
        first = second = (24,)
    elif "缩减" in text or "减值" in text:
        first = second = (6, 6, 6, 6)
    sync = ("切分" in text or genre in ("流行", "摇滚", "电子")) and not any(
        w in text for w in ("不要切分", "不用切分", "整拍", "平直节奏")
    )
    if sync and (pos % 2 == 0 or "切分" in text):
        first = (first[:-1] if first[-1] == 6 else (12, 6)) + (18,)
        second = (6, 6) if energy >= 68 else (12,)
    if "三连音" in text and pos % 2 == 0:
        first = (4, 4, 4, 6, 18) if sync else (4, 4, 4, 12)
    if "弱起" in text and bar == 0:
        first = (-6,) + (
            (4, 4, 4, 18)
            if "三连音" in text and sync
            else (12, 18)
            if sync
            else (4, 4, 4, 6)
            if "三连音" in text
            else (6, 12)
        )
    seq = list(first + second)
    if any(k in text for k in ("整拍", "平直节奏", "不要切分", "不用切分")):
        seq = [12, 12, 12, 12]
    if "弱起" in text and bar == 0 and seq[0] > 0:
        seq[:1] = [-6, 6]
    if "休止" in text or (ending and ("呼吸" in text or knobs["space"] > 64)):
        # Leave a clean breath before the next phrase.
        if seq[-1] > 6:
            seq[-1] -= 6
            seq.append(-6)
        elif seq[-1] > 0:
            seq[-1] *= -1
    assert sum(map(abs, seq)) == 48
    return seq


def _film_cell(opening, source, at, chord, energy, shift):
    """Compress the supplied cell, allowing a breath before the next bar."""
    rows = [n for n in opening if source <= n[1] < source + 4]
    if len(rows) < 2 or any(n[5] or n[2] < 2/PPQ for n in rows):
        return []
    # A high seed plus two independent register lifts used to flatten the
    # contour against the MIDI ceiling. Transpose the cell as one unit.
    pcs = {v % 12 for v in chord}
    low = max(48 - n[3] for n in rows)
    high = min(81 - n[3] for n in rows)
    moves = [i for i in range(low, high + 1) if (rows[0][3] + i) % 12 in pcs]
    if not moves:
        return []
    move = min(moves, key=lambda i: abs(i - shift))
    result = []
    for i, (_, t, d, pitch, velocity, _) in enumerate(rows):
        start = round((t - rows[0][1]) * PPQ * .75)
        stop = round((min(t + d, source + 4) - rows[0][1]) * PPQ * .75)
        if stop <= start:
            return []
        v = clamp(velocity + (energy - 40) // 4, 24, 112)
        target = pitch + move
        # Keep passing notes free, resolving the exposed end of each gesture.
        if i == len(rows) - 1 and target % 12 not in pcs:
            choices = [p for p in range(48, 82) if p % 12 in pcs
                       and (p - result[-1][3]) * (pitch - rows[i-1][3]) >= 0]
            if choices:
                target = min(choices, key=lambda p: abs(p - target))
        result.append([f"film-{at * PPQ + start}", at + start / PPQ,
                       (stop - start) / PPQ, target, v, 0])
    return result


def realize(doc, phrases, text, energy, knobs, drawn, chords, seed, *, opening=()):
    """Use the harmonic draft and phrase sources to pitch each rhythmic attack."""
    g = doc["genre"]
    lead = doc["upper"]
    result = []
    take = knobs["take"]
    digest = blake2b((g + str(seed) + str(take)).encode(), digest_size=16).digest()
    size = len(energy)
    diatonic = {0, 2, 4, 5, 7, 9, 11}
    color = round((knobs["light"] - 50) / 15)
    expressive = drawn or any(
        knobs[k] != DEFAULT[k] for k in ("density", "light", "space", "take")
    )
    explicit = any(
        k in text
        for k in (
            "弱起",
            "切分",
            "休止",
            "三连音",
            "扩展",
            "缩减",
            "增值",
            "减值",
            "分裂",
            "呼吸",
            "持续低音",
            "转调",
            "借用",
            "副属",
            "重复",
            "变奏",
            "整拍",
            "平直节奏",
        )
    )
    if g in ("古典", "现代", "摇滚", "不限定类型") and not (expressive or explicit):
        return
    for q in phrases:
        start, end = q["startQN"], q["endQN"]
        s = doc["sections"][q["section"]]
        src = q["sourceQN"]
        for a in range(start, end, 4):
            i = a // 4
            pos = (a - s["startQN"]) // 4
            e = energy[i]
            last = a + 4 == end
            salt = digest[(pos + q["section"] * 3) % 16]
            # Exact returns reuse realized timing too. Hand-drawn dynamics can
            # rephrase them, unless literal repetition was explicitly requested.
            source = src + a - start if src is not None else None
            if (opening and source is not None and q["action"] == "diminish"
                    and not (expressive or explicit or q["cadence"])):
                cell = _film_cell(opening, source, a, chords[doc["harmony"][i]][1], e, q["shift"])
                if cell:
                    result.extend(cell)
                    continue
            reuse = q["action"] in ("recall", "tonic_return") or (
                q["action"] in ("answer", "variation")
                and a == start
                and end - start > 4
            )
            if "重复" in text and pos % 2 == 1:
                source = a - 4
                reuse = True
            if (
                source is not None
                and reuse
                and (not drawn or "重复" in text)
                and "变奏" not in text
                and not (last and q["cadence"])
                and (
                    "重复" in text
                    or not any(k in text for k in ("转调", "借用", "副属"))
                )
            ):
                # A protected input motif is restored only after arrangement.
                # Use its real attacks for the return, including sub-grid pickups.
                old = [n for n in opening if source <= n[1] < source + 4]
                if not old or any(n[5] or n[1] + n[2] > source + 4 + 1e-9 for n in old):
                    old = [n for n in result if source <= n[1] < source + 4]
                if old:
                    for n in old:
                        m = n.copy()
                        tick = round((n[1] - source + a) * PPQ)
                        m[1] = tick / PPQ
                        m[0] = note_id(m[1]) if tick % (PPQ // 12) == 0 else f"upper-ppq{tick}"
                        m[3] = clamp(m[3] + q["shift"], 36, 84)
                        m[4] = clamp(m[4] + (e - energy[source // 4]) // 5, 20, 123)
                        result.append(m)
                    continue
            local = [n[3] for n in lead if a <= n[1] < a + 4] or seed
            widths = rhythm(g, e, knobs, text, i, pos, last, salt)
            if q["action"] == "augment" and not (expressive or explicit):
                widths = (24, 24)
            if "分裂" in text and i:
                local = seed[: max(1, 4 - i // 2)]
            if "变奏" in text and pos % 2:
                local = local[1:] + local[:1]
            if last and q["cadence"] and not explicit and not drawn:
                widths = {
                    "配乐": (12, 6, 30),
                    "抒情": (18, 24, -6),
                    "流行": (12, 6, 6, 24),
                }.get(g, (12, 12, 24))
            if i == size - 1 and g == "电子" and not explicit and not drawn:
                widths = (6, 6, -6, 6, 6, 6, 6, -6)
            onsets = []
            tick = 0
            for w in widths:
                if w > 0:
                    onsets.append((tick, w))
                tick += abs(w)
            pcs = {x % 12 for x in chords[doc["harmony"][i]][1]}
            for j, (t, w) in enumerate(onsets):
                at = a + t / 12
                p = local[j % len(local)]
                if j >= len(local) and len(local) > 1:
                    p += 2 if j % 2 else -2
                if drawn:
                    center = 63 + round(e * 0.15)
                    p = round(center + 0.62 * (p - sum(local) / len(local)))
                else:
                    p += round((e - s["energy"]) / 7) + (
                        max(0, (e - 73) // 6) if g in ("抒情", "配乐") else 0
                    )
                p += color
                previous = result[-1][3] if result else p
                # Downbeats articulate the chord. Other attacks can carry the cell.
                if t == 0 or "转调" in text or "借用" in text or "副属" in text:
                    p = min(
                        (x for x in range(53, 83) if x % 12 in pcs),
                        key=lambda x: abs(x - p) + max(0, abs(previous - x) - 5) * 1.25,
                    )
                elif g != "现代":
                    scale = diatonic
                    if doc["harmony"][i] == "D:7" or any(
                        a <= at < b for a, b, _ in doc.get("keyAreas", [])
                    ):
                        scale = {0, 2, 4, 6, 7, 9, 11}
                    allowed = (scale | pcs) if w < 18 else pcs
                    p = min(
                        (x for x in range(51, 84) if x % 12 in allowed),
                        key=lambda x: (
                            abs(x - p)
                            + max(0, abs(previous - x) - 5) * 1.3
                            + 0.35 * (x == previous)
                        ),
                    )
                if i == size - 1 and j == len(onsets) - 1 and g == "电子":
                    p = min(
                        (x for x in range(60, 80) if x % 12 in pcs),
                        key=lambda x: abs(x - previous),
                    )
                if last and q["cadence"] and j == len(onsets) - 1:
                    p = (67 if q["key"] == "G" else 72) - (
                        5 if q["cadence"] == "half" else 0
                    )
                    p = min(
                        (x for x in (p - 12, p, p + 12) if 55 <= x <= 81),
                        key=lambda x: abs(previous - x) + 0.3 * abs(x - p),
                    )
                    if p % 12 not in pcs:
                        p = min(
                            (x for x in range(55, 80) if x % 12 in pcs),
                            key=lambda x: abs(x - p),
                        )
                if not result:
                    p = seed[0]
                v = round(
                    48
                    + 0.55 * e
                    + (6 if not t else -j)
                    + (4 if t % 12 and w > 12 else 0)
                )
                result.append(
                    [note_id(at), at, w / 12, clamp(p, 48, 84), clamp(v, 24, 122), 0]
                )
    doc["upper"] = result


def note_id(t):
    tick = round(t * 12)
    return f"upper-{tick // 3}-0" if tick % 3 == 0 else f"upper-t{tick}"


def play_profile(text, knobs):
    timing = knobs["timing"]
    if any(
        k in text for k in ("律动偏移", "人性化", "微小时值", "微偏移", "摇摆")
    ) and not re.search(r"律动偏移\s*[=:：]?\s*0", text):
        timing = timing or 55
    return dict(
        timing=timing,
        legato="连奏" in text and "不要连奏" not in text,
        pedal="踏板" in text and not re.search("不要踏板|无踏板", text),
    )


def pedal_bass(doc):
    line = []
    for n in doc["bass"]:
        n[3] = 36
        if line and line[-1][1] + line[-1][2] == n[1] and n[1] % 4 != 0:
            line[-1][2] += n[2]
        else:
            line.append(n)
    doc["bass"] = line
