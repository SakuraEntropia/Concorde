"""Offline spotting for 4/4 scores. Keep picture time and card choices outside intent/1."""

from dataclasses import dataclass, fields, replace
from math import isfinite
import re
import unicodedata

from edit_contract import number
import intent
from intent import Intent
from session import RequestIssue


@dataclass(frozen=True)
class Suggestion:
    id: str
    label: str
    theory_tag: str
    patch: dict
    default_selected: bool = False


@dataclass(frozen=True)
class Analysis:
    raw_text: str
    bpm: int
    parsed: Intent
    time_markers: tuple[tuple[float, int], ...]
    summary_tags: tuple[str, ...]
    suggestions: tuple[Suggestion, ...]


_MUTE = getattr(intent, "MUTE", r"(?:没有|不要|不用|不带|无|别|不能|不|禁用|禁止|禁|去掉|去除|取消|移除|no)(?:再|用|加入|加|打|出现|有|任何)*")


def _canonical_cues(cues):
    """The public 0.8.2 parser does not yet expose canonical_cues."""
    if hasattr(intent, "canonical_cues"):
        return intent.canonical_cues(cues)
    merged = set(cues)
    for role, action, bar in cues:
        if action != "enter":
            continue
        for other, op, n in cues:
            if other != role:
                continue
            if (op == "enter" and n != bar or op == "muteFirst" and n >= bar
                    or op == "muteBar" and n == bar or op == "exit" and n <= bar):
                raise RequestIssue(f"第{bar}小节首次进入和轨道进出要求冲突。")
            if op == "muteFirst":
                merged.discard((role, op, n))
    return tuple(sorted(merged))


_DRUMS = rf"(?:{intent.ALIASES['drums']})"
_DIGIT = "[一二两三四五六七八九]"
_TIME = re.compile(
    r"(?<![\d.零一二两三四五六七八九十百])(?<!\d:)(?P<prefix>前|第)?\s*"
    r"(?:(?P<minutes>\d+):(?P<clock>[0-5]\d(?:\.\d+)?)(?![\d:])秒?"
    rf"|(?:(?P<seconds>\d+(?:\.\d+)?)|(?P<chinese>{_DIGIT}?十{_DIGIT}?|{_DIGIT}|零))\s*秒)"
    rf"(?:\s*(?P<mute>(?:{_MUTE}|不要进|别进){_DRUMS})"
    r"|\s*[,、:]?\s*(?:时|处|开始)?(?:突然|剧情|画面)*"
    rf"(?:(?P<enter>(?:才|再)?(?:进入|加入|进|加){_DRUMS}|{_DRUMS}(?:才)?(?:进入|进场|进))"
    r"|(?P<turn>反转|爆发|(?:进入)?高潮)))?"
)


def _extract(text):
    events = []

    def collect(match):
        seconds = float(match["seconds"] or match["clock"] or number(match["chinese"]))
        if match["minutes"]:
            seconds += 60 * float(match["minutes"])
        if not isfinite(seconds * 1000):
            raise RequestIssue("时间标记超出范围。")
        event = None
        if match["mute"]:
            event = "muteFirst" if match["prefix"] == "前" else "muteBar"
        elif match["enter"]:
            event = "enter"
        elif match["turn"]:
            event = "turn"
        events.append((seconds, event))
        # Isolate time from numeric controls. A plot twist is not melodic retrograde.
        if event == "turn":
            return match["turn"].replace("反转", "转折")
        return "此刻"

    request = _TIME.sub(collect, unicodedata.normalize("NFKC", text))
    return request, events


def _spot(parsed, events, markers):
    """Only one first entrance is possible. Prefer explicit drums to implied hits."""
    if "drums" in parsed.forbidden or any(
        role == "drums" and action in ("enter", "enterIn", "onlyIn", "onlyLast")
        for role, action, _ in parsed.cues
    ):
        return parsed
    cues = parsed.cues
    if not any(role == "drums" for role, _, _ in cues):
        muted = max((markers[s] - 1 for s, event in events if event == "muteFirst"), default=0)
        if muted:
            cues += (("drums", "muteFirst", muted),)
        cues += tuple(("drums", "muteBar", markers[s]) for s, event in events if event == "muteBar")
    for kind in ("enter", "turn"):
        for sec, event in events:
            bar = markers[sec]
            if event != kind or bar <= parsed.preserveFirstBars:
                continue
            if any(r != "drums" and op == "onlyFirst" and n >= bar for r, op, n in parsed.cues):
                continue
            try:
                combined = _canonical_cues((*cues, ("drums", "enter", bar)))
            except RequestIssue:
                # Never displace a written mute or exit with an inferred entrance.
                continue
            return replace(parsed, cues=combined)
    return replace(parsed, cues=_canonical_cues(cues)) if cues != parsed.cues else parsed


def _cards(text):
    # Fresh patches per analysis, including the nested technique lists.
    cards = []
    if re.search("台词|对白|旁白|说话|别太吵", text):
        cards.append(Suggestion("dialogue", "给台词让出空间", "降低密度 + 增加留白",
                                {"density": 30, "space": 75}, True))
    if re.search("反转|卡点|突然|特写|爆发", text):
        cards.append(Suggestion("pause", "反转前骤停半拍蓄力", "休止留白",
                                {"techniques": ["休止"], "tension": "先扬后抑"}, True))
    if re.search("紧张|压迫|慌张|悬疑|追逐", text):
        cards.append(Suggestion("tension", "高潮处制造尖锐张力", "切分节奏 + 偏暗音色",
                                {"light": 25, "syncopation": True}))
    if re.search("悬念|留白|别结束|开放", text):
        cards.append(Suggestion("open_end", "结尾留悬念不落地", "呼吸留白",
                                {"techniques": ["呼吸"], "space": 70}))
    for card in (
        Suggestion("keep_lead", "锁住主旋律，只改伴奏与鼓", "保留主旋律", {"keepLead": True}),
        Suggestion("build", "情绪逐步推高", "渐强张力", {"tension": "渐强"}),
        Suggestion("timing", "律动更贴近真人演奏", "人性化律动", {"timing": 55}),
    ):
        if len(cards) >= 3:
            break
        if "tension" in card.patch and any("tension" in c.patch for c in cards):
            continue
        cards.append(card)
    return tuple(cards)


def _timestamp(seconds):
    minutes, rest = divmod(round(seconds * 1000), 60000)
    return f"{minutes:02}:{rest // 1000:02}.{rest % 1000:03}".rstrip("0").rstrip(".")


def analyze(text: str, genre: str, bpm: int = 108) -> Analysis:
    """Use the requested tempo, falling back to the project tempo for spotting."""
    if not text or not text.strip():
        raise RequestIssue("请输入音乐要求。")
    if len(text) > 1000:
        raise RequestIssue("请输入 1000 字以内的音乐要求。")
    request, events = _extract(text)
    parsed = intent.parse(request, genre)
    if parsed.cues:
        parsed = replace(parsed, cues=_canonical_cues(parsed.cues))
    bpm = parsed.bpm or bpm
    lo, hi = intent.RANGES["bpm"]
    if type(bpm) is not int or not lo <= bpm <= hi:
        raise RequestIssue(f"bpm 请使用 {lo} 到 {hi} 的整数。")
    limit = parsed.bars or intent.RANGES["bars"][1]
    markers = {}
    for sec, _ in events:
        markers[sec] = max(1, min(limit, round((sec * bpm / 60.0) / 4.0) + 1))
    parsed = _spot(parsed, events, markers)
    tags = [parsed.genre]
    if parsed.bars:
        tags.append(f"{parsed.bars} 小节")
    tags.append(f"{bpm} BPM")
    tags.extend(f"{_timestamp(sec)} ≈ 第{bar}小节" for sec, bar in markers.items())
    return Analysis(text, bpm, parsed, tuple(markers.items()), tuple(tags), _cards(text))


_FIELDS = {f.name for f in fields(Intent)}


def _merge_list(key, previous, value):
    if not isinstance(value, (list, tuple)):
        raise RequestIssue("建议中的列表格式错误。")
    if key in ("techniques", "forbidden"):
        if any(not isinstance(v, str) for v in value):
            raise RequestIssue("技法和禁用轨道请使用名称。")
        return tuple(sorted(set(previous).union(value)))
    size = 3 if key == "cues" else 2
    if any(not isinstance(row, (list, tuple)) or len(row) != size for row in value):
        raise RequestIssue("段落或轨道指令格式错误。")
    rows = tuple(tuple(row) for row in value)
    return rows if key == "sections" else previous + rows


def apply(analysis: Analysis, selected_ids: set[str] | list[str]) -> tuple[Intent, str]:
    """Merge in display order. Later scalar choices win, track constraints accumulate."""
    selected = set(selected_ids)
    base = analysis.parsed
    changes = {}
    notes = []
    for card in analysis.suggestions:
        if card.id not in selected:
            continue
        notes.append(f"{card.label}（{card.theory_tag}）")
        for key, value in card.patch.items():
            if key not in _FIELDS:
                raise RequestIssue("未知音乐参数。")
            previous = changes.get(key, getattr(base, key))
            if isinstance(previous, tuple):
                value = _merge_list(key, previous, value)
            changes[key] = value
    if not notes:
        return base, ""
    # Validate all fields together, including the final bar count and forbidden roles.
    result = replace(base, **changes)
    if "cues" in changes:
        result = replace(result, cues=_canonical_cues(result.cues))
    return result, "；".join(notes)
