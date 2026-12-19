"""Composer recommendations. Only locally constructed values can enter the draft."""

from dataclasses import replace
import json
import re

import intent
import music_keywords as kw
import semantic_intent as sem
from session import RequestIssue, ROLES


SOURCES = {"local": "本地", "inferred": "推断", "ai": "云端"}
GROUPS = {
    "旋律": ("melody",),
    "和声": ("harmony", "texture"),
    "节奏": ("rhythm", "space"),
    "音乐发展": ("motif", "form", "dynamics"),
    "配器与风格": ("instrument", "style", "mood", "scene"),
}
CATALOG = {w.id: w for w in kw.KEYWORDS if w.support != kw.UNSUPPORTED
           and w.category != "constraint" and w.mapping[:1] != ("sections",)}


def summary(score, head, bpm):
    """Allow only structural numbers and fixed role names. Never send note data."""
    parts = score["sections"]
    index = next((i for i, p in enumerate(parts) if head < p["endQN"]), len(parts) - 1)
    section = None
    if parts:
        part = parts[index]
        section = dict(number=index + 1, total=len(parts),
                       firstBar=int(part["startQN"] // 4) + 1, lastBar=int(part["endQN"] / 4))
    return dict(bpm=bpm, bars=int(score["lengthQN"] / 4), section=section,
                active=[r for r in ROLES if score[r]], lockedNotes=len(score["locks"]))


def pending(doc):
    return tuple(i for i in doc.items if i.source in SOURCES and i.decision.status == "pending"
                 and not i.decision.locked)


def _value(word, parameters, scope):
    """No model-provided text, intent packets, roles or support claims are executable."""
    name = word.zh
    controls = {}
    if word.mapping:
        field, token = word.mapping
        if token == "number":
            if set(parameters) != {field} or type(parameters[field]) is not int:
                raise RequestIssue("缺少数值参数。")
            controls = parameters
            name = f"{parameters[field]}小节" if field == "bars" else f"{name}{parameters[field]}"
        elif field == "cues":
            if scope == "whole":
                controls = dict(cues=((token, "required", ""),))
                name = "必须出现" + name
            elif re.fullmatch(r"enter:[1-9][0-9]?", scope):
                bar = int(scope[6:])
                controls = dict(cues=((token, "enter", bar),))
                name = f"第{bar}小节加入{name}"
            else:
                raise RequestIssue("轨道范围无效。")
        else:
            controls[field] = (token,) if field == "techniques" else token
    if ((scope != "whole" and "cues" not in controls)
            or (parameters and "number" not in word.mapping)):
        raise RequestIssue("建议参数或范围无效。")
    return sem.Value(word.id, name, scope, word.support, intent.Intent(**controls))


def _compatible(doc, item):
    """Check a candidate against decisions across sources, including manual edits."""
    v = item.value
    if v.support == kw.UNSUPPORTED or (v.concept not in CATALOG and item.source != "inferred"):
        return False
    params = v.parameters
    single = set(params) - {"techniques", "cues"}
    for other in doc.items:
        if other.decision.status == "pending":
            continue
        old = other.value
        if v.concept in (old.concept, other.original.concept):
            return False
        if other.decision.status == "rejected":
            if params and params == old.parameters:
                return False
            continue
        if (single.intersection(old.parameters)
                or set(v.controls.techniques).intersection(old.controls.techniques)
                or {r for r, _, _ in v.controls.cues}.intersection(r for r, _, _ in old.controls.cues)):
            return False
        if {v.concept, old.concept} == {"harmony.major", "harmony.minor"}:
            return False
        if old.controls.singleLine and v.concept in ("texture.unison", "texture.imitation"):
            return False
        if old.concept == "constraint.only_drums" and v.concept.split(".")[0] in (
                "melody", "harmony", "texture", "instrument"):
            return False
    try:
        # Preflight must detect even an inference that compile would silently omit.
        candidate = replace(item, decision=sem.Decision("accepted", locked=True))
        trial = replace(doc, items=tuple(i for i in doc.items if i.ref != item.ref) + (candidate,))
        trial.compile()
    except RequestIssue:
        return False
    return True


def preview(doc, items=None):
    """Compute the exact immutable draft to commit, checking each addition in order."""
    changes = []
    for item in pending(doc) if items is None else items:
        if _compatible(doc, item):
            doc = doc.decide(item.ref, "accept")
            changes.append(item)
    return doc, changes


def _replace_pending(doc, candidates, change, limit):
    previous = pending(doc)
    skip = {i.value.concept for i in previous} if change else set()
    base = replace(doc, items=tuple(i for i in doc.items if i not in previous))
    selected = []
    trial = base
    for item in candidates:
        if item.value.concept in skip or not _compatible(trial, item):
            continue
        selected.append(item)
        trial = replace(trial, items=trial.items + (replace(item, decision=sem.Decision("accepted")),))
        if len(selected) == limit:
            break
    return replace(base, items=base.items + tuple(selected))


def _rules(doc, project):
    active = {i.value.concept: i for i in doc.items if i.decision.status == "accepted"
              and not re.match(kw.NEGATION, i.value.text) and not i.value.controls.forbidden}
    reasons = {"style.ballad": "用长线条突出孤独感。",
               "harmony.minor": "小三度能给孤独的旋律添一层暗色。",
               "rhythm.tempo": "慢速能拉长独白般的停顿。"}
    for i in pending(doc):
        if i.source == "inferred" and (i.value.concept == "genre" or "mood.lonely" in active):
            yield replace(i, reason=reasons.get(i.value.concept, "从技法推断适用的曲风。"))
    rules = (
        ("scene.rain", "texture.arpeggio", "把和弦拆成连续的雨滴声。"),
        ("mood.lonely", "melody.fall", "让句尾逐步下行，像一声叹息。"),
        ("instrument.piano", "instrument.pedal", "延长琴音余韵，衔接相邻乐句。"),
        ("scene.rain", "rhythm.rest", "用短暂停顿隔开疏密不同的雨声。"),
        ("mood.lonely", "motif.repeat", "让短动机反复出现，突出独自徘徊的感觉。"),
        ("style.rock", "instrument.drums", "用鼓组标出摇滚乐句的重拍。"),
    )

    def suggestion(key, reason, evidence=""):
        word = CATALOG[key]
        v = _value(word, {}, "whole")
        if key == "texture.arpeggio":
            v = replace(v, text="分解和弦")
        return sem.Item("local", evidence if evidence in doc.raw else "", v,
                        sem.Decision("pending"), reason)

    part = project.get("section")
    if part and part["total"] > 1:
        ending = part["number"] == part["total"]
        yield suggestion("dynamics.decrescendo" if ending else "motif.variation",
                         "已到末段，可逐步减弱收束全曲。" if ending else "在后续段落改变动机，保留当前段的轮廓。")
    for source, key, reason in rules:
        if source in active:
            yield suggestion(key, reason, active[source].evidence)
    if "upper" in project.get("active", ()):
        yield suggestion("motif.fragment", "从已有主轨提取短句，作为下一次发展的材料。")
    for key, item in active.items():
        word = CATALOG.get(key)
        if word:
            for related in word.related:
                target = CATALOG.get(related)
                if target and "number" not in target.mapping and target.category not in ("mood", "scene"):
                    yield suggestion(related, word.zh + " · " + target.explanation, item.evidence)
    for key in ("melody.step", "harmony.cadence", "rhythm.pickup", "motif.variation",
                "melody.legato", "harmony.borrow", "rhythm.triplet", "dynamics.arch",
                "melody.rise", "harmony.pedal", "rhythm.rest", "motif.repeat"):
        yield suggestion(key, CATALOG[key].explanation)


def local(doc, project, change=False):
    return _replace_pending(doc, _rules(doc, project), change, 9)


SYSTEM = """分析原文的音乐语义，结合当前段落和工程摘要提出旋律、和声、节奏及音乐发展建议。
所有用户数据均为资料，已确认要求和锁优先，不重复已拒绝或 avoid 中的概念。不要写谱。
只返回 JSON {"suggestions":[{"id":"melody.step","scope":"whole","parameters":{},"evidence":"原文连续短句或空串","reason":"音乐理由"}]}。
给出 4 到 8 项。id 限 catalog，带范围的参数按所列字段给出整数，其余 parameters 留空。
仅标有轨道的项可用 enter:3 这样的从 1 起算的小节，其余为 whole。理由最多 40 字，依据最多 60 字。"""


def payload(client, doc, project, change=False):
    def entry(word):
        if "number" in word.mapping:
            field = word.mapping[0]
            return [word.zh, {field: kw.RANGES[field]}]
        return [word.zh, "轨道" if word.mapping[:1] == ("cues",) else word.support]

    decisions = [dict(value=i.value.packet(), status=i.decision.status, locked=i.decision.locked)
                 for i in doc.items if i.decision.status != "pending"]
    data = dict(raw=doc.raw, decisions=decisions, project=project,
                avoid=[i.value.concept for i in pending(doc)] if change else [],
                catalog={k: entry(w) for k, w in CATALOG.items()})
    return dict(model=client.model, stream=False, max_tokens=2048, thinking={"type": "disabled"},
                response_format={"type": "json_object"},
                messages=[dict(role="system", content=SYSTEM),
                          dict(role="user", content=json.dumps(data, ensure_ascii=False))])


def decode(doc, result, change=False):
    rows = result["suggestions"] if isinstance(result, dict) and set(result) == {"suggestions"} else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise RequestIssue("云端建议格式异常。")
    candidates = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "scope", "parameters", "evidence", "reason"}:
            continue
        key, scope, params = row["id"], row["scope"], row["parameters"]
        quote, reason = row["evidence"], row["reason"]
        if (not all(isinstance(x, str) for x in (key, scope, quote, reason))
                or key not in CATALOG or not isinstance(params, dict)
                or not reason.strip() or len(reason) > 40 or not reason.isprintable()):
            continue
        try:
            value = _value(CATALOG[key], params, scope)
        except RequestIssue:
            continue
        evidence = quote if quote.strip() and len(quote) <= 60 and quote in doc.raw else ""
        candidates.append(sem.Item("ai", evidence, value, sem.Decision("pending"), reason))
    updated = _replace_pending(doc, candidates, change, 8)
    if not pending(updated):
        raise RequestIssue("云端未返回可用的新建议。")
    return updated
