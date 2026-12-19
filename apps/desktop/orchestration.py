"""A bounded planning, rendering and critique loop for entrances, exits and balance."""

import re
from part_writing import one_accent
from session import ROLES, RequestIssue

# Frozen for concorde.run/1 replays. Current requests use intent.cues.
_LEGACY_ALIASES = {
    "upper": "主旋律|钢琴",
    "lower": "对位|副旋律|回应",
    "keys": "和声|弦乐|和弦",
    "bass": "贝斯|低音",
    "pluck": "拨弦|吉他",
    "drums": "鼓组|鼓点|鼓",
}
NUM = r"[0-9一二两三四五六七八九十]+"


def number(s):
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, b = s.split("十", 1)
        return 10 * (number(a) if a else 1) + (number(b) if b else 0)
    if len(s) != 1:
        raise RequestIssue("请用数字写出小节位置。")
    return "零一二三四五六七八九".index(s.replace("两", "二"))


def directives(text, form, *, intent=None):
    """Translate explicit cues to hard time windows, separate from style defaults."""
    length = form["lengthQN"]
    constraints = {}

    def set_rule(r, lo, hi, value):
        if lo < 0 or hi > length or lo >= hi:
            raise RequestIssue("进出位置超出乐曲长度，请检查小节数。")
        c = constraints.setdefault(r, {})
        for t in range(lo, hi):
            if t in c and c[t] != value:
                raise RequestIssue("同一段里有相互冲突的进出要求。")
            c[t] = value

    if intent is not None:
        for role in intent.forbidden:
            set_rule(role, 0, length, False)
        if intent.singleLine:
            for role in ROLES:
                if role != "upper":
                    set_rule(role, 0, length, False)
        for role, action, value in intent.cues:
            if action == "required":
                # No fixed window. The final score must contain this part.
                continue
            if action in ("enter", "exit", "muteFirst", "muteBar", "onlyFirst"):
                at = (value - 1) * 4
                if at >= length:
                    raise RequestIssue("进出位置超出乐曲长度。")
                if action == "enter":
                    if at:
                        set_rule(role, 0, at, False)
                    set_rule(role, at, at + 4, True)
                elif action == "exit":
                    set_rule(role, at, length, False)
                elif action == "muteFirst":
                    set_rule(role, 0, at + 4, False)
                elif action == "muteBar":
                    set_rule(role, at, at + 4, False)
                else:
                    for other in ROLES:
                        set_rule(other, 0, at + 4, other == role)
            elif action == "onlyLast":
                for other in ROLES:
                    set_rule(other, length - 4, length, other == role)
            else:
                parts = form["sections"]
                match = next((s for s in parts if s["name"] == value), None)
                if not match:
                    raise RequestIssue(f"找不到指定段落「{value}」。")
                if action == "onlyIn":
                    for s in parts:
                        set_rule(role, s["startQN"], s["endQN"], s["name"] == value)
                elif action == "enterIn":
                    at = match["startQN"]
                    if at:
                        set_rule(role, 0, at, False)
                    set_rule(role, at, at + 4, True)
        return constraints

    # Version 1 replay keeps the original text parser.
    for r, alias in _LEGACY_ALIASES.items():
        who = f"(?:{alias})"
        if re.search(f"(?:不要|去掉|不用|全曲无){who}", text):
            set_rule(r, 0, length, False)
        for token in re.split(r"[，,。；;、\n]", text):
            if not re.search(who, token):
                continue
            m = re.search(f"第?({NUM})小节", token)
            if m and re.search("进入|进来|加入|才进|退出|离开|停奏", token):
                at = (number(m[1]) - 1) * 4
                if re.search("退出|离开|停奏", token):
                    set_rule(r, at, length, False)
                else:
                    if at:
                        set_rule(r, 0, at, False)
                    set_rule(r, at, min(at + 4, length), True)
            for sec in form["sections"]:
                name = sec["name"]
                if name not in token:
                    continue
                if re.search("才进|才加入|才响", token):
                    a = next(
                        p["startQN"] for p in form["sections"] if p["name"] == name
                    )
                    if a:
                        set_rule(r, 0, a, False)
                    set_rule(r, a, min(a + 4, length), True)
                elif re.search("只在|仅在", token):
                    for part in form["sections"]:
                        set_rule(
                            r, part["startQN"], part["endQN"], part["name"] == name
                        )
            tail = re.search(
                f"(结尾|最后|尾声|开头|前奏)(?:只留|只有|只要|只用){who}", token
            )
            if tail:
                end = tail[1] not in ("开头", "前奏")
                lo, hi = (max(0, length - 4), length) if end else (0, min(4, length))
                for other in ROLES:
                    set_rule(other, lo, hi, other == r)
    return constraints


def schedule(form, phrases, text, levels=None, *, intent=None):
    """Assign foreground, supporting instruments and rests on a beat grid."""
    length = form["lengthQN"]
    genre = form["genre"]
    masks = {r: [False] * length for r in ROLES}
    demands = directives(text, form, intent=intent)
    for idx, q in enumerate(phrases):
        a, b = q["startQN"], q["endQN"]
        part = form["sections"][q["section"]]
        role, energy = part["role"], part["energy"]
        for t in range(a, b):
            if levels is not None:
                energy = levels[t // 4]
            pos, left = t - a, b - t
            active = {"upper"}
            if genre == "摇滚":
                active |= {"bass", "drums", "pluck"}
                if role == "hook":
                    active |= {"keys", "lower"}
                if role == "riff":
                    if pos < min(4, b - a - 1):
                        active.discard("upper")
                    if t < 2:
                        active.discard("bass")
                    if t < 4:
                        active.discard("drums")
                if role == "verse" and left <= 3:
                    active.add("lower")
                if role == "break":
                    active = {"upper", "keys"} if left > 2 else {"upper", "drums"}
            elif genre == "古典":
                if t >= 2:
                    active.add("bass")
                if idx % 2 or role == "develop" or left <= 3:
                    active.add("lower")
                if idx % 2 == 0 or left <= 4:
                    active.add("keys")
                if role in ("variation", "answer", "develop", "return") or idx % 2:
                    active.add("pluck")
                if left <= 2:
                    active.add("drums")
            elif genre == "现代":
                if role != "break":
                    if t >= 4 and pos % 6 < 4:
                        active.add("pluck")
                    if role in ("layer", "shift") or pos < 2:
                        active.add("keys")
                    if role in ("layer", "shift") and pos > 1:
                        active |= {"bass", "drums"}
                    if idx % 2 or role == "layer":
                        active.add("lower")
                    if role == "dissolve" and left <= 4:
                        active = {"upper"}
            else:
                # Each phrase can start or end inside the previous texture.
                if t >= 2 and (energy > 40 or idx % 2 == 0 or left <= 4):
                    active.add("keys")
                if t >= 4 and (energy >= 40 or idx % 2 or left <= 2):
                    active.add("bass")
                if (
                    t >= 6
                    and (pos >= 2 or energy > 74)
                    and role not in ("break", "close", "dissolve")
                ):
                    active.add("pluck")
                if t >= 8 and (
                    energy >= 54 or role in ("hook", "build") or genre == "电子"
                ):
                    active.add("drums")
                if energy >= 74 or (idx % 2 and pos >= 2) or (left <= 2 and idx > 0):
                    active.add("lower")
                if role in ("break", "dissolve", "close"):
                    active = (
                        {"upper", "keys"}
                        if pos < 3
                        else {"upper", "lower"}
                        if left > 2
                        else {"upper"}
                    )
                if role == "peak" and genre == "配乐" and pos < 2:
                    active |= {"keys", "bass", "drums", "lower"}
            if role == "space" and t < 2 and genre != "电子":
                active = {"keys"}
            if pos == 0 and idx % 2 and energy < 70:
                active.discard("pluck")
            if left <= 2 and idx + 1 < len(phrases) and energy < 70:
                active.discard("keys")
            if t >= length - 2 and genre != "摇滚":
                active -= {"drums", "pluck"}
            if t == length - 1 and role == "dissolve":
                active = {"upper"}
            if levels is not None:
                if energy < 25:
                    active -= {"lower", "pluck", "drums"}
                if energy > 78:
                    active |= {"bass", "drums", "keys"}
                if energy > 89:
                    active.add("lower")
            if q["cadence"] and left <= 4:
                active.add("bass")
            for r in ROLES:
                masks[r][t] = demands.get(r, {}).get(t, r in active)
    # A requested single accent has its own window. Never fill it back in.
    if one_accent(text):
        peak = max(form["sections"], key=lambda p: p["energy"])
        at = peak["startQN"]
        masks["pluck"] = [False] * length
        for t in range(at, at + 4):
            masks["pluck"][t] = demands.get("pluck", {}).get(t, True) if intent else True
    return masks, demands


def regions(notes, gap=1):
    """Join nearby attacks while leaving audible gaps visible."""
    groups = []
    for _, t, d, *_ in notes:
        if groups and t <= groups[-1][1] + gap:
            groups[-1][1] = max(groups[-1][1], t + d)
        else:
            groups.append([t, t + d])
    return groups


def facts(doc):
    regions_by_track = {r: regions(doc[r]) for r in ROLES}
    entries = {
        r: spans[0][0] if spans else None for r, spans in regions_by_track.items()
    }
    counts = [
        sum(
            any(s < t + 1 and e > t for s, e in spans)
            for spans in regions_by_track.values()
        )
        for t in range(doc["lengthQN"])
    ]
    return dict(entrances=entries, regions=regions_by_track, voicesPerBeat=counts)


def materialize(notes, mask):
    selected = []
    for n in notes:
        t, d = n[1:3]
        start = t
        stop = round((t + d) * 12) / 12
        while start < stop and not mask[int(start)]:
            start = int(start) + 1
        if start >= stop:
            continue
        end = start
        while end < stop and mask[int(end)]:
            end = min(stop, int(end) + 1)
        note = n.copy()
        note[1], note[2] = start, round((end - start) * 12) / 12
        if start != t:
            note[0] += f"-in{start}"
        if start and not mask[int(start) - 1]:
            note[4] = max(1, note[4] - 6)
        selected.append(note)
    return selected


def govern(doc, plan, tracks, span):
    masks, forced = plan
    bank = {r: doc[r] for r in ROLES}
    for n in bank["pluck"]:
        t = int(n[1])
        if n[0].startswith("ornament-") and t not in forced.get("pluck", {}):
            masks["pluck"][t] = True
    a, b = span
    repairs = []
    for iteration in range(3):
        for r in tracks:
            doc[r] = materialize(bank[r], masks[r])
        metrics = facts(doc)
        if iteration == 2:
            break
        pending = []
        for r in tracks:
            if not doc[r] and bank[r]:
                # Keep at least one playable part unless the artist explicitly excluded it.
                options = [
                    n
                    for n in bank[r]
                    if a <= n[1] < b and forced.get(r, {}).get(int(n[1]), True)
                ]
                if options:
                    n = max(options, key=lambda n: n[4])
                    start = int(n[1])
                    for t in range(start, min(start + 4, b)):
                        if t not in forced.get(r, {}):
                            masks[r][t] = True
                    pending.append((r, "supply_entry", start))
        # A sustained wall of sound makes the next entrance inaudible. Leave a pickup.
        full = 0
        for t, count in enumerate(metrics["voicesPerBeat"]):
            full = full + 1 if count == 6 else 0
            if full >= 8 and t % 4 == 3 and a <= t < b:
                r = "pluck" if "pluck" in tracks else "lower"
                if r in tracks:
                    for k in range(max(a, t - 3), t + 1):
                        if k not in forced.get(r, {}):
                            masks[r][k] = False
                    pending.append((r, "leave_space", t))
                full = 0
        if not pending:
            break
        repairs.extend(pending)
    # A designated one-off pickup survives density repairs, but never a manual rest.
    for n in bank["pluck"]:
        if (
            n[0].startswith("ornament-")
            and "pluck" in tracks
            and n not in doc["pluck"]
            and forced.get("pluck", {}).get(int(n[1]), True)
            and not any(v[0] == n[0] for v in doc["pluck"])
        ):
            doc["pluck"].append(n)
            doc["pluck"].sort(key=lambda x: x[1])
    # Limit simultaneous competing accents in the foreground register.
    leads = {n[1]: n for n in doc["upper"]}
    for r in ("keys", "pluck", "lower"):
        if r not in tracks:
            continue
        for n in doc[r]:
            lead = leads.get(n[1])
            if lead and abs(lead[3] - n[3]) <= 4 and n[4] > lead[4] - 10:
                n[4] = max(1, lead[4] - 10)
                repairs.append((r, "yield_to_lead", n[1]))
    return {"metrics": facts(doc), "repairs": repairs}
