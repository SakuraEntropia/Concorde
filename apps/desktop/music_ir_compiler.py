"""Compile checked selections to intent/1 plus a bounded 480 PPQ score pass."""
from copy import deepcopy
from dataclasses import dataclass
from itertools import combinations

from intent import Intent
from music_ir import marker, tick
from music_theory_catalog import CATALOG, LOCAL, SILENCES, ATTACKS
from performance import PPQ
from scene_suggestions import _canonical_cues
from session import RequestIssue


@dataclass
class Compilation:
    intent: Intent | None
    events: list
    conditions: list
    references: list
    conflicts: list
    warnings: list
    applied: list

    def checked(self):
        if self.conflicts:
            raise RequestIssue(" · ".join(self.conflicts))
        return self.intent


def compile_ir(ir):
    result = Compilation(None, [], [], [], [], list(ir.warnings), [])
    try:
        ir.validate()
        _compile(ir, result)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        result.conflicts.append(str(exc))
    if result.conflicts:
        result.intent = None
    return result


def _compile(ir, out):
    data = deepcopy(ir.base_intent)
    conflicts = out.conflicts
    conflicts.extend(ir.hard_constraints)
    if any(m["target_seconds"] > ir.seconds + 1e-8 for m in ir.time_markers):
        conflicts.append("时间点超出音乐总时长，请增加小节数")
    for ident in ir.track_constraints["inferred_entries"]:
        if ident in ir.accepted_suggestions:
            at = ir.event(ident)["start"]
            data["cues"].append(["drums", "enter", marker(at, ir.bpm, ir.bars)["bar"]])
    cues = _canonical_cues(tuple(tuple(c) for c in data["cues"]))
    data["cues"] = [list(c) for c in cues]
    active = [e for e in ir.timeline_events if e["id"] in ir.accepted_suggestions]
    ranks = {k: 2 for k, v in data.items() if v is not None and v is not False}
    if data["keepLead"] and "upper" in data["forbidden"]:
        conflicts.append("保留主旋律与禁用主旋律冲突")
    for e in active:
        cid, key = e["concept_id"], e["id"]
        c = CATALOG[cid]
        name = c["name_zh"]
        p = e["parameters"]
        lo, hi = tick(e["start"], ir.bpm), tick(e["end"], ir.bpm)
        if hi > ir.bars * 4 * PPQ or e["start"] < 0:
            conflicts.append(name + "超出音乐总时长")
        out.conditions.append(dict(c["model_condition"], id=key, start_tick=lo, end_tick=hi,
                                   track=e["track"], parameters=p.copy(), locked=e["locked"]))
        if e["execution_level"] in ("REFERENCE", "UNSUPPORTED"):
            out.references.append(deepcopy(e))
            continue
        if cid in SILENCES and data["legato"]:
            out.warnings.append("连奏可能跨过休止边界，将在生成后检查")
        if cid in LOCAL:
            if lo < data["preserveFirstBars"] * 4 * PPQ:
                conflicts.append(name + "落在保护范围内")
            if cid == "half_cadence" and (lo != (ir.bars-1) * 4 * PPQ or hi != ir.bars * 4 * PPQ):
                conflicts.append("半终止近似只支持完整末小节")
            if cid in ATTACKS and e["track"] in data["forbidden"]:
                conflicts.append(name + "与全曲禁用声部冲突")
            if cid in ATTACKS and p["duration"] * (2 if cid == "stinger" else 1) > hi - lo:
                conflicts.append(name + "时值超过作用范围")
            if cid == "ostinato" and p["duration"] > PPQ // p["complexity"]:
                conflicts.append("固定音型时值过长，请降低每拍音数或缩短时值")
            if cid == "chromatic_descent" and p["pitch"] - (hi-lo-1)//p["duration"] < 36:
                conflicts.append("半音下行超出工程音域，请提高起始音高或缩短范围")
            if cid in SILENCES and data["pedal"]:
                conflicts.append("请关闭延音踏板以保证休止")
            out.events.append(dict(deepcopy(e), **marker(e["start"], ir.bpm, ir.bars, "tick"), end_tick=hi))
        elif lo or hi != ir.bars * 4 * PPQ:
            conflicts.append(name + "仅支持全曲，请调整范围或取消")
        for field, default in c["intent_patch"].items():
            v = p.get(field, default)
            if field == "techniques":
                data[field] = sorted(set(data[field] + v))
                continue
            rank = (5 if field in ir.locked_parameters.get(key, {}) else
                    4 if field in e["modified"] or e["source"] == "manual" else
                    3 if e["confirmed"] else 2 if e["origin"] == "explicit" else 1)
            prior = ranks.get(field, 0)
            if prior and data[field] != v:
                if rank == prior:
                    conflicts.append(f"{field} 同级要求冲突，请修改或取消一项")
                    continue
                out.warnings.append(f"{field} 采用优先级更高的值 {v if rank > prior else data[field]}")
                if rank < prior:
                    continue
            if field == "keepLead" and v and "upper" in data["forbidden"]:
                conflicts.append("保留主旋律与禁用主旋律冲突")
            ranks[field] = rank
            data[field] = v
    for e in active:
        cid = e["concept_id"]
        patch = CATALOG[cid]["intent_patch"]
        if patch and any(field == "techniques" or data[field] == e["parameters"].get(field, value)
                         for field, value in patch.items()):
            out.applied.append(e["id"])
        if data["keepLead"] and (e["track"] == "upper" and cid in ATTACKS or
                                 cid in ("retrograde", "inversion", "variation")):
            conflicts.append("锁定主旋律与旋律改写冲突")
    for a, b in combinations(active, 2):
        x, y = a["concept_id"], b["concept_id"]
        if a["start"] >= b["end"] or b["start"] >= a["end"]:
            continue
        if x == y and a["track"] == b["track"] and a["start"] == b["start"]:
            conflicts.append("重复建议 · " + CATALOG[x]["name_zh"])
        if y in CATALOG[x]["conflicts"]:
            conflicts.append(f"{CATALOG[x]['name_zh']} 与 {CATALOG[y]['name_zh']} 互斥")
        for pause, hit in ((a, b), (b, a)):
            if (pause["concept_id"] in SILENCES and hit["concept_id"] in ATTACKS and
                    pause["track"] in ("all", hit["track"]) and pause["start"] <= hit["start"] < pause["end"]):
                conflicts.append("休止区间与强制重音冲突")
    out.intent = Intent.from_packet(data)
