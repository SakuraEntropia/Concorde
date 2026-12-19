"""Portable data only. Unknown versions/fields fail closed instead of losing edits."""
from copy import deepcopy
from dataclasses import dataclass, asdict, fields
import json
import math
import re

from intent import Intent
from music_theory_catalog import CATALOG, ATTACKS, SILENCES
from performance import PPQ
from session import RequestIssue, ROLES

SCHEMA = "concorde.music-ir/1"
SOURCES = {"explicit", "rule", "llm", "manual", "confirmed"}
EVENT_FIELDS = set("""id concept_id source origin start end track parameters confirmed locked
execution_level alternatives reason label modified defaults""".split())


def require(test, message="Music IR 数据结构错误"):
    if not test:
        raise RequestIssue(message)


def numeric(v):
    return type(v) in (float, int) and math.isfinite(v)


def tick(seconds, bpm):
    return round(seconds * bpm * PPQ / 60)


def marker(seconds, bpm, bars, mode="nearest_bar"):
    bar = min(bars, max(1, round(seconds * bpm / 240) + 1))
    at = (bar - 1) * 240 / bpm
    return dict(target_seconds=seconds, target_tick=tick(seconds, bpm), bar=bar,
                bar_seconds=at, deviation=at - seconds, actual_tick=None,
                tolerance_ticks=1, alignment_mode=mode)


def tracks(cid):
    if cid in ("minor_second_dissonance", "tritone", "half_cadence"):
        return ("keys",)
    if cid == "rhythmic_dropout":
        return ("drums",)
    if cid in SILENCES or cid == "button_ending":
        return ("all",) if cid in SILENCES else ("keys",)
    if cid in ATTACKS:
        return ROLES
    if CATALOG[cid]["time_scope"] == "global":
        return ("all",)
    return ("all", *ROLES)


def check_parameters(cid, params):
    c = CATALOG[cid]
    require(isinstance(params, dict) and set(params) == set(c["parameters"]), "音乐参数字段不匹配")
    for key, v in params.items():
        limits = c["valid_ranges"][key]
        if type(limits[0]) is int:
            valid = type(v) is int and limits[0] <= v <= limits[1]
        else:
            valid = type(v) is type(limits[0]) and v in limits
        require(valid, f"{c['name_zh']} · {key} 超出范围 {limits}")
    if "interval" in params:
        require(params["pitch"] + params["interval"] <= 84, "音程上方音超过工程音域 84")


@dataclass
class MusicIR:
    raw_text: str
    scene: dict
    narrative_events: list
    global_settings: dict
    bpm: int
    bars: int
    time_markers: list
    music_concepts: list
    accepted_suggestions: list
    rejected_suggestions: list
    locked_parameters: dict
    timeline_events: list
    track_constraints: dict
    hard_constraints: list
    soft_preferences: list
    base_intent: dict
    execution_capabilities: dict
    warnings: list
    meter: str = "4/4"
    ppq: int = PPQ
    schema: str = SCHEMA

    @property
    def seconds(self):
        return self.bars * 240 / self.bpm

    def event(self, ident):
        return next(e for e in self.timeline_events if e["id"] == ident)

    def select(self, ident, enabled, confirm=True):
        event = self.event(ident)
        require(enabled or not event["locked"], "请先解锁这张卡片")
        for group in (self.accepted_suggestions, self.rejected_suggestions):
            if ident in group:
                group.remove(ident)
        (self.accepted_suggestions if enabled else self.rejected_suggestions).append(ident)
        event["confirmed"] = confirm
        if confirm and event["source"] != "manual":
            event["source"] = "confirmed"

    def lock(self, ident, key, enabled):
        event = self.event(ident)
        values = self.locked_parameters.setdefault(ident, {})
        if enabled:
            values[key] = setting(event, key)
            self.select(ident, True)
        else:
            values.pop(key, None)
        event["locked"] = bool(values)
        if not values:
            del self.locked_parameters[ident]

    def change(self, ident, key, value):
        e = self.event(ident)
        require(key not in self.locked_parameters.get(ident, {}), "此参数已锁定")
        require(key in e["defaults"], "未知音乐参数")
        (e["parameters"] if key in e["parameters"] else e)[key] = value
        if key not in e["modified"]:
            e["modified"].append(key)
        e["source"] = "manual"
        self.select(ident, True)

    def validate(self):
        require(self.schema == SCHEMA and self.meter == "4/4" and self.ppq == PPQ,
                "不兼容的 Music IR 版本、拍号或 PPQ")
        require(isinstance(self.raw_text, str) and 0 < len(self.raw_text.strip()) <= 1000)
        for f in fields(self):
            if f.type in (dict, list, str, int):
                require(type(getattr(self, f.name)) is f.type)
        base = Intent.from_packet(self.base_intent)
        require((base.bars, base.bpm) == (self.bars, self.bpm), "总小节或 BPM 与 Intent 不一致")
        require(self.global_settings == {"genre": base.genre})
        track = self.track_constraints
        require(set(track) == {"cues", "forbidden", "locked_notes", "protected_bars", "inferred_entries"})
        require(track["cues"] == self.base_intent["cues"] and track["forbidden"] == self.base_intent["forbidden"]
                and track["protected_bars"] == base.preserveFirstBars)
        require(isinstance(track["locked_notes"], list) and isinstance(track["inferred_entries"], list))
        for lock in track["locked_notes"]:
            require(isinstance(lock, dict) and set(lock) == {"id", "field", "value"} and
                    isinstance(lock["id"], str) and lock["field"] in ("pitch", "velocity") and
                    type(lock["value"]) is int and 1 <= lock["value"] <= 127, "锁定音符格式错误")
        require(set(self.scene) == {"type", "source", "characters", "shots", "emotions", "purpose",
                                    "ending", "restrictions"} and self.scene["source"] in SOURCES)
        for k, v in self.scene.items():
            if k in ("type", "source", "ending"):
                require(isinstance(v, str))
            else:
                require(isinstance(v, list) and all(isinstance(s, str) for s in v))
        require(all(type(v) is str for v in self.warnings + self.hard_constraints + self.soft_preferences))
        for item in self.narrative_events:
            require(isinstance(item, dict) and set(item) == {"text","kind","start","end","source"} and
                    item.get("source") in SOURCES and
                    isinstance(item.get("text"), str) and isinstance(item.get("kind"), str))
            for key in ("start", "end"):
                require(item.get(key) is None or numeric(item[key]) and item[key] >= 0)
        for m in self.time_markers:
            require(isinstance(m, dict) and numeric(m.get("target_seconds")) and m["target_seconds"] >= 0)
            expected = marker(m["target_seconds"], self.bpm, self.bars)
            require(m == expected, "时间标记与速度不一致")
        ids = set()
        for e in self.timeline_events:
            require(isinstance(e, dict) and set(e) == EVENT_FIELDS, "音乐事件含未知或缺失字段")
            ident, cid = e["id"], e["concept_id"]
            require(isinstance(ident, str) and re.fullmatch("[a-z0-9_:-]{1,64}", ident) and
                    ident not in ids, "重复建议或事件标识无效")
            ids.add(ident)
            require(isinstance(e["alternatives"], list) and cid in e["alternatives"] and
                    all(k in CATALOG for k in e["alternatives"]), "未注册的音乐概念")
            require(e["source"] in SOURCES and e["origin"] in SOURCES and
                    type(e["confirmed"]) is bool and type(e["locked"]) is bool)
            require(all(isinstance(e[k], str) for k in ("reason", "label")))
            require(e["execution_level"] == CATALOG[cid]["execution_level"], "执行等级错误")
            require(e["track"] in tracks(cid), "不适用的作用声部")
            require(numeric(e["start"]) and numeric(e["end"]) and
                    0 <= tick(e["start"], self.bpm) < tick(e["end"], self.bpm),
                    "请检查事件起止时间，至少间隔 1 tick")
            check_parameters(cid, e["parameters"])
            defaults = e["defaults"]
            require(isinstance(defaults, dict) and set(defaults) == {"start", "end", "track", *e["parameters"]}
                    and defaults["track"] in tracks(cid) and numeric(defaults["start"]) and numeric(defaults["end"]))
            check_parameters(cid, {k: defaults[k] for k in e["parameters"]})
            require(isinstance(e["modified"], list) and set(e["modified"]) <= set(defaults))
            locks = self.locked_parameters.get(ident, {})
            require(isinstance(locks, dict) and e["locked"] == bool(locks) and
                    all(k in defaults and setting(e, k) == v for k, v in locks.items()), "锁定值已被改变")
        require(all(key in ids and self.event(key)["concept_id"] == "hit_point"
                    for key in track["inferred_entries"]), "推断进鼓标记无效")
        a, b = self.accepted_suggestions, self.rejected_suggestions
        require(len(a + b) == len(ids) and set(a + b) == ids, "建议选择状态重复或缺失")
        require(set(self.locked_parameters) <= set(a), "锁定建议不可取消")
        require(self.music_concepts == [e["concept_id"] for e in self.timeline_events] and
                self.execution_capabilities == {k: CATALOG[k]["execution_level"] for k in self.music_concepts})
        return self

    @property
    def intent(self):
        result = self.compile().intent
        return result.packet() if result else None

    def packet(self):
        return dict(asdict(self.validate()), intent=self.intent)

    def to_json(self):
        return json.dumps(self.packet(), ensure_ascii=False, allow_nan=False, indent=2)

    @classmethod
    def from_packet(cls, data):
        try:
            require(isinstance(data, dict) and set(data) == {"intent", *(f.name for f in fields(cls))},
                    "Music IR 含未知或缺失字段，原文件未更改")
            json.dumps(data, allow_nan=False)
            payload = deepcopy(data)
            snapshot = payload.pop("intent")
            ir = cls(**payload).validate()
            require(snapshot == ir.intent, "已保存的 Intent 与卡片不一致，请检查 IR")
            return ir
        except (KeyError, TypeError, AttributeError, OverflowError, IndexError) as exc:
            raise RequestIssue("Music IR 格式错误") from exc

    @classmethod
    def from_json(cls, text):
        return cls.from_packet(json.loads(text))

    def compile(self):
        from music_ir_compiler import compile_ir
        return compile_ir(self)


def setting(event, key):
    return event["parameters"][key] if key in event["parameters"] else event[key]
