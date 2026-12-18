"""Phrase-level composition. Source relations are musical time addresses, not display names."""


def plan(form):
    sections = form["sections"]
    genre = form["genre"]
    result = []
    themes = {}
    secondary = None
    for idx, part in enumerate(sections):
        a, b = part["startQN"], part["endQN"]
        role = part["role"]
        size = (b - a) // 4
        # Give a statement and its answer room to diverge at the cadence.
        split = size >= 4 and role not in ("break", "close", "outro")
        bounds = [a, a + 4 * (size // 2), b] if split else [a, b]
        if role == "develop":
            bounds = list(range(a, b, 8)) + [b]
        first = themes.get(part["theme"])
        for j, (t, end) in enumerate(zip(bounds, bounds[1:])):
            source = None
            shift = 0
            key = "C"
            cadence = ""
            action = "statement"
            if first is not None and role in ("hook", "verse", "riff", "outro"):
                source = first[j % len(first)]
                action = "recall" if role == "hook" else "variation"
            elif genre == "古典" and role == "return":
                if j and secondary is not None:
                    source = secondary
                    shift = 5
                    action = "tonic_return"
                else:
                    source = 0
                    action = "recall"
            elif role == "develop":
                source = 0
                action = "sequence"
                shift = (-3, 0, 2, 5)[j % 4]
            elif role in ("invert", "variation", "return"):
                source = 0
                action = {
                    "invert": "invert",
                    "variation": "diminish",
                    "return": "recall",
                }[role]
            elif genre == "现代":
                if t:
                    source = 0
                    action = "phase" if role in ("shift", "layer") else "thin"
            elif (
                genre == "配乐"
                and t
                and role in ("build", "peak", "dissolve", "close", "space")
            ):
                source = 0
                action = {
                    "build": "sequence",
                    "peak": "diminish",
                    "dissolve": "augment",
                    "close": "augment",
                    "space": "augment",
                }[role]
                shift = 5 if role == "peak" else 2 if role == "build" else 0
            elif j:
                source = a
                action = "answer"
            elif first is not None:
                source = first[0]
                action = "recall"
            if genre == "古典":
                if role == "answer":
                    key = "G"
                    if not j:
                        secondary = t
                        action = "contrast"
                if role == "develop":
                    cadence = "half" if end == b else ""
                elif role in ("theme", "answer", "return", "close"):
                    cadence = "authentic" if end == b else "half"
            elif genre in ("流行", "抒情") and role not in ("hook", "break"):
                cadence = "half" if end != b or role == "build" else "authentic"
            elif genre == "配乐" and end == form["lengthQN"] and role != "dissolve":
                cadence = "authentic"
            if source is None or source >= t:
                source = None
                if action not in ("contrast", "statement"):
                    action = "statement"
            result.append(
                dict(
                    section=idx,
                    startQN=t,
                    endQN=end,
                    sourceQN=source,
                    action=action,
                    shift=shift,
                    key=key,
                    cadence=cadence,
                )
            )
        themes.setdefault(part["theme"], bounds[:-1])
    return result


def shape_harmony(harmony, phrases, span):
    for phrase in phrases:
        a, b = phrase["startQN"], phrase["endQN"]
        if not span[0] <= a < b <= span[1]:
            continue
        i, j = a // 4, b // 4
        if phrase["action"] == "recall" and phrase["cadence"] == "":
            src = phrase["sourceQN"] // 4
            for k in range(j - i):
                harmony[i + k] = harmony[src + k % (i - src)]
        if phrase["key"] == "G":
            harmony[i:j] = [
                ("G:maj", "A:min7", "D:7", "G:maj")[k % 4] for k in range(j - i)
            ]
        if phrase["cadence"]:
            dominant, tonic = (
                ("D:7", "G:maj") if phrase["key"] == "G" else ("G:7", "C:maj")
            )
            if phrase["cadence"] == "half":
                harmony[j - 1] = dominant
            else:
                if j - i >= 2:
                    harmony[j - 2] = dominant
                harmony[j - 1] = tonic


def voice_lead(out, phrases, source_doc=None):
    """Realize operations on pitch AND onset/duration from already realized phrases."""
    melody = out["upper"]
    old = source_doc["upper"] if source_doc else []

    def create(t, d, p, v):
        return [f"upper-{int(t * 4)}-0", t, d, max(36, min(84, p)), min(120, v), 0]

    for q in phrases:
        a, b, origin = q["startQN"], q["endQN"], q["sourceQN"]
        op = q["action"]
        part = out["sections"][q["section"]]
        local = [n for n in melody if a <= n[1] < b]
        if not local:
            continue
        v = 65 + part["energy"] // 3
        if op == "contrast":
            local = [
                create(t, d, pitch, v)
                for t, d, pitch in (
                    (a, 1.5, 71),
                    (a + 1.5, 0.5, 69),
                    (a + 2, 1, 67),
                    (a + 3, 1, 69),
                )
            ] + [n for n in local if n[1] >= a + 4]
        if origin is not None:
            source_end = next(p["endQN"] for p in phrases if p["startQN"] == origin)
            src = [n for n in (old or melody) if origin <= n[1] < source_end]
            if not src:
                src = [n for n in melody if origin <= n[1] < source_end]
            if src:
                if op in ("recall", "tonic_return", "variation", "answer"):
                    duration = min(source_end - origin, b - a)
                    if op in ("variation", "answer"):
                        duration = min(duration, 4)
                    copied = [
                        create(
                            a + t - origin,
                            min(d, origin + duration - t),
                            p + q["shift"],
                            v + (4 if (t - origin) % 4 == 0 else 0),
                        )
                        for _, t, d, p, _, _ in src
                        if t < origin + duration
                    ]
                    local = copied + [n for n in local if n[1] >= a + duration]
                else:
                    # Reuse a short cell at different rates, with exact quarter-beat arithmetic.
                    cell = src[: 3 if op in ("phase", "thin") else 4]
                    local = []
                    step = {"diminish": 0.5, "augment": 2, "thin": 2}.get(op, 1)
                    t = a
                    k = 0
                    while t < b:
                        cycle = k // len(cell)
                        phase = (t - part["startQN"]) // 4 + 1 if op == "phase" else 0
                        p = cell[int((k + phase) % len(cell))][3]
                        if op == "invert":
                            p = 2 * cell[0][3] - p
                        elif op == "sequence":
                            p += (0, 2, 4, 2)[cycle % 4]
                        local.append(
                            create(
                                t,
                                min(step, b - t),
                                p + q["shift"],
                                v + (4 if k % len(cell) == 0 else 0),
                            )
                        )
                        k += 1
                        t += step
        if q["cadence"]:
            tonic = 67 if q["key"] == "G" else 72
            target = tonic - 5 if q["cadence"] == "half" else tonic
            # Suspended question or leading-tone resolution over the final chord.
            local = [n for n in local if n[1] < b - 3]
            for n in local:
                n[2] = min(n[2], b - 3 - n[1])
            local.extend(
                [
                    create(b - 3, 1, target + (2 if q["cadence"] == "half" else -1), v),
                    create(b - 2, 2, target, v - 5),
                ]
            )
        # Preserve a sustained, reachable dramatic peak for the counterpoint operation.
        if part["role"] == "peak" and out["genre"] == "配乐":
            crest = part["startQN"] + 4 * ((part["endQN"] - part["startQN"]) // 8)
            if (
                a <= crest
                and crest + 2 <= b
                and not (q["cadence"] and crest + 2 > b - 3)
            ):
                local = [n for n in local if not crest <= n[1] < crest + 2]
                local.extend([create(crest, 1, 81, 105), create(crest + 1, 1, 81, 96)])
        melody = sorted(
            [n for n in melody if not a <= n[1] < b] + local, key=lambda n: n[1]
        )
    out["upper"] = melody


def signature(notes, start, end):
    return [(n[1] - start, n[2], n[3]) for n in notes if start <= n[1] < end]


def inspect(doc):
    """Check realized music, including edits after generation. Do not trust labels."""
    results = []
    phrases = plan(doc)
    for q in phrases:
        a, b, src = q["startQN"], q["endQN"], q["sourceQN"]
        actual = signature(doc["upper"], a, b)
        cadence = None
        if q["cadence"]:
            tonic = 67 if q["key"] == "G" else 72
            pitch = tonic - 5 if q["cadence"] == "half" else tonic
            root = 36 + pitch % 12
            cadence = bool(
                actual
                and actual[-1][2] == pitch
                and any(
                    n[1] <= b - 1 < n[1] + n[2] and n[3] % 12 == root % 12
                    for n in doc["bass"]
                )
            )
        retained = None
        if src is not None and q["action"] in (
            "recall",
            "tonic_return",
            "answer",
            "variation",
        ):
            stop = min(
                4,
                b - a - 3 if q["cadence"] else b - a,
                next(p["endQN"] for p in phrases if p["startQN"] == src) - src,
            )
            original = signature(doc["upper"], src, src + stop)
            retained = bool(
                original
                and [(t, d, p + q["shift"]) for t, d, p in original]
                == signature(doc["upper"], a, a + stop)
            )
        results.append(dict(**q, cadenceMet=cadence, headRetained=retained))
    return results
