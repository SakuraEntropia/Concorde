"""Apply explicit score windows before the existing mix, export and replay stages."""
from collections import defaultdict
from copy import deepcopy

from music_ir import require
from music_theory_catalog import ATTACKS, SILENCES
import orchestration
from performance import PPQ, played
from session import ROLES, RequestIssue, review


def _notes(event):
    cid, p = event["concept_id"], event["parameters"]
    lo, hi = event["target_tick"], event["end_tick"]
    pitch, duration = p["pitch"], p["duration"]
    if cid in ("minor_second_dissonance", "tritone"):
        yield lo, duration, pitch
        yield lo, duration, pitch + p["interval"]
    elif cid == "stinger":
        require(2 * duration <= hi - lo, "短句至少需要两个音符时值")
        yield lo, duration, pitch
        yield lo + duration, duration, pitch + p["interval"]
    elif cid in ("chromatic_descent", "ostinato", "tremolo", "drone"):
        step = PPQ // p["complexity"] if cid == "ostinato" else duration
        require(duration <= step, "固定音型时值过长，请降低复杂度或缩短时值")
        for i, at in enumerate(range(lo, hi, step)):
            require(i < 1024, "事件超过单轨音符数量限制")
            note = pitch
            if cid == "chromatic_descent":
                note -= i
            if cid == "ostinato" and i % 4 == 2:
                note += p["interval"]
            require(36 <= note <= 84, "音型超过 36–84 音域，请调整音高或时长")
            yield at, min(hi - at, duration), note
    else:
        yield lo, duration, pitch


def apply_windows(source, score, compilation, modern):
    intent = compilation.checked()
    constraints = orchestration.directives("", score, intent=intent)
    locks = {l["id"] for l in source["locks"]}
    windows, inserts = defaultdict(list), defaultdict(list)
    for e in compilation.events:
        cid, p, role = e["concept_id"], e["parameters"], e["track"]
        lo, hi = e["target_tick"], e["end_tick"]
        if cid in SILENCES or cid == "button_ending":
            for r in ROLES if cid != "rhythmic_dropout" else ("drums",):
                windows[r].append((lo, hi))
        if cid in ATTACKS:
            for at, duration, pitch in _notes(e):
                windows[role].append((at, at + duration))
                inserts[role].append((e, at, duration, pitch))
        if cid == "half_cadence":
            seventh = p["function"] == "V7"
            score["harmony"][-1] = "G:7" if seventh else "G:maj"
            for r, pitches in (("keys", [59, 62, 67] + ([65] if seventh else [])), ("bass", [43])):
                windows[r].append((lo, hi))
                for pitch in pitches:
                    inserts[r].append((e, lo, hi-lo, pitch))
        if cid == "dialogue_underscoring":
            for r in ROLES if role == "all" else (role,):
                for note in score[r]:
                    if lo <= round(note[1] * PPQ) < hi and note[4] > p["velocity"]:
                        if note[0] in locks or (intent.keepLead and r == "upper"):
                            raise RequestIssue("对白力度与锁定音符冲突，请调整作用声部")
                        note[4] = p["velocity"]
    for r in ROLES:
        kept = []
        for note in score[r]:
            start, stop = round(note[1]*PPQ), round((note[1]+note[2])*PPQ)
            for lo, hi in windows[r]:
                if start < hi and stop > lo:
                    require(note[0] not in locks and not (intent.keepLead and r == "upper"),
                            "卡点窗口与受保护音符冲突，请调整时间或声部")
                    stop = min(stop, lo)
            if start < stop:
                if stop - start != round(note[2]*PPQ):
                    note[2] = (stop - start) / PPQ
                kept.append(note)
        for j, (e, at, duration, pitch) in enumerate(inserts[r]):
            require(not any(round(n[1]*PPQ) < at + duration and round((n[1]+n[2])*PPQ) > at
                            and (r not in ("keys", "drums") or n[3] == pitch) for n in kept),
                    "同一声部的卡点音符重叠，请更换音高、位置或声部")
            ident = f"spot:{e['id']}:{r}:{j}"
            kept.append([ident, at/PPQ, duration/PPQ, pitch, e["parameters"]["velocity"], 0])
        score[r] = sorted(kept, key=lambda n: (n[1], n[3]))
        for n in score[r]:
            require(constraints.get(r, {}).get(int(n[1])) is not False,
                    f"{r} 卡点与禁用或进出窗口冲突")
    for r, op, bar in intent.cues:
        if op == "enter":
            require(score[r] and int(score[r][0][1] // 4) == bar - 1, f"{r} 未能在第 {bar} 小节进入")
    for e in compilation.events:
        if e["concept_id"] == "dialogue_underscoring":
            for r in ROLES if e["track"] == "all" else (e["track"],):
                require(all(n[4] <= e["parameters"]["velocity"] for n in score[r]
                            if e["target_tick"] <= round(n[1]*PPQ) < e["end_tick"]),
                        "对白力度上限与区间内的强调音冲突，请缩短对白或调整力度")
        if e["concept_id"] not in SILENCES:
            continue
        for r in ROLES if e["track"] == "all" else (e["track"],):
            require(not any(round(n[1]*PPQ) < e["end_tick"] and
                            round((n[1]+n[2])*PPQ) > e["target_tick"]
                            for n in played(score, r, internal=True)), "休止与演奏或其他音符冲突")
    try:
        intent.contract().verify(source, score)
        require(review(score, modern)["verdict"] in ("pass", "advisory"), "卡点未通过乐谱校验")
    except ValueError as exc:
        raise RequestIssue(f"卡点与乐谱约束不兼容 · {exc}") from exc


def measurements(score, compilation):
    result = []
    notes = {r: played(score, r) for r in ROLES}
    for e in compilation.events:
        item = deepcopy(e)
        role = e["track"]
        if role in ROLES:
            item["actual_tick"] = next((round(n[1]*PPQ) for n in notes[role]
                                        if n[0].startswith("spot:" + e["id"] + ":")), None)
        result.append(item)
    return result
