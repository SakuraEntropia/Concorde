"""Deterministic spotting and proposal editing. No remote provider is constructed here."""
from copy import deepcopy
from dataclasses import replace
import re
import unicodedata
from typing import Protocol

from intent import ALIASES
from edit_contract import number
from music_ir import MusicIR, marker, require, tracks
from music_theory_catalog import CATALOG, ATTACKS, SILENCES
from scene_suggestions import analyze, _TIME, _extract
from session import RequestIssue

class SemanticProvider(Protocol):
    def suggest(self, raw_text: str) -> dict: ...


OPTIONS = {
    "tension": ["pedal_point", "ostinato", "chromaticism", "minor_second_dissonance"],
    "ending": ["half_cadence", "delayed_resolution", "abrupt_cutoff", "drone", "unresolved_dominant"],
    "cold": ["minor_second_dissonance", "chromatic_descent", "stinger", "tritone"],
    "pause": ["general_pause", "rhythmic_dropout"],
    "build": ["build_up", "riser", "orchestral_build"],
    "impact": ["impact", "dramatic_accent", "braam"],
    "sparse": ["sparse_texture", "register_separation", "underscoring"],
}
TERMS = {s.lower(): k for k, c in CATALOG.items()
         for s in (c["name_en"], c["name_zh"], *c["aliases"])}
PATTERN = re.compile("|".join(
    (r"(?<![a-z])" + re.escape(s) + r"(?![a-z])") if s.isascii() else re.escape(s)
    for s in sorted(TERMS, key=len, reverse=True)), re.I)
BAR = re.compile(r"第\s*([0-9一二两三四五六七八九十]+)\s*小节")
SPAN = re.compile(r"(\d+(?:\.\d+)?)\s*秒?\s*(?:到|至|[-~–])\s*第?(\d+(?:\.\d+)?)\s*秒")
ENDINGS = {"half_cadence", "button_ending", "abrupt_cutoff", "authentic_cadence",
           "delayed_resolution", "unresolved_dominant", "deceptive_cadence"}


def _scope(cid, start, end, total, beat, ending=False):
    c = CATALOG[cid]
    track = ATTACKS[cid][0] if cid in ATTACKS else tracks(cid)[0]
    if c["time_scope"] == "global":
        return 0, total, track
    if cid in ENDINGS or ending:
        width = {"button_ending": 1, "abrupt_cutoff": .5}.get(cid, 4)
        return total - width * beat, total, track
    if start is None:
        start = total / 2 if cid in SILENCES or cid in ATTACKS and cid not in (
            "drone", "ostinato", "tremolo", "chromatic_descent") else 0
    if end is None:
        beats = {"general_pause": .5, "rhythmic_dropout": 1, "chromatic_descent": 2,
                 "drone": 8, "ostinato": 8, "tremolo": 4, "dialogue_underscoring": 8}
        width = beats.get(cid, 1 if cid in ATTACKS else 4)
        end = min(total, start + beat * width) if start < total else start + beat * width
    return start, end, track


def _configure(e, cid, start, end, track):
    c = CATALOG[cid]
    params = c["default_values"].copy()
    e.update(concept_id=cid, execution_level=c["execution_level"], parameters=params,
             start=start, end=end, track=track, modified=[], locked=False,
             defaults=dict(params, start=start, end=end, track=track))


def _index(ir):
    ir.music_concepts = [e["concept_id"] for e in ir.timeline_events]
    ir.execution_capabilities = {k: CATALOG[k]["execution_level"] for k in ir.music_concepts}


def switch(ir, ident, cid):
    e = ir.event(ident)
    require(cid in e["alternatives"] and not e["locked"], "请先解锁，或选择卡片内的方案")
    start, end = e["start"], e["end"]
    if CATALOG[e["concept_id"]]["time_scope"] == "global":
        start = end = None
    _configure(e, cid, *_scope(cid, start, end, ir.seconds, 60 / ir.bpm, ident == "ending"))
    e["source"] = "manual"
    ir.select(ident, True)
    _index(ir)


def _restore(ir, old):
    for prev in old.timeline_events:
        key = prev["id"]
        if not (prev["confirmed"] or prev["locked"] or prev["modified"]):
            continue
        current = next((e for e in ir.timeline_events if e["id"] == key), None)
        if not current or prev["concept_id"] not in current["alternatives"]:
            if not prev["locked"]:
                if key in old.accepted_suggestions:
                    ir.warnings.append("已移出不再匹配的建议 · " + prev["label"])
                continue
            ir.warnings.append("保留原文已移除的锁定卡片 · " + prev["label"])
            current = deepcopy(prev)
            ir.timeline_events.append(current)
        elif current["concept_id"] != prev["concept_id"]:
            switch(ir, key, prev["concept_id"])
        for k in set(prev["modified"]) | set(old.locked_parameters.get(key, {})):
            (current["parameters"] if k in prev["parameters"] else current)[k] = (
                prev["parameters"][k] if k in prev["parameters"] else prev[k])
        current.update(source=prev["source"], modified=prev["modified"].copy(), locked=prev["locked"])
        if prev["locked"]:
            ir.locked_parameters[key] = old.locked_parameters[key].copy()
        ir.select(key, key in old.accepted_suggestions, prev["confirmed"])


def analyze_scene(raw_text, genre="配乐", bpm=108):
    """Let the scene cards resolve competing dynamics before committing an Intent."""
    if not raw_text or len(raw_text) > 1000:
        return analyze(raw_text, genre, bpm)
    def mask_curve(match):
        concept = CATALOG[TERMS[match[0].lower()]]
        return "手法" if "tension" in concept["intent_patch"] else match[0]

    # Keep original words and time ranges for the editable IR. The ordinary
    # workbench still rejects conflicting whole-song curves during parsing.
    timing_text = PATTERN.sub(mask_curve, raw_text)
    return replace(analyze(timing_text, genre, bpm), raw_text=raw_text)


def translate(raw_text, genre="配乐", bpm=108, analysis=None, selected=None, project=None,
              previous=None, provider: SemanticProvider | None = None):
    a = analysis or analyze_scene(raw_text, genre, bpm)
    require(raw_text == a.raw_text, "分析与输入文本不同")
    text = unicodedata.normalize("NFKC", raw_text)
    bpm = a.bpm
    beat = 60 / bpm
    bars = a.parsed.bars or 16
    total = bars * 4 * beat
    scene_type = next((s for s in ("纪录片", "短剧", "漫剧", "广告", "游戏PV") if s in text.replace(" ", "")), None)
    if scene_type is None:
        inferred = next((s for s, p in (("游戏PV", "boss|废墟|游戏"), ("广告", "产品|品牌|logo"),
                                         ("漫剧", "觉醒|压制"), ("短剧", "女主|男主|对白|反转"))
                         if re.search(p, text, re.I)), "影视")
    scene = dict(type=scene_type or inferred, source="explicit" if scene_type else "rule",
                 characters=re.findall("女主|男主|主角|敌人|Boss|反派", text, re.I),
                 shots=[], emotions=[], purpose=[], ending="", restrictions=[])
    events, story, warnings, hard = [], [], [], []
    markers = dict(a.time_markers)
    points, dialogues, direct, entries = [], [], [], []
    clauses = re.split("[,。;!?！？\n]+", text)
    ranges = {}
    for clause in clauses:
        if not clause.strip():
            continue
        start = end = None
        kind = "action"
        if span := SPAN.search(clause):
            start, end = map(float, span.groups())
            markers[start] = markers[end] = None
            if start >= end:
                hard.append("时间范围的终点必须晚于起点")
        elif m := _TIME.search(clause):
            seconds = _extract(m[0])[1][0][0]
            if m["prefix"] == "前":
                start, end = 0, seconds
            else:
                start = seconds
        elif bar := BAR.search(clause):
            start = (number(bar[1]) - 1) * 4 * beat
            require(start >= 0, "小节号从 1 开始")
            markers[start] = None
        if re.search("对白|台词|旁白|说话", clause) and not re.search("(?:没有|无|不要)(?:对白|台词|旁白|说话)", clause):
            kind = "dialogue"
            dialogues.append((start, end))
        elif re.search("镜头|切到|切换|特写|远景|黑屏", clause):
            kind = "shot"
            scene["shots"].append(clause)
        if re.search("压制|觉醒|紧张|压迫|一凉|悬念|激烈|逐渐|慌张|爆发|高级|干净", clause):
            scene["emotions"].append(clause)
            if kind == "action":
                kind = "emotion"
        if re.search("让|希望|需要|记忆点|强调|反转|发现", clause):
            scene["purpose"].append(clause)
        if re.search("结尾|最后|黑屏|收住", clause):
            scene["ending"] = clause
        if re.search("保留|锁|不要|禁止|无鼓|禁鼓|不能|不改", clause):
            scene["restrictions"].append(clause)
        story.append(dict(text=clause, kind=kind, start=start, end=end, source="explicit"))
        if start is not None and end is None and re.search(
                "反转|卡点|爆发|镜头|切到|切换|出现|觉醒|登场|战斗|特写|高潮|强制重音|必须重音", clause):
            points.append((start, clause))
        if start is not None and end is None and _TIME.search(clause):
            tail = clause[_TIME.search(clause).start():]
            for role, alias in ALIASES.items():
                who = f"(?:{alias})"
                for op, action in (("enter", "进入|进场|加入|进|首次进入"), ("exit", "退出|退场|停奏")):
                    if re.search(rf"(?:(?:{action}){who}|{who}(?:{action}))", tail, re.I) and not re.search("不要|别进|禁", tail):
                        entries.append((role, op, start))
        for match in PATTERN.finditer(clause):
            cid = TERMS[match[0].lower()]
            if re.search("(?:不要|不加|不使用|不用|禁用|取消|无|别用)(?:使用|加)?$", clause[:match.start()]):
                continue
            if cid == "accent" and "重音" in clause and any(c == clause for _, c in points):
                continue
            if cid == "repetition" and "重复建议" in clause:
                continue
            direct.append((cid, start, end, clause))
            ranges[cid] = (start, end)

    # Let the new card own its legacy patch, so declining it cannot leak via parse().
    def mask(m):
        cid = TERMS[m[0].lower()]
        if cid == "preserve_lead" or cid == "pizzicato":
            return m[0]
        if any(k == cid for k, *_ in direct):
            return "音乐手法"
        return m[0]
    clean = PATTERN.sub(mask, text).replace("反转", "转折")
    base = analyze(clean, genre, bpm).parsed if clean != text else a.parsed
    cues = set(a.parsed.cues)
    inferred_entries = []
    if not entries and any(re.search("反转|爆发|高潮", clause) for _, clause in points):
        # An inferred entrance must disappear when the associated recommendation is declined.
        for index, (t, clause) in enumerate(points):
            cue = ("drums", "enter", dict(a.time_markers).get(t))
            if cue in cues and not re.search(r"第\s*\d+小节.*鼓", text):
                cues.remove(cue)
                inferred_entries.append(f"hit:{index}")
    for role, op, t in entries:
        if op == "enter" and role in a.parsed.forbidden:
            hard.append(f"{role} 全曲禁用与指定进入冲突")
        else:
            cues.add((role, op, marker(t, bpm, bars)["bar"]))
    for role in ALIASES:
        if len({t for r, op, t in entries if (r, op) == (role, "enter")}) > 1:
            hard.append(f"{role} 有多个首次进入时间")
    if re.search("改写主旋律|主旋律改写|重写主旋律|改写旋律", text) and (
            a.parsed.keepLead or "preserve_lead" in ranges):
        hard.append("主旋律已保护，请取消改写或解除保护")
    base = replace(base, bars=bars, bpm=bpm, cues=tuple(sorted(cues)), keepLead=False,
                   forbidden=a.parsed.forbidden)
    if not a.parsed.bars:
        warnings.append("未指定长度，采用 16 小节")
    if project and not project.get("upper") and ("preserve_lead" in ranges or a.parsed.keepLead):
        warnings.append("当前主旋律为空，保留后该轨仍将为空")
    if project and project.get("locks"):
        warnings.append(f"保留工程中的 {len(project['locks'])} 项音符锁")
    if project and (project.get("shape", {}).get("curve") or project.get("automation")):
        warnings.append("已有曲线或自动化可能改变力度与演奏结果")
    selected_ids = []

    def add(key, cid, label, reason, start=None, end=None, source="rule", default=True):
        options = OPTIONS.get(key, [cid])
        if source == "rule" and any(k == cid and (s is None or s == start) for k, s, *_ in direct):
            return
        if any(e["id"] == key for e in events):
            return
        e = dict(id=key, origin=source, source=source, label=label, reason=reason,
                 alternatives=options.copy(), confirmed=False)
        _configure(e, cid, *_scope(cid, start, end, total, beat, key == "ending"))
        events.append(e)
        if default:
            selected_ids.append(key)

    for cid, start, end, clause in direct:
        count = sum(e["concept_id"] == cid for e in events)
        key = f"term:{cid}:{count}"
        add(key, cid, CATALOG[cid]["plain_label"], clause, start, end, "explicit")
        if cid in ("crescendo", "decrescendo") and start is not None:
            events[-1].update(start=start, end=end or total)
            events[-1]["defaults"].update(start=start, end=end or total)
    if a.parsed.keepLead and "preserve_lead" not in ranges:
        add("keep_lead", "preserve_lead", "保留已有主旋律", "原文要求保护主旋律", source="explicit")
    for i, (start, end) in enumerate(dialogues):
        add(f"dialogue:{i}", "dialogue_underscoring", "让音乐给人物对白让出空间",
            "对白区间压低伴奏力度", start, end)
    if dialogues or re.search("干净|别太吵", text):
        add("sparse", "sparse_texture", "少弹一些，让声音更干净", "用全曲密度和留白控制背景")
    anchor = points[0][0] if points else next((t for _, op, t in entries if op == "enter"),
                                               next(iter(markers), total / 2))
    if re.search("一凉|反转|安静一下|骤停|屏住|突然觉醒|爆发|特写|卡点", text) and anchor > 0:
        add("pause", "general_pause", "反转前让观众屏住呼吸", "在强调点前留出半拍空白",
            max(0, anchor - beat / 2), anchor)
    for i, (t, clause) in enumerate(points):
        label = "让鼓组在这个镜头进入" if f"hit:{i}" in inferred_entries else "让这一刻落在画面上"
        add(f"hit:{i}", "hit_point", label, clause, t,
            source="explicit" if re.search("强制重音|必须重音|卡点", clause) else "rule")
    if re.search("一凉|寒意|骗她|发冷", text):
        add("cold", "minor_second_dissonance", "戒指出现时让人心里一凉" if "戒指" in text else "让人心里一凉",
            "用相邻双音制造短暂摩擦", anchor)
    if re.search("悬念|别结束|不要有结束|开放式|留白|不落地", text):
        add("ending", "half_cadence", "让结尾保留未解开的疑问", "末小节用属和弦代替稳定收束")
    if re.search("觉醒|压制|蓄力", text):
        add("build", "build_up", "把被压住的力量推起来", "逐步积累能量")
        add("contrast", "dynamic_contrast", "拉开觉醒前后的强弱", "两次起伏可替代渐强", default=False)
    if re.search("冲击力|觉醒|重击", text):
        add("impact", "impact", "让鼓点砸下来", "低鼓模拟冲击瞬态", anchor,
            default="drums" not in base.forbidden)
    if re.search("战斗|追逐|搏斗", text):
        add("pulse", "ostinato", "让战斗持续向前冲", "用反复节奏推动动作", anchor)
    if re.search("产品|记忆点|品牌", text):
        add("brand", "stinger", "让人记住产品亮相的瞬间", "用两个短音形成声音标志", anchor)
    if re.search("收住|干脆结束|logo", text, re.I):
        add("button", "button_ending", "最后一下干净收住", "末拍强调后切断余音")
    if re.search("废墟|远景|荒凉", text):
        add("atmosphere", "drone", "让空旷的画面透出不安", "用持续低音铺底", 0,
            anchor if anchor > 0 else None)
    if re.search("逐渐|慢慢推高|渐渐逼近", text):
        add("rise", "crescendo", "让危险慢慢逼近", "使用全曲渐强曲线")
    if re.search("boss|登场", text, re.I):
        add("boss", "dramatic_accent", "让登场更有分量", "叠加低音重击", points[-1][0] if points else anchor)
    if re.search("黑屏|戛然而止", text):
        add("cut", "abrupt_cutoff", "在黑屏处突然切断", "尾部留半拍静默")
    if re.search("紧张|压迫|慌张|悬疑|追逐", text):
        add("tension", "pedal_point", "让紧张感一直悬着", "可用低音、节奏或不协和音程", default=False)
    if provider is not None:
        try:
            out = provider.suggest(raw_text)
            require(type(out) is dict and set(out) == {"concepts"} and type(out["concepts"]) is list
                    and len(out["concepts"]) <= 12 and all(type(k) is str and k in CATALOG for k in out["concepts"]))
            for k in out["concepts"]:
                if not any(e["concept_id"] == k for e in events):
                    add("llm:" + k, k, CATALOG[k]["plain_label"], "可选语义服务建议", source="llm", default=False)
        except Exception:
            warnings.append("语义服务不可用或输出不合规，已采用离线规则")
    for key, cid in (("keep_lead", "preserve_lead"), ("build", "build_up"), ("timing", "humanized_timing")):
        if len(events) < 3 and not any(e["concept_id"] == cid for e in events):
            add(key, cid, CATALOG[cid]["plain_label"], "可选编配", default=False)
    packet = base.packet()
    ir = MusicIR(raw_text, scene, story, {"genre": base.genre}, bpm, bars,
                 [marker(t, bpm, bars) for t in sorted(markers)], [], selected_ids,
                 [e["id"] for e in events if e["id"] not in selected_ids], {}, events,
                 dict(cues=packet["cues"], forbidden=packet["forbidden"],
                      locked_notes=deepcopy((project or {}).get("locks", [])),
                      protected_bars=base.preserveFirstBars, inferred_entries=inferred_entries),
                 hard, scene["emotions"].copy(), packet, {}, warnings)
    if previous:
        _restore(ir, previous)
    if selected is not None:
        for e in events:
            ir.select(e["id"], e["id"] in selected)
    _index(ir)
    return ir
