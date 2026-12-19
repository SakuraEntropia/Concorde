"""Six-part, section-driven arrangement from a seed motif, with explicit write scope."""

from copy import deepcopy
from hashlib import blake2b

import dynamics
from edit_contract import TrackIssue
import intent as musical
import phrase_plan
import orchestration
import part_writing
from song_form import AUTO, FREE, generate, legacy
from session import starter, RequestIssue, ROLES, review

LENGTH = 64
LABELS = ("主旋律", "第二轨", "和声", "贝斯", "拨弦", "鼓组")

STYLES = ("电影", "抒情", "电子", "流行")
# Relative to C4. Close voicings keep the inner voices in the same register.
CHORDS = {
    "G:maj": (7, (-1, 2, 7)),
    "F:min": (5, (0, 5, 8)),
    "E:7": (4, (2, 4, 8, 11)),
    "D:7": (2, (0, 2, 6, 9)),
    "C:maj": (0, (0, 4, 7)),
    "A:min7": (9, (0, 4, 7, 9)),
    "F:maj": (5, (0, 5, 9)),
    "G:7": (7, (-1, 2, 5, 7)),
    "D:min": (2, (2, 5, 9)),
    "E:min": (4, (-1, 4, 7)),
}
# Canonical symbols accepted by the native score compiler. Legacy voicings stay intact.
QUALITIES = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "maj6": (0, 4, 7, 9),
    "min6": (0, 3, 7, 9),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    "hdim7": (0, 3, 6, 10),
    "dim7": (0, 3, 6, 9),
    "minmaj7": (0, 3, 7, 11),
    "9": (0, 4, 7, 10, 14),
    "maj9": (0, 4, 7, 11, 14),
    "min9": (0, 3, 7, 10, 14),
    "min11": (0, 3, 7, 10, 14, 17),
}
for letter, base in zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)):
    for accidental, offset in (("", 0), ("#", 1), ("b", -1)):
        root = (base + offset) % 12
        for quality, intervals in QUALITIES.items():
            CHORDS.setdefault(
                letter + accidental + ":" + quality,
                (root, tuple(sorted((root + i) % 12 for i in intervals))),
            )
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
        **legacy(LENGTH),
        lengthQN=LENGTH,
        locks=doc.get("locks", []),
        harmony=PROGRESSIONS[0].split(),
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


def progression(genre, section, i, bar, style):
    role = section["role"]
    if genre == "古典":
        figures = {
            "answer": ("G:7", "E:min", "D:min", "G:7"),
            "develop": ("A:min7", "D:min", "G:7", "C:maj", "F:maj", "G:7"),
            "close": ("G:7", "C:maj"),
        }
        cycle = figures.get(role, ("C:maj", "F:maj", "G:7", "C:maj"))
        return cycle[i % len(cycle)]
    if genre == "现代":
        return ("D:min", "A:min7", "E:min", "G:7")[(bar // 3) % 4]
    if genre == "摇滚":
        return (
            ("F:maj", "G:7", "C:maj", "A:min7")
            if role == "hook"
            else ("A:min7", "C:maj", "G:7", "D:min")
        )[i % 4]
    if genre == FREE:
        return ("C:maj", "E:min", "F:maj", "D:min", "G:7")[
            (bar + section["energy"] // 20) % 5
        ]
    return PROGRESSIONS[style].split()[bar % 16]


def material(doc, text, tracks=ROLES, span=None, genre=AUTO, *, legacy=False, repair_bank=None):
    intent = None
    if not legacy:
        intent = text if isinstance(text, musical.Intent) else musical.parse(
            text, genre, partial=span is not None
        )
        text = intent.tokens()
    seed = [n[3] for n in doc["upper"] if n[1] < 8] or [
        n[3] for n in starter()["upper"][:8]
    ]
    if "逆行" in text or (legacy and "reverse" in text.lower()):
        seed.reverse()
    partial = span is not None
    if partial and "N" in doc.get("harmony", []):
        raise RequestIssue("没有和弦标记。可以手动编辑或连接 AI 改写。")
    form = (
        generate(text, genre, seed, intent=intent)
        if span is None
        else {k: deepcopy(doc[k]) for k in ("genre", "sections", "lengthQN")}
    )
    knobs, energies, drawn = dynamics.levels(
        {} if partial else doc, text, form, intent=intent
    )
    genre = form["genre"]
    span = span or (0, form["lengthQN"])
    sections = form["sections"]
    style = {"配乐": 0, "抒情": 1, "电子": 2, "流行": 3}.get(genre, 0)
    if partial:
        style = style_for(text if legacy else intent.genre)
    out = project()
    out.update(form)
    if "automation" in doc:
        out["automation"] = deepcopy(doc["automation"])
    if "shape" in doc and not partial:
        out["shape"] = deepcopy(doc["shape"])
    if partial and "keyAreas" in doc:
        out["keyAreas"] = deepcopy(doc["keyAreas"])
    if not partial:
        if legacy:
            out["performance"] = dynamics.play_profile(text, knobs)
        else:
            out["performance"] = dict(
                timing=knobs["timing"], legato=bool(intent.legato), pedal=bool(intent.pedal)
            )
    harmony = []
    for part in sections:
        for pos, t in enumerate(range(part["startQN"], part["endQN"], 4)):
            if "keys" not in tracks or not span[0] <= t <= t + 4 <= span[1]:
                chord = doc["harmony"][t // 4]
            else:
                chord = progression(genre, part, pos, t // 4, style)
                if partial and any(a <= t < b for a, b, _ in doc.get("keyAreas", [])):
                    chord = doc["harmony"][t // 4]
                if t == form["lengthQN"] - 4 and genre != "现代":
                    chord = "C:maj"
            harmony.append(chord)
    phrases = phrase_plan.plan(form)
    performance = orchestration.schedule(
        form, phrases, text, energies if drawn else None, intent=intent
    )
    if "keys" in tracks:
        phrase_plan.shape_harmony(harmony, phrases, span)
        if partial:
            for a, b, _ in doc.get("keyAreas", []):
                harmony[a // 4 : b // 4] = doc["harmony"][a // 4 : b // 4]
        if not partial:
            changes = dynamics.harmonize(harmony, text, energies, span, knobs)
            if changes:
                out["keyAreas"] = changes
    cadential_bars = {q["endQN"] - 4 for q in phrases if q["cadence"]}
    out["harmony"] = harmony
    classical, rock, modern = genre == "古典", genre == "摇滚", genre == "现代"
    # Do not reseed the melody when adjusting a performance or arrangement knob.
    variation_key = text.strip() if legacy else genre
    fingerprint = blake2b(variation_key.encode(), digest_size=16).digest()
    inverse = "倒影" in text or "invert" in text
    if inverse and "动机" in text:
        seed = [dynamics.invert_pitch(p, seed[0]) for p in seed]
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
        part = next(
            part for part in sections if part["startQN"] <= bar * 4 < part["endQN"]
        )
        pos = bar - part["startQN"] // 4
        role, energy = part["role"], part["energy"]
        last = bar * 4 + 4 == part["endQN"]
        if role == "dissolve":
            energy = max(5, energy - pos * 5)
        if role in ("build", "layer"):
            energy = min(99, energy + pos * 5)
        if drawn:
            energy = energies[bar]
        energy = dynamics.clamp(energy + (knobs["density"] - 50) // 2)
        dense = energy >= 75
        sparse = energy <= 30
        repeat = role in ("hook", "verse", "riff", "outro", "return")
        shifting = role in ("shift", "layer")
        root, tones = CHORDS[label]
        t = bar * 4
        lift = (energy - 40) // 3 - (10 if quiet else 0)
        final = bar == len(harmony) - 1
        variation = fingerprint[(pos if repeat else bar) % 16] % 3
        # Establish the seed, sequence it, widen the register and return home.
        for j in range(4):
            beat = t + j
            idx = (pos % 2) * 4 + j
            if modern:
                idx = (j + pos * (1 if shifting else 0)) % min(3, len(seed))
            elif role == "develop":
                idx = (idx + pos) % min(4, len(seed))
            elif role in ("riff", "outro"):
                idx = j % 3
            p = seed[idx % len(seed)]
            if role == "invert":
                p = dynamics.invert_pitch(p, seed[0])
            elif role == "develop":
                p += (-3, 0, 2, 5)[pos % 4]
            elif role in ("answer", "build"):
                p -= 3
            elif dense:
                p += 5
            if dense and j == 2:
                p += 3
            if role == "return" and pos < 2:
                p = seed[idx % len(seed)]
            elif modern:
                p += (pos + j) % 3 if shifting else 0
            elif beat >= 8 or not doc["upper"]:
                p = (
                    chord_tone(p, tones)
                    if j % 2 == 0
                    else chord_tone(p + variation - 1, (0, 2, 4, 5, 7, 9, 11))
                )
            if final:
                if modern or genre == FREE:
                    p = seed[j % len(seed)]
                elif rock:
                    p = (67, 64, 60, 60)[j]
                else:
                    p = (72, 67, 72, 72)[j]
            if "upper" not in tracks or not span[0] <= beat < span[1]:
                p = next((n[3] for n in doc["upper"] if n[1] <= beat < n[1] + n[2]), p)
            if (not final or j < 3) and not (sparse and not final and j % 2):
                add(
                    "upper",
                    beat,
                    (
                        2
                        if final and j == 2
                        else (
                            0.5
                            if (dense and j in (1, 3))
                            or (role in ("build", "develop", "variation") and j == 3)
                            else 1
                        )
                    ),
                    p,
                    80 + lift + (6 if j == 0 else -j),
                )
                if dense and j == 1 and not final:
                    add("upper", beat + 0.5, 0.5, chord_tone(p + 2, tones), 72 + lift)
            if beat and (not final or j == 0) and (not sparse or j == 0):
                prev = next(
                    (n[3] for n in reversed(out["upper"]) if n[1] <= beat - 1), p
                )
                answer = (dynamics.invert_pitch(prev, seed[0]) if inverse else prev) - 7
                if classical and role in ("answer", "develop"):
                    answer = chord_tone(prev - 7, tones)
                elif not imitate:
                    answer = chord_tone(p - 9 + (variation if j % 2 else 0), tones)
                add(
                    "lower",
                    beat,
                    4 if final else 0.5 if j == 3 and not imitate else 1,
                    (
                        (chord_tone(p - 9, tones) if modern or genre == FREE else 64)
                        if final
                        else min(p - 2, answer)
                    ),
                    59 + lift,
                )
        if rock and not final:
            for offset in (
                (0, 1.5, 2, 3.5) if role in ("hook", "riff", "outro") else (0, 2)
            ):
                for k, interval in enumerate((0, 7)):
                    add("keys", t + offset, 0.5, 48 + root + interval, 68 + lift, k)
        else:
            for k, interval in enumerate(tones):
                add(
                    "keys",
                    t,
                    4,
                    60 + interval + (1 if modern and k == 1 and shifting else 0),
                    45 + lift,
                    k,
                )
        bass = 36 + root
        pattern = (
            (0,)
            if final or ((sparse or role == "theme") and not dance)
            else ((0, 1.5, 2, 3.5) if dance or dense else (0, 2))
        )
        if style == 3 and not final:
            pattern = (0, 1.5, 2.5, 3.5) if dense else (0, 1.5, 2.5)
        if rock and not final:
            pattern = (
                (0, 0.5, 1.5, 2, 2.5, 3.5)
                if role in ("riff", "hook", "outro")
                else (0, 1.5, 2, 3)
            )
        if modern and not final:
            pattern = (0, 1.5, 3) if shifting else (0,)
        if t in cadential_bars:
            pattern = (0,)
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
            add("pluck", t, 2, 72 + tones[-1], 52)
            add("drums", t, 0.5, 43 if classical else 36, 54 if classical else 77)
            if not classical and not modern and genre != FREE:
                add("drums", t, 0.75, 49, 46, 1)
            continue
        step = (
            0.5
            if dance
            or dense
            or (role in ("build", "variation", "develop") and not quiet)
            else 1
        )
        if sparse:
            step = 2
        if classical and role in ("variation", "develop"):
            step = 0.5
        for k in range(int(4 / step)):
            tone = tones[(k + (variation if role == "build" else pos)) % len(tones)]
            add(
                "pluck",
                t + k * step,
                step,
                72 + tone,
                (43 if quiet else 54) + lift - 6 * (k % 2),
            )
        if classical:
            if last:
                add("drums", t + 3, 0.5, 43, 48 + lift)
            continue
        if modern:
            for k in range(pos % 3 if shifting else 0, 8, 3 if shifting else 6):
                add("drums", t + k / 2, 0.25, 42 if k % 2 else 45, 47 + lift)
            continue
        if sparse:
            add("drums", t, 0.5, 36, 49 + lift)
            continue
        kicks = (0, 1, 2, 3) if dance else (0, 1.5, 2.5) if dense else (0, 2)
        if style == 3:
            kicks = (0, 1.5, 2.5) if pos % 2 else (0, 2, 2.5)
        if rock:
            kicks = (0, 0.5, 2, 2.5) if role == "hook" else (0, 1.5, 2.5)
        for offset in kicks:
            add("drums", t + offset, 0.5, 36, 81 + lift)
        if bar > 0 or dance:
            for offset in (1, 3):
                add("drums", t + offset, 0.25, 38, 53 + lift, 1)
        if bar >= 2 or dance:
            for k in range(0, 8, 2 if quiet else 1):
                add("drums", t + k / 2, 0.25, 42, 36 + lift - 9 * (k % 2), 2)
        if last or bar == len(harmony) - 2:
            for k, p in enumerate((45, 43, 41)):
                add("drums", t + 3.25 + k * 0.25, 0.25, p, 59 + lift + k * 5, 3)
    if "upper" in tracks:
        phrase_plan.voice_lead(out, phrases, doc if partial else None)
        opening = ()
        if not partial and intent and genre == "配乐" and intent.preserveFirstBars:
            opening = [n for n in doc["upper"] if n[1] < intent.preserveFirstBars * 4]
        dynamics.realize(out, phrases, text, energies, knobs, drawn, CHORDS, seed, opening=opening)
    if "lower" in tracks:
        melody = out["upper"] if "upper" in tracks else doc["upper"]
        for n in out["lower"]:
            last_notes = [u for u in melody if u[1] <= n[1]]
            if not last_notes:
                continue
            current = last_notes[-1][3]
            if imitate:
                prior = next(
                    (u[3] for u in reversed(last_notes) if u[1] <= n[1] - 1), current
                )
                n[3] = max(
                    36,
                    min(current - 2, (dynamics.invert_pitch(prior, seed[0]) if inverse else prior) - 7),
                )
            elif n[3] >= current or (not modern and n[3] == current - 1):
                n[3] = max(
                    36, chord_tone(current - 7, CHORDS[harmony[int(n[1] // 4)]][1])
                )
    for notes in (out[r] for r in ROLES):
        notes.sort(key=lambda n: (n[1], n[3]))
    part_writing.pulse(out, phrases, text, style, imitate)
    if repair_bank is not None:
        repair_bank.update({r: out[r] for r in tracks})
    orchestration.govern(out, performance, tracks, span)
    if "持续低音" in text and "bass" in tracks:
        dynamics.pedal_bass(out)
    part_writing.finish(out, CHORDS, tracks, doc, imitate)
    return out


def _repair_entries(out, bank, intent, problems, protected, locked):
    """One bounded pass over unused material. Never change an existing event."""
    demands = orchestration.directives("", out, intent=intent)
    used = {n[0] for r in ROLES for n in out[r]} | locked
    for issue in problems:
        role = issue.target
        if issue.kind != "require" or role not in bank or role == "upper" and intent.keepLead:
            continue
        mask = [max(protected, 4 * (issue.first - 1)) <= t < issue.last * 4
                and demands.get(role, {}).get(t, True) for t in range(out["lengthQN"])]
        for note in orchestration.materialize(bank[role], mask):
            if note[0] in used or any(old[1] < note[1] + note[2] and note[1] < old[1] + old[2]
                                      for old in out[role]):
                continue
            out[role].append(note)
            out[role].sort(key=lambda n: (n[1], n[3]))
            used.add(note[0])
            break


def arrange(doc, text, focus, span, modern, control, genre=AUTO, *, legacy=False, contract=None):
    tracks = scope(control, focus)
    if not legacy and not isinstance(text, musical.Intent):
        text = musical.parse(text, genre if not control else AUTO, partial=bool(control))
    bank = {}
    if not legacy and not control:
        contract = contract or text.contract()
        contract.preflight(doc)
    generated = material(doc, text, tracks, span if control else None, genre, legacy=legacy,
                         repair_bank=bank if contract else None)
    a, b = span if control else (0, generated["lengthQN"])
    protected = 4 * contract.preserveFirstBars if contract else 0
    out = deepcopy(doc)
    locked = {lock["id"] for lock in doc["locks"]}
    if not control and any(
        n[0] in locked and n[1] + n[2] > b for r in ROLES for n in doc[r]
    ):
        raise RequestIssue("新曲较短，末尾有锁定音。请增加小节数或先解锁。")
    # Keep an entire locked event (including its ID), even across changes of rhythm.
    # Don't truncate notes at either boundary of a local regeneration.
    for role in tracks:
        if contract and contract.keepLead and role == "upper":
            continue
        keep = [
            n
            for n in doc[role]
            if n[0] in locked or n[1] < protected
            or (control and (n[1] < a or n[1] + n[2] > b))
        ]
        blocked = {n[0] for n in keep}
        fresh = []
        for n in generated[role]:
            if n[0] in blocked or n[1] < max(a, protected) or n[1] + n[2] > b:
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
    for field in (
        ("harmony",) if control else ("harmony", "genre", "sections", "lengthQN")
    ):
        out[field] = generated[field]
    if not control:
        for field in ("performance", "keyAreas"):
            if field in generated:
                out[field] = generated[field]
            else:
                out.pop(field, None)
    if contract:
        if protected > doc["lengthQN"]:
            raise RequestIssue("保护范围超出原曲。")
        out["harmony"][:protected // 4] = doc["harmony"][:protected // 4]
        problems = [x for x in contract.checks(doc, out) if x.problem]
        if problems:
            _repair_entries(out, bank, text, problems, protected, locked)
        try:
            contract.verify(doc, out)
        except TrackIssue as exc:
            raise exc.user_issue() from exc
    changed = [r for r in tracks if doc[r] != out[r]]
    if not changed:
        raise RequestIssue("选区已符合该编配，试试另一种风格或扩大选区。")
    if review(out, modern)["verdict"] not in ("pass", "advisory"):
        raise RequestIssue("这次编配未通过检查，原稿已保留。")
    return (
        out,
        focus if focus in changed else changed[0],
        f"{out['genre']}编配 · {len(changed)} 轨更新 · 第 {a + 1}–{b} 拍",
    )


def demo():
    """Fixed regression fixture for interval, lock and version-history exercises."""
    seed = project(True)
    song = material(seed, "First Light", genre="配乐", legacy=True)
    for role in ("upper", "lower"):
        song[role] = seed[role] + [n for n in song[role] if n[1] >= 16]
    # First Light includes a held pitch for the professional interval exercise.
    peak = next(s for s in song["sections"] if s["role"] == "peak")
    a = peak["startQN"] + 4
    song["upper"] = [n for n in song["upper"] if not a <= n[1] < a + 4]
    song["upper"].extend(
        [
            [dynamics.note_id(a), a, 2, 83, 101, 0],
            [dynamics.note_id(a + 2), a + 2, 2, 76, 85, 0],
        ]
    )
    song["upper"].sort(key=lambda n: n[1])
    song["locks"] = seed["locks"]
    return song
