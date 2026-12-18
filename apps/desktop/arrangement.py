"""Six-part, sixteen-bar arrangement from a seed motif, with explicit write scope."""

from copy import deepcopy
from hashlib import blake2b

from session import starter, RequestIssue, ROLES, review

LENGTH = 64
LABELS = ("主旋律", "对位", "和声", "贝斯", "拨弦", "鼓组")
FORM = ("呈示", "发展", "高潮", "再现")
STYLES = ("电影", "抒情", "电子", "流行")
# Relative to C4. Close voicings keep the inner voices in the same register.
CHORDS = {
    "C:maj": (0, (0, 4, 7)),
    "A:min7": (9, (0, 4, 7, 9)),
    "F:maj": (5, (0, 5, 9)),
    "G:7": (7, (-1, 2, 5, 7)),
    "D:min": (2, (2, 5, 9)),
    "E:min": (4, (-1, 4, 7)),
}
PROGRESSIONS = (
    "G:7 C:maj A:min7 G:7 F:maj C:maj D:min G:7 A:min7 F:maj C:maj G:7 F:maj D:min G:7 C:maj",
    "C:maj G:7 A:min7 E:min F:maj C:maj D:min G:7 F:maj G:7 E:min A:min7 F:maj D:min G:7 C:maj",
    "A:min7 F:maj C:maj G:7 A:min7 E:min F:maj G:7 F:maj G:7 A:min7 E:min F:maj A:min7 G:7 C:maj",
    "C:maj G:7 A:min7 F:maj C:maj E:min F:maj G:7 A:min7 G:7 F:maj C:maj D:min F:maj G:7 C:maj",
)


def project(seed=False):
    doc = {r: [] for r in ROLES}
    if seed:
        doc.update(starter())
    doc.update(
        lengthQN=LENGTH, locks=doc.get("locks", []), harmony=PROGRESSIONS[0].split()
    )
    return doc


def scope(control, focus):
    # Preserve melody first, then counterpoint and structural parts. The selected
    # track is always the last track ceded to the user.
    order = [r for r in ROLES if r != focus]
    return tuple(order[control // 20 :] + [focus])


def style_for(text):
    for i, words in enumerate(
        (
            ("温柔", "抒情", "安静", "钢琴", "ballad"),
            ("电子", "舞曲", "edm", "electro"),
            ("流行", "轻快", "pop"),
        ),
        1,
    ):
        if any(w in text.lower() for w in words):
            return i
    return 0


def material(doc, text, tracks=ROLES, span=(0, LENGTH)):
    style = style_for(text)
    # Accompaniment follows the existing harmonic plan wherever keys are retained.
    harmony = list(doc["harmony"])
    if "keys" in tracks:
        for i, label in enumerate(PROGRESSIONS[style].split()):
            if span[0] <= 4 * i and 4 * i + 4 <= span[1]:
                harmony[i] = label
    out = project()
    out["harmony"] = harmony
    seed = [n[3] for n in doc["upper"] if n[1] < 8] or [
        n[3] for n in starter()["upper"][:8]
    ]
    if "逆行" in text or "reverse" in text.lower():
        seed.reverse()
    fingerprint = blake2b(text.strip().encode(), digest_size=16).digest()
    inverse = "倒影" in text or "invert" in text
    imitate = inverse or any(w in text for w in ("模仿", "复调", "卡农", "canon"))
    quiet, dance = style == 1, style == 2

    def add(role, t, dur, p, vel, slot=0):
        ident = f"{role}-{int(t * 4)}-{slot}"
        out[role].append([ident, t, dur, max(36, min(84, p)), max(1, min(127, vel)), 0])

    def chord_tone(p, tones):
        return min(
            (60 + x + 12 * octave for octave in (-2, -1, 0, 1, 2) for x in tones),
            key=lambda x: abs(p - x),
        )

    for bar, label in enumerate(harmony):
        section, pos = divmod(bar, 4)
        root, tones = CHORDS[label]
        t = bar * 4
        lift = (0, 7, 16, 3)[section] - (10 if quiet else 0)
        final = bar == 15
        variation = fingerprint[bar] % 3
        # Establish the seed, sequence it, widen the register and return home.
        for j in range(4):
            beat = t + j
            idx = (pos % 2) * 4 + j
            src = seed[(7 - idx if section == 1 else idx) % len(seed)]
            p = src + (0, -3, 5, 0)[section]
            if section == 2 and j == 2:
                p += 3
            if beat >= 8 or not doc["upper"]:
                p = (
                    chord_tone(p, tones)
                    if j % 2 == 0
                    else chord_tone(p + variation - 1, (0, 2, 4, 5, 7, 9, 11))
                )
            if beat in (40, 41):
                p = 81
            if final:
                p = (72, 67, 72, 72)[j]
            if "upper" not in tracks or not span[0] <= beat < span[1]:
                p = next((n[3] for n in doc["upper"] if n[1] <= beat < n[1] + n[2]), p)
            if not final or j < 3:
                add(
                    "upper",
                    beat,
                    2
                    if final and j == 2
                    else 0.5
                    if (section == 2 and j in (1, 3) and beat != 41)
                    or (section == 1 and j == 3)
                    else 1,
                    p,
                    80 + lift + (6 if j == 0 else -j),
                )
                if section == 2 and j == 1 and beat != 41:
                    add("upper", beat + 0.5, 0.5, chord_tone(p + 2, tones), 72 + lift)
            if beat and (not final or j == 0):
                prev = next(
                    (n[3] for n in reversed(out["upper"]) if n[1] <= beat - 1), p
                )
                answer = (2 * seed[0] - prev if inverse else prev) - 7
                if not imitate:
                    answer = chord_tone(p - 9 + (variation if j % 2 else 0), tones)
                add(
                    "lower",
                    beat,
                    4 if final else 0.5 if j == 3 and not imitate else 1,
                    64 if final else min(p - 2, answer),
                    59 + lift,
                )
        for k, interval in enumerate(tones):
            add("keys", t, 4, 60 + interval, 45 + lift, k)
        bass = 36 + root
        pattern = (
            (0,)
            if final or (section == 0 and not dance)
            else ((0, 1.5, 2, 3.5) if dance or section == 2 else (0, 2))
        )
        if style == 3 and not final:
            pattern = (0, 1.5, 2.5, 3.5) if section == 2 else (0, 1.5, 2.5)
        for i, offset in enumerate(pattern):
            end = pattern[i + 1] if i + 1 < len(pattern) else 4
            add(
                "bass",
                t + offset,
                end - offset,
                bass + (7 if offset == 2 and not quiet else 0),
                76 + lift - 4 * i,
            )
        if final:
            add("pluck", t, 2, 79, 52)
            add("drums", t, 0.5, 36, 77)
            add("drums", t, 0.75, 49, 46, 1)
            continue
        step = 0.5 if dance or section == 2 or (section == 1 and not quiet) else 1
        for k in range(int(4 / step)):
            tone = tones[(k + (variation if section == 1 else pos)) % len(tones)]
            add(
                "pluck",
                t + k * step,
                step,
                72 + tone,
                (43 if quiet else 54) + lift - 6 * (k % 2),
            )
        # Layer percussion over the first phrase and thin out before the cadence.
        kicks = (0, 1, 2, 3) if dance else (0, 1.5, 2.5) if section == 2 else (0, 2)
        if style == 3:
            kicks = (0, 1.5, 2.5) if pos % 2 else (0, 2, 2.5)
        for offset in kicks:
            add("drums", t + offset, 0.5, 36, 81 + lift)
        if bar > 0 or dance:
            for offset in (1, 3):
                add("drums", t + offset, 0.25, 38, 53 + lift, 1)
        if bar >= 2 or dance:
            for k in range(0, 8, 2 if quiet else 1):
                add("drums", t + k / 2, 0.25, 42, 36 + lift - 9 * (k % 2), 2)
        if pos == 3 or bar == 14:
            for k, p in enumerate((45, 43, 41)):
                add("drums", t + 3.25 + k * 0.25, 0.25, p, 59 + lift + k * 5, 3)
    for notes in (out[r] for r in ROLES):
        notes.sort(key=lambda n: (n[1], n[3]))
    return out


def arrange(doc, text, focus, span, modern, control):
    tracks = scope(control, focus)
    a, b = span if control else (0, LENGTH)
    generated = material(doc, text, tracks, (a, b))
    out = deepcopy(doc)
    locked = {lock["id"] for lock in doc["locks"]}
    # Keep an entire locked event (including its ID), even across changes of rhythm.
    # Don't truncate notes at either boundary of a local regeneration.
    for role in tracks:
        keep = [n for n in doc[role] if n[0] in locked or n[1] < a or n[1] + n[2] > b]
        blocked = {n[0] for n in keep}
        fresh = []
        for n in generated[role]:
            if n[0] in blocked or n[1] < a or n[1] + n[2] > b:
                continue
            if any(
                n[1] < old[1] + old[2]
                and old[1] < n[1] + n[2]
                and (role not in ("keys", "drums") or n[3] == old[3])
                for old in keep
            ):
                continue
            fresh.append(n)
        out[role] = sorted(keep + fresh, key=lambda n: (n[1], n[3]))
    out["harmony"] = generated["harmony"]
    changed = [r for r in tracks if doc[r] != out[r]]
    if not changed:
        raise RequestIssue("选区已符合该编配，试试另一种风格或扩大选区。")
    if review(out, modern)["verdict"] not in ("pass", "advisory"):
        raise RequestIssue("这次编配未通过检查，原稿已保留。")
    return (
        out,
        focus if focus in changed else changed[0],
        f"{STYLES[style_for(text)]}编配 · {len(changed)} 轨更新 · 第 {a + 1}–{b} 拍",
    )


def demo():
    """Open with a playable arrangement, retaining the hand-written opening."""
    seed = project(True)
    song = material(seed, "First Light")
    for role in ("upper", "lower"):
        song[role] = seed[role] + [n for n in song[role] if n[1] >= 16]
    song["locks"] = seed["locks"]
    return song
