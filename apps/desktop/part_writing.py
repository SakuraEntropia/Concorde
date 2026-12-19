"""Recurring pulse cells, connected inner lines and sparse independent accents."""

from itertools import groupby
import re


def pitches(notes, t, end):
    return [n[3] for n in notes if n[1] < end and t < n[1] + n[2]]


def chord_classes(doc, chords, t):
    return {p % 12 for p in chords[doc["harmony"][int(t // 4)]][1]}


def one_accent(text):
    if isinstance(text, frozenset):
        return "拨弦单次" in text
    return re.search(r"(拨弦|吉他).{0,6}(只响一次|点缀一下|只出现一次)", text)


def pulse(doc, phrases, text, style, imitate):
    """A syncopation sustains across a stronger position. Do not jitter the grid."""
    genre = doc["genre"]
    straight = any(x in text for x in ("不要切分", "不用切分", "平直节奏", "整拍"))
    push = not straight and (
        "切分" in text or genre in ("摇滚", "电子", "流行") or style in (2, 3)
    )
    cadences = {q["endQN"] - 4 for q in phrases if q["cadence"]}

    def event(role, t, d, p, v):
        return [f"{role}-{int(t * 4)}-0", t, d, p, max(1, min(v, 120)), 0]

    def by_bar(role):
        for index, notes in groupby(doc[role], key=lambda n: int(n[1] // 4)):
            a = index * 4
            s = next(s for s in doc["sections"] if s["startQN"] <= a < s["endQN"])
            yield a, list(notes), s

    # Keep kick anchors and one identifiable groove per section. Only the last
    # bar before a new section has an optional pickup.
    bass = []
    for a, notes, s in by_bar("bass"):
        if a in cadences or a == doc["lengthQN"] - 4 or genre == "现代" and not push:
            bass.extend(notes)
            continue
        root = notes[0][3]
        if push:
            pattern = (
                ((0, 1.5), (1.5, 1.5), (3, 1))
                if s["role"] in ("hook", "riff", "peak")
                else ((0, 1.5), (1.5, 2.5))
            )
        else:
            pattern = ((0, 2), (2, 2)) if s["energy"] >= 65 else ((0, 4),)
        for offset, d in pattern:
            p = root
            if offset == 3:
                p = root - 5 if root >= 41 else root + 7
            bass.append(
                event("bass", a + offset, d, p, notes[0][4] - (4 if offset else 0))
            )
    previous = None
    for n in bass:
        if previous is not None:
            choices = [p for p in range(36, 51) if p % 12 == n[3] % 12]
            n[3] = min(choices, key=lambda p: abs(p - previous) + 0.12 * abs(p - 42))
        previous = n[3]
    doc["bass"] = bass
    # A quieter answering line leaves the lead room to breathe.
    if not imitate:
        reply = []
        for a, notes, s in by_bar("lower"):
            if s["role"] == "peak" or a == doc["lengthQN"] - 4:
                reply.extend(notes)
                continue
            for n in notes:
                if n[1] % 2 == 0:
                    n[2] = 2
                    reply.append(n)
        doc["lower"] = reply
    # The plucked part complements bass accents. Offset 2.5 sustains across 3.
    pluck = []
    for a, notes, s in by_bar("pluck"):
        if a == doc["lengthQN"] - 4:
            pluck.extend(notes)
            continue
        if push:
            pattern = ((0.5, 0.5), (2.5, 1.5)) if s["energy"] > 65 else ((2.5, 1.5),)
        elif (
            not straight
            and s["role"] in ("build", "peak", "variation")
            and genre != "古典"
        ):
            pattern = ((1.5, 1.5),)
        elif genre == "古典" and s["role"] in ("variation", "develop"):
            pattern = ((0, 1), (1, 1), (2, 1), (3, 1))
        elif genre == "现代":
            pattern = (
                ((0, 1), (1.5, 1.5), (3, 0.5)) if not straight else ((0, 1), (2, 1))
            )
        else:
            pattern = ((1, 1), (3, 1)) if s["energy"] > 60 else ((2, 2),)
        for j, (offset, d) in enumerate(pattern):
            n = notes[j % len(notes)]
            pluck.append(event("pluck", a + offset, d, n[3] - 12, n[4] - 10))
    if one_accent(text):
        peak = max(doc["sections"], key=lambda p: p["energy"])
        t = peak["startQN"] + 1.5
        pluck = [[f"ornament-{int(t * 4)}", t, 0.5, 69, 58, 0]]
    doc["pluck"] = pluck
    # Anticipate beat three in the recurring vocal hook, holding its original end.
    if (
        push
        and genre == "摇滚"
        and "shape" not in doc
        and not any(k in text for k in ("三连音", "弱起", "切分", "休止"))
    ):
        for a, notes, s in by_bar("upper"):
            if (
                s["role"] not in ("hook", "verse", "solo")
                or a in cadences
                or (a == doc["lengthQN"] - 4 and genre == "电子")
            ):
                continue
            for prev, n in zip(notes, notes[1:]):
                if n[1] == a + 2 and prev[1] <= a + 1 and prev[1] + prev[2] >= a + 1.5:
                    prev[2] = a + 1.5 - prev[1]
                    n[1] -= 0.5
                    n[2] += 0.5
                    n[4] = min(120, n[4] + 4)
    if straight or genre in ("配乐", "抒情"):
        doc["drums"] = [
            n
            for n in doc["drums"]
            if n[1] % 1 == 0 or (not straight and n[3] in (41, 43, 45))
        ]
    # A turn is a single brief gesture, never a perpetual extra ostinato.
    if (
        (genre == "摇滚" or "点缀" in text or "装饰" in text)
        and len(pluck) > 1
        and "不要点缀" not in text
        and "不要装饰" not in text
    ):
        for s in doc["sections"][1:]:
            if s["role"] not in ("peak", "hook", "return", "solo", "layer"):
                continue
            t = s["startQN"] - 0.5
            # Make a half-beat of room before the next downbeat.
            for n in doc["pluck"]:
                if n[1] < t < n[1] + n[2]:
                    n[2] = t - n[1]
            if not pitches(doc["pluck"], t, t + 0.5):
                doc["pluck"].append([f"ornament-{int(t * 4)}", t, 0.5, 72, 52, 0])
                doc["pluck"].sort(key=lambda n: n[1])
                break


def connect(notes, lead, bass, doc, chords, role, free, protected):
    """Dynamic programming over pitch choices, resetting the line after a real rest."""
    if not notes:
        return
    rows = []
    costs = {}
    previous_tone = None
    previous_end = -10
    for n in notes:
        _, t, d, target, _, _ = n
        melody = pitches(lead, t, t + d)
        top = min(melody, default=72)
        bottom = max(pitches(bass, t, t + d), default=39)
        classes = chord_classes(doc, chords, t)
        pluck = role == "pluck"
        lo, hi = (53, 72) if pluck else (48, 68)
        pool = [
            p
            for p in range(lo, hi + 1)
            if p % 12 in classes and p > bottom + 2 and p <= top - 2
        ]
        if not pool:
            pool = [p for p in range(42, hi + 1) if p % 12 in classes and p < top] or [
                max(36, top - 4)
            ]
        if n[0] in protected:
            pool = [target]
        row = {}
        link = t - previous_end <= 3
        for p in pool:
            clash = sum((m - p) % 12 in (1, 11) for m in melody)
            vertical = (top - p) % 12
            local = abs(p - target) * 0.36 + abs(p - (60 if pluck else 56)) * 0.19
            local += clash * (1 if free else 10)
            if vertical in (3, 4, 8, 9):
                local -= 1

            def edge(old):
                if not link:
                    return 0
                step = p - old
                dist = abs(step)
                cost = dist * 0.5 + max(0, dist - 4) * 3 + (1.4 if dist == 0 else 0)
                if step * (top - previous_tone) < 0:
                    cost -= 0.8
                if (
                    step
                    and vertical in (0, 7)
                    and (previous_tone - old) % 12 == vertical
                    and step * (top - previous_tone) > 0
                ):
                    cost += 8
                return cost

            best, prior = min(
                ((v + edge(old), old) for old, v in costs.items()), default=(0, None)
            )
            row[p] = (best + local, prior)
        costs = {p: value for p, (value, _) in row.items()}
        rows.append(row)
        previous_tone, previous_end = top, t + d
    p = min(costs, key=costs.get)
    for n, row in reversed(list(zip(notes, rows))):
        n[3] = p
        p = row[p][1]


def finish(doc, chords, tracks, original, imitate):
    lead = doc["upper"] if "upper" in tracks else original["upper"]
    bass = doc["bass"] if "bass" in tracks else original["bass"]
    free = doc["genre"] == "现代"
    protected = {x["id"] for x in original["locks"]}
    for r in ("lower", "pluck"):
        if r not in tracks or (r == "lower" and imitate):
            continue
        connect(doc[r], lead, bass, doc, chords, r, free, protected)
    # Keep the same chord tones but minimize motion between successive inversions.
    if "keys" not in tracks or doc["genre"] == "摇滚":
        return
    prev = ()
    for t, group in groupby(doc["keys"], key=lambda n: n[1]):
        group = sorted(group, key=lambda n: n[3])
        pcs = {n[3] % 12 for n in group}
        grid = [p for p in range(48, 70) if p % 12 in pcs]
        choices = [grid[i : i + len(group)] for i in range(len(grid) - len(group) + 1)]
        if not choices or any(n[0] in protected for n in group):
            continue
        lead_notes = pitches(lead, t, t + group[0][2])
        bass_notes = pitches(bass, t, t + group[0][2])

        def cost(voicing):
            moves = sum(abs(x - y) for x, y in zip(prev, voicing))
            top = max(voicing)
            return (
                moves
                + abs(top - 64)
                + 4 * max(0, top - min(lead_notes, default=70))
                + 3 * max(0, max(bass_notes, default=39) + 3 - min(voicing))
            )

        prev = min(choices, key=cost)
        for n, p in zip(group, prev):
            n[3] = p
            n[4] = max(20, n[4] - 6)


def features(doc):
    results = {}
    for r in ("upper", "lower", "pluck", "bass"):
        notes = doc[r]
        connected = [
            abs(n[3] - p[3])
            for p, n in zip(notes, notes[1:])
            if n[1] - p[1] - p[2] <= 1
        ]
        sync = [n[1] for n in notes if n[1] % 1 and n[1] + n[2] > int(n[1]) + 1]
        results[r] = dict(
            syncopations=sync,
            largeLeaps=sum(d > 7 for d in connected),
            ornaments=[n[0] for n in notes if n[0].startswith("ornament-")],
        )
    return results
