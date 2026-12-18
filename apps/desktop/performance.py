"""One deterministic performance map shared by SMF, internal synth and plugins."""

from automation import note_transform

PPQ = 480


def pedal_events(doc, role):
    if not doc.get("performance", {}).get("pedal") or role != "upper":
        return []
    # Catch the piano after an attack and lift before the next harmony.
    bars = {}
    for n in doc[role]:
        bars.setdefault(int(n[1] // 4), n[1])
    return [
        (t, level)
        for i, start in bars.items()
        if start + 0.1 < 4 * i + 3.95
        for t, level in ((start + 0.05, 100), (4 * i + 3.95, 0))
    ]


def played(doc, role, internal=False):
    perf = doc.get("performance", {})
    strength = perf.get("timing", 0)
    legato = perf.get("legato", False) and role in ("upper", "lower", "bass")
    sustain = internal and role == "upper" and perf.get("pedal", False)
    notes = []
    project = note_transform(doc, role)
    for note in doc[role]:
        n = project(note)
        # Keep downbeats and the kick as references. Backbeats lag slightly,
        # eighth-note offbeats get a repeatable push/pull within the bar.
        t = n[1]
        phase = round(t * PPQ) % PPQ
        ticks = 34 if phase == 240 else 6 if phase else 0
        if role == "drums" and n[3] == 36:
            ticks = 0
        if role == "drums" and n[3] == 38:
            ticks += 9
        if role == "bass":
            ticks //= 2
        delay = min(round(ticks * strength / 100), round(n[2] * PPQ / 3))
        n[1] = round(t * PPQ + delay) / PPQ
        n[2] = round((t + note[2] - n[1]) * PPQ) / PPQ
        notes.append(n)
    notes.sort(key=lambda n: n[1])
    if legato:
        for n, nxt in zip(notes, notes[1:]):
            gap = nxt[1] - n[1] - n[2]
            if 0 <= round(gap * PPQ) <= PPQ // 5 and n[3] != nxt[3] and nxt[1] % 4:
                n[2] = nxt[1] - n[1] + min(18 / PPQ, nxt[2] / 3)
    if sustain:
        for n in notes:
            n[2] = max(n[2], int(n[1] // 4) * 4 + 3.95 - n[1])
    return notes
