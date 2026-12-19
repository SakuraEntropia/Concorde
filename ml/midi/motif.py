"""Original exact-motif SFT rows for Concorde. All notes are MIDI pitches.

A fixed monophonic source starts at QN 0. The reply starts at delayQN and
copies all durations (quarter notes, no gaps). B1..B5 are stable reply IDs.
With a draft, only the checked event's pitch can change, and only if unlocked.
No inference about artistic quality or personal preference is made here.
"""
import hashlib
import json
import random


def _dump(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _pitch(p):
    return type(p) is int and 36 <= p <= 84


def replay(prompt, answer):
    """Check the wire response, apply it in memory and verify musical effects.

    Return (event ID, start QN, duration QN, pitch) tuples, or () for a proven
    conflict. Invalid or unauthorized responses raise ValueError.
    """
    req = json.loads(prompt, object_pairs_hook=_object)
    out = json.loads(answer, object_pairs_hook=_object)
    _check(type(req) is dict and type(out) is dict, "objects required")
    editing = "draft" in req
    fields = {"rule", "src", "durQN", "delayQN", "first"}
    if editing:
        fields.update(("draft", "check", "locked"))
    _check(req.keys() == fields, "request fields")
    rule, src, dur = req["rule"], req["src"], req["durQN"]
    start, first = req["delayQN"], req["first"]
    _check(rule in ("imitate", "invert"), "rule")
    _check(type(src) is list and len(src) == 5 and all(map(_pitch, src)), "source")
    _check(type(dur) is list and len(dur) == len(src)
           and all(type(d) in (int, float) and d in (.5, 1, 1.5, 2) for d in dur), "durations")
    _check(type(start) is int and 0 <= start <= 4 and start + sum(dur) <= 16, "time")
    _check(_pitch(first), "first pitch")
    ids = [f"B{i+1}" for i in range(len(src))]
    # Independently integrate directed intervals instead of using the label formula.
    goal = [first]
    for a, b in zip(src, src[1:]):
        goal.append(goal[-1] + (b-a if rule == "imitate" else a-b))
    _check(all(map(_pitch, goal)), "unreachable pitch")
    if editing:
        draft, key, lock = req["draft"], req["check"], req["locked"]
        _check(type(draft) is dict and set(draft) == set(ids)
               and all(map(_pitch, draft.values())), "draft")
        _check(key in ids and type(lock) is bool, "permission")
        required = goal[ids.index(key)]
        _check(all(draft[k] == p for k, p in zip(ids, goal) if k != key), "frozen neighbor")
        if draft[key] == required:
            _check(out == {"op": "keep", "edits": []}, "unnecessary edit")
        elif lock:
            _check(out == {"op": "conflict", "id": key, "locked": draft[key],
                           "required": required, "edits": []}
                   and _pitch(out["locked"]) and _pitch(out["required"]), "lock conflict")
            return ()
        else:
            _check(out.keys() == {"op", "id", "field", "from", "to"}
                   and out["op"] == "patch" and out["field"] == "pitch"
                   and out["id"] == key and _pitch(out["from"]) and out["from"] == draft[key]
                   and _pitch(out["to"]), "unauthorized or stale patch")
            draft[key] = out["to"]
        pitches = [draft[k] for k in ids]
    else:
        _check(out.keys() == {"op", "startQN", "pitch"} and out["op"] == rule
               and type(out["startQN"]) is int and out["startQN"] == start, "plan")
        pitches = out["pitch"]
    _check(pitches == goal and all(map(_pitch, pitches)), "pitch relation")
    return tuple((k, start + sum(dur[:i]), dur[i], pitches[i]) for i, k in enumerate(ids))


def _signature(steps):
    """Identify transpositions, interval inversions and retrogrades together."""
    rev = steps[::-1]
    return min(steps, rev, tuple(-n for n in steps), tuple(-n for n in rev))


def _intervals(notes):
    return tuple(b-a for a, b in zip(notes, notes[1:]))


# Exclude the documented A/B fixtures, including all five-note windows of B,
# and the three-note research/control motifs. Check damaged drafts as well.
_HELD = [(2, -2, 4), (3, -1), (3, -2)]
for _line in ((67, 69, 67, 71, 72, 72, 71, 69), (67, 69, 67, 71, 72, 72, 74, 74),
              (65, 64, 67, 64, 69, 67, 65), (65, 64, 67, 71, 69, 70, 65),
              (65, 64, 67, 71, 69, 67, 65), (65, 64, 67, 64, 69, 73, 71)):
    _HELD.extend(_intervals(_line[i:i+5]) for i in range(len(_line)-4))
_HELD = {_signature(s) for s in _HELD}


def _reserved(steps):
    return any(_signature(steps[i:i+n]) in _HELD
               for n in (2, 3, 4) for i in range(len(steps)-n+1))


def rows(seed=42):
    """Yield 420 families, each with six verified, related training or validation rows."""
    rng = random.Random(seed)
    used = set()
    count = 0
    for _ in range(100000):
        steps = tuple(rng.choice((-5, -4, -3, -2, -1, 1, 2, 3, 4, 5)) for _ in range(4))
        sig = _signature(steps)
        if sig in used or _reserved(steps):
            continue
        src = [rng.randint(64, 73)]
        for step in steps:
            src.append(src[-1] + step)
        first = src[0] - rng.choice((5, 7, 9, 12))
        plain = [first + (p - src[0]) for p in src]
        mirror = [first - (p - src[0]) for p in src]
        if not all(map(_pitch, src + plain + mirror)):
            continue
        i = rng.randrange(1, len(src))
        rule = rng.choice(("imitate", "invert"))
        goal = plain if rule == "imitate" else mirror
        bad = goal.copy()
        bad[i] += rng.choice((-4, -2, -1, 1, 2, 4))
        damaged = _intervals(bad)
        other = _signature(damaged)
        if not _pitch(bad[i]) or other in used or _reserved(damaged):
            continue
        used.update((sig, other))
        family = "motif/" + ",".join(map(str, sig))
        split = "validation" if int(hashlib.sha256(family.encode()).hexdigest(), 16) % 10 == 0 else "train"
        at = rng.randrange(3)
        request = dict(rule="imitate", src=src, durQN=rng.choices([.5, 1, 1.5, 2], k=5),
                       delayQN=at, first=first)

        def row(task, prompt, response):
            prompt, answer = _dump(prompt), _dump(response)
            replay(prompt, answer)
            return dict(source="original", id=f"{family}/{seed}/{task}", family=family,
                        split=split, task="motif_" + task, prompt=prompt, answer=answer)

        yield row("imitate", request, dict(op="imitate", startQN=at, pitch=plain))
        yield row("invert", dict(request, rule="invert"), dict(op="invert", startQN=at, pitch=mirror))
        later = rng.randint(at + 1, 4)
        yield row("delay", dict(request, delayQN=later), dict(op="imitate", startQN=later, pitch=plain))
        ids = [f"B{j+1}" for j in range(len(src))]
        key = ids[i]
        review = dict(request, rule=rule, draft=dict(zip(ids, bad)), check=key, locked=False)
        patch = {"op": "patch", "id": key, "field": "pitch", "from": bad[i], "to": goal[i]}
        yield row("repair", review, patch)
        yield row("conflict", dict(review, locked=True),
                  dict(op="conflict", id=key, locked=bad[i], required=goal[i], edits=[]))
        yield row("keep", dict(review, draft=dict(zip(ids, goal)), locked=rng.choice((True, False))),
                  dict(op="keep", edits=[]))
        count += 1
        if count == 420:
            return
    raise RuntimeError("could not draw 420 disjoint motif families")
