"""Deterministic, versioned musical controls. No raw prompt or provider state."""

from dataclasses import asdict, dataclass, fields, replace
import re
import unicodedata

import edit_contract as ec
import score_checks
from session import RequestIssue, ROLES
from song_form import AUTO, FREE, GENRES, genre_for, named_sections
from music_keywords import (
    ALIASES, CURVES, PARAMETERS, RANGES, SWITCHES, TECHNIQUES, TEMPOS, TOGGLES,
    NUMERIC_CUES, SECTION_CUES, MUTE, TEMPO_LABELS,
)
import music_keywords as keywords

SCHEMA = "concorde.intent/1"


@dataclass(frozen=True)
class Intent:
    genre: str = FREE
    bars: int | None = None
    bpm: int | None = None
    density: int | None = None
    light: int | None = None
    space: int | None = None
    timing: int | None = None
    tension: str | None = None
    legato: bool | None = None
    pedal: bool | None = None
    syncopation: bool | None = None
    ornament: bool | None = None
    techniques: tuple = ()
    sections: tuple = ()  # (name, bars)
    cues: tuple = ()  # (track, action, one-based bar or section name)
    forbidden: tuple = ()
    preserveFirstBars: int = 0
    keepLead: bool = False
    singleLine: bool = False
    requireLastBar: bool = False
    tensionWindows: tuple = ()  # (normalized bar expression, curve), omitted when empty

    def __post_init__(self):
        if self.genre not in GENRES[1:] or self.tension not in (None, *CURVES):
            raise RequestIssue("不支持的音乐类型或张力曲线。")
        for name, (lo, hi) in RANGES.items():
            value = getattr(self, name)
            if value is not None and not (type(value) is int and lo <= value <= hi):
                raise RequestIssue(f"{name} 请使用 {lo} 到 {hi} 的整数。")
        for name in SWITCHES:
            if getattr(self, name) is not None and type(getattr(self, name)) is not bool:
                raise RequestIssue(f"{name} 请指定开、关或自动。")
        if (
            type(self.preserveFirstBars) is not int
            or not 0 <= self.preserveFirstBars <= (self.bars or 64)
            or any(type(x) is not bool for x in (self.keepLead, self.singleLine, self.requireLastBar))
            or not set(self.forbidden) <= set(ROLES)
            or not set(self.techniques) <= {*TECHNIQUES, "动机", "拨弦单次"}
        ):
            raise RequestIssue("乐谱保护范围或技法无效。")
        if self.sections and (
            len(self.sections) > 12
            or any(
                type(n) is not int or n < 1 or not isinstance(s, str)
                or not 1 <= len(s) <= 20 or not s.isprintable()
                for s, n in self.sections
            )
            or sum(n for _, n in self.sections) != self.bars
        ):
            raise RequestIssue("段落表和总小节数不一致，或段落超出范围。")
        self.curves(self.bars or 64)
        for role, action, value in self.cues:
            if role not in ROLES or not (
                action in NUMERIC_CUES and type(value) is int and 1 <= value <= (self.bars or 64)
                or action in SECTION_CUES and isinstance(value, str) and len(value) <= 20
                or action == "required" and value == ""
            ):
                raise RequestIssue("乐器进出位置超出乐曲范围。")
            if role in self.forbidden and action not in ("muteFirst", "muteBar", "exit"):
                when = f"第{value}小节首次进入" if action == "enter" else "必须出现"
                raise RequestIssue(
                    f"{ec.TRACK_NAMES[role]}已全曲禁用，无法同时满足「{when}」。请取消禁用或移除演奏要求。"
                )

    def curves(self, bars):
        return score_checks.curves(self.tensionWindows, bars, self.tension)

    def packet(self):
        data = asdict(self)
        for key in ("techniques", "forbidden", "sections", "cues"):
            data[key] = [list(v) if isinstance(v, tuple) else v for v in data[key]]
        if self.tensionWindows:
            data["tensionWindows"] = [list(row) for row in self.tensionWindows]
        else:
            del data["tensionWindows"]
        return dict(schema=SCHEMA, **data)

    @classmethod
    def from_packet(cls, packet):
        if not isinstance(packet, dict):
            raise RequestIssue("音乐意图需要 JSON 对象。")
        data = dict(packet)
        data.setdefault("tensionWindows", [])
        if data.pop("schema", None) != SCHEMA or set(data) != {f.name for f in fields(cls)}:
            raise RequestIssue("无法识别音乐意图版本或字段。")
        for key in ("techniques", "forbidden", "sections", "cues", "tensionWindows"):
            if not isinstance(data[key], list):
                raise RequestIssue("音乐意图列表格式错误。")
            if key in ("techniques", "forbidden"):
                if any(not isinstance(v, str) for v in data[key]):
                    raise RequestIssue("技法和禁用轨道请使用名称。")
                data[key] = tuple(sorted(set(data[key])))
            else:
                size = 3 if key == "cues" else 2
                if any(not isinstance(v, list) or len(v) != size for v in data[key]):
                    raise RequestIssue("段落或轨道指令格式错误。")
                data[key] = tuple(tuple(v) for v in data[key])
        return cls(**data)

    def override(self, **changes):
        if set(changes) - {*RANGES, *SWITCHES, "genre", "tension"}:
            raise RequestIssue("未知音乐参数。")
        return replace(self, **changes)

    def with_values(self, changes):
        """Parse the same field values in the CLI and desktop editor."""
        values = {}
        for key, raw in changes.items():
            raw = raw.strip()
            if raw in ("", "null", "自动"):
                values[key] = None
            elif key in RANGES:
                if not raw.isdecimal():
                    raise RequestIssue(f"{key} 需要整数。")
                values[key] = int(raw)
            elif key in SWITCHES:
                if raw not in ("开", "关", "true", "false"):
                    raise RequestIssue(f"{key} 请使用 true 或 false。")
                values[key] = raw in ("开", "true")
            else:
                values[key] = raw
        return self.override(**values)

    def contract(self):
        intro = max(
            (n if op == "muteFirst" else n - 1 for r, op, n in self.cues
             if r == "drums" and op in ("muteFirst", "enter")), default=0
        )
        preferences = []
        labels = dict(genre="类型", density="密度", light="明暗", space="留白", timing="律动偏移",
                      pedal="踏板", legato="连奏", syncopation="切分", ornament="装饰音", tension="张力")
        for key, label in labels.items():
            value = getattr(self, key)
            if value not in (None, FREE):
                if key in SWITCHES:
                    value = "开" if value else "关"
                preferences.append((key, f"{label} · {value}", 1, None))
        preferences.extend(("techniques:" + name, name, 1, None) for name in self.techniques)
        return ec.Contract(
            self.bars, self.preserveFirstBars, self.forbidden, self.singleLine,
            self.keepLead, intro, self.requireLastBar,
            sections=self.sections, cues=self.cues, preferences=tuple(preferences),
            tensionWindows=self.tensionWindows, bpm=self.bpm,
            requiredEntries=tuple(
                (r, value if action == "enter" else None)
                for r, action, value in self.cues if action in ("enter", "required")
            ),
        )

    def tokens(self):
        result = set(self.techniques)
        if self.tension:
            result.add(self.tension)
        if self.syncopation is not None:
            result.add("切分" if self.syncopation else "整拍")
        if self.ornament is not None:
            result.add("装饰" if self.ornament else "不要装饰")
        return frozenset(result)


def _integer(digits):
    if digits.startswith("一百"):
        return 100 + ec.number(digits[2:].lstrip("零") or "零")
    return ec.number(digits)


LABELS = "|".join(item[1] for item in PARAMETERS) + "|" + TEMPO_LABELS
ASSIGN = r"(?:设为|调到|调成|为|[:=])?"


def normalize(text, *, structured=False):
    """Keep arrows, decimal points, signs and fractions meaningful."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"-\s*>|⇒|⟶", "→", text)
    if structured:
        # Commas can join a subject and cue. Sentence breaks never do.
        text = re.sub(r"[。;；!?！？\n]+|(?<!\d)\.|\.(?!\d)", "。", text)
        text = re.sub(r"[，,、]+", "，", text)
        # User-defined section names are data, even when they look like English keywords.
        text = "".join(part if "→" in part else _english(part) for part in re.split("([，。])", text))
    else:
        text = re.sub(r"[，,、。;；!?！？\n]+|(?<!\d)\.|\.(?!\d)", "，", text)
    text = re.sub(r"(?<=\d)\s+(?=\d)", "，", text)
    text = re.sub(r"[\s‘’“”\"'《》【】]+", "", text).strip("，。")
    text = re.sub(r"(\d+)bars?", r"\1小节", text)
    try:
        text = re.sub(
            rf"({ec.NUM})(?=[-~至到–—]第?{ec.NUM}小节)",
            lambda m: str(_integer(m[1])), text,
        )
        text = re.sub(
            rf"((?:一百)?{ec.NUM}|一百)(?=小节|个?半音|拍|bpm)",
            lambda m: str(_integer(m[1])), text,
        )
        return re.sub(
            rf"((?:{LABELS}){ASSIGN})(一百[零一二两三四五六七八九十]*|[零一二两三四五六七八九十]+)(?!点|些)",
            lambda m: m[1] + str(_integer(m[2])), text,
        )
    except ValueError as exc:
        raise RequestIssue("请用数字表示小节和参数。") from exc


def _number(text, pattern, name):
    matches = {int(match[1]) for match in re.finditer(pattern, text)}
    if len(matches) > 1:
        raise RequestIssue(f"{name} 存在互相冲突的数值。")
    return next(iter(matches), None)


def _parameters(text):
    params = {}
    if re.search(rf"(?:{LABELS}){ASSIGN}-?\d+\.\d+|\d+\.\d+(?:小节|bpm)", text):
        raise RequestIssue("小节数、速度和演奏参数请使用整数。")
    for name, alias, high, low in PARAMETERS:
        value = _number(text, rf"(?:{alias}){ASSIGN}(-?\d+)(?!\d|小节|bpm)", name)
        if value is None:
            if re.search(low, text):
                value = keywords.LEVELS[name][1]
            elif re.search(high, text):
                value = keywords.LEVELS[name][0]
            if name == "density" and "紧张" in text:
                value = max(keywords.BY_ID["mood.tense"].mapping[1], value or 0)
        params[name] = value
    params["bpm"] = _number(
        text, rf"(?:{TEMPO_LABELS}){ASSIGN}(-?\d+)(?!\d|小节)", "bpm"
    )
    suffix = _number(text, r"(-?\d+)(?:bpm|拍/分钟?)", "bpm")
    if suffix is not None:
        if params["bpm"] not in (None, suffix):
            raise RequestIssue("速度要求冲突。")
        params["bpm"] = suffix
    if params["bpm"] is None:
        params["bpm"] = next((bpm for bpm, words in TEMPOS if re.search(words, text)), None)
    for name, words in TOGGLES:
        if re.search(rf"{keywords.NEGATION}(?:{words})", text):
            params[name] = False
        elif re.search(words, text):
            params[name] = True
    if re.search(keywords.STRAIGHT, text):
        params["syncopation"] = False
    return params


@dataclass(frozen=True)
class TrackAction:
    concept: str
    role: str
    action: str
    scope: int | str  # one-based bar, prefix length, section name, or "" for whole song


@dataclass(frozen=True)
class Analysis:
    intent: Intent
    hits: tuple[keywords.Hit, ...]
    actions: tuple[TrackAction, ...]


def _tracks(text, actions=None):
    cues, banned = set(), set()
    bar = r"(?:从第?|在第?|第)(\d+)小节(?:开始|起)?，?"
    must = r"(?<!不)(?:必须|务必)(?:要)?"
    enter = (
        rf"(?:{must})?(?:首次|第一次)?"
        r"(?:进入|进来|加入|才进|进场|开始演奏|响起|开始打|才加入|加|进|打|入)"
    )
    leave = "退出|离开|停奏|停止|撤掉|退场"

    def record(role, action, scope, phrase):
        if action == "forbid":
            banned.add(role)
        else:
            cues.add((role, action, scope))
        if actions is not None:
            word = re.search(ALIASES[role], phrase)[0]
            actions.append(TrackAction(keywords.lookup(word)[0].id, role, action, scope))

    def consume_windows(text, role, patterns):
        for action, pattern in patterns:
            def consume(match):
                n = int(match[1])
                op = "muteFirst" if action == "muteBar" and n == 1 else action
                record(role, op, n, match[0])
                return "，"
            text = re.sub(pattern, consume, text)
        return text

    def mute_range(match):
        first, last = map(int, match.groups())
        if not 1 <= first <= last <= 64:
            raise RequestIssue("请按先后顺序指定 1 到 64 小节内的静音范围。")
        # Keep the existing packet format and per-bar checks, including replay.
        for n in range(first, last + 1):
            record(role, "muteFirst" if n == 1 else "muteBar", n, match[0])
        return "，"

    # Bind explicit bar + instrument pairs for ALL roles before allowing a
    # preceding instrument to supply the subject of a bare "第 N 小节进入".
    for role, alias in ALIASES.items():
        who = f"(?:{alias})"
        interval = r"第?(\d+)[-~至到–—]第?(\d+)小节，?"
        rest = r"(?:静音|留白|休止|不响|不进|不出现)"
        text = re.sub(rf"{interval}(?:{MUTE}{who}|(?:让)?{who}{rest})", mute_range, text)
        text = re.sub(rf"{who}{interval}{rest}", mute_range, text)
        text = consume_windows(text, role, (
            ("muteBar", rf"{bar}(?:让)?{who}{rest}"),
            ("muteBar", rf"{MUTE}{bar}(?:让)?(?:{who}{enter}|{enter}{who})"),
            ("muteBar", rf"{bar}{who}(?:不要|别|不)(?:进入|加入|进场|进|响)"),
            ("muteFirst", rf"前(\d+)小节，?{MUTE}{who}"),
            ("muteFirst", rf"{who}前(\d+)小节(?:静音|不响|不进|不出现)"),
            ("muteBar", rf"第(\d+)小节，?{MUTE}{who}"),
            ("onlyFirst", rf"前(\d+)小节，?(?:只留|只有|只要|只用){who}"),
            ("enter", rf"{bar}(?:让)?(?:{who}{enter}|{enter}{who})"),
            ("exit", rf"{bar}(?:让)?(?:{who}(?:{leave})|(?:{leave}){who})"),
        ))
    for role, alias in ALIASES.items():
        who = f"(?:{alias})"
        # Across a comma only a standalone subject can carry over.
        subject = rf"(?:{who}(?:必须|务必)?|(?:^|(?<=[，。])){who}，)"
        text = consume_windows(text, role, (
            ("muteBar", rf"{MUTE}{subject}{bar}{enter}"),
            ("enter", rf"{subject}{bar}{enter}"),
            ("exit", rf"{subject}{bar}(?:{leave})"),
        ))
        for action, value, rule in (
            ("forbid", "", rf"{MUTE}{who}|{who}(?:全程|全曲)?(?:禁用|禁止出现)"),
            ("required", "", rf"(?:^|[，。+])入{who}(?=$|[，。+])|{must}(?:出现|有|加入|使用|包含|进){who}|{who}{must}(?:出现|进入|加入|发声|演奏)"),
            ("onlyFirst", 1, rf"(?:开头|前奏)(?:只留|只有|只要|只用){who}"),
            ("onlyLast", "", rf"(?:结尾|最后|尾声)(?:只留|只有|只要|只用){who}"),
            ("onlyIn", None, rf"{who}(?:只在|仅在)([^，。]{{1,20}}?)(?:出现|演奏|响起|[，。]|$)"),
            ("enterIn", None, rf"(?:^|[，。])([^，。]{{1,20}}?)(?:才进|才加入|才响){who}"),
        ):
            for match in re.finditer(rule, text):
                record(role, action, match[1] if value is None else value, match[0])
    return text, canonical_cues(cues), banned


def canonical_cues(cues):
    """Validate combined windows, including cues assembled by the semantic editor."""
    cues = set(cues)
    # "首次进入" already entails silence before that bar.
    for role, op, n in sorted(cues):
        if op == "enter":
            for cue in sorted(cues):
                if cue[0] != role:
                    continue
                _, other, at = cue
                if (
                    other == "muteFirst" and at >= n or other == "muteBar" and at == n
                    or other == "exit" and at <= n or other == "enter" and at != n
                ):
                    raise RequestIssue(
                        f"{ec.TRACK_NAMES[role]}第{n}小节首次进入与其他进出要求冲突，请调整进入或静音范围。"
                    )
                if other in ("muteFirst", "required"):
                    cues.remove(cue)
    return tuple(sorted(cues))


def _english(text):
    """Resolve English phrases before compacting spaces between words."""
    def convert(match):
        word = match[0]
        if not word.isascii() or word in ("bpm", "tempo"):
            return word
        item = keywords.lookup(word)[0]
        return item.zh if item.mapping else word
    return keywords.LEXEMES.sub(convert, text)


def _aliases(text):
    parts = []
    pos = 0
    for hit in keywords.scan(text):
        item = keywords.BY_ID[hit.id]
        field = item.mapping[0] if item.mapping else None
        replacement = hit.text
        if hit.negated and (field in (*RANGES, "genre", "techniques", "tension")
                            or item.category == "constraint"):
            replacement = "，"
        elif hit.negated and field in (*SWITCHES, "cues") and not re.search(
            keywords.NEGATION + "$", text[:hit.start]
        ):
            replacement = "不要" + hit.text
        elif field in ("genre", "tension") or hit.id == "mood.tense":
            replacement = item.zh
        parts.extend((text[pos:hit.start], replacement))
        pos = hit.end
    return "".join(parts) + text[pos:]


def analyze(request, genre=AUTO, *, partial=False):
    """Explain lexical matches and explicit track commands outside the saved packet."""
    actions = []
    intent = _parse(request, genre, partial, actions)
    return Analysis(intent, tuple(keywords.scan(request)), tuple(actions))


def parse(request, genre=AUTO, *, partial=False):
    return _parse(request, genre, partial, None)


CURVE_SCOPE = (rf"(?:前半段|后半段|(?:(?:前|最后|后|第){ec.NUM}|"
               rf"第?{ec.NUM}[-~至到–—]第?{ec.NUM})小节)")


def _parse(request, genre, partial, actions):
    """Extract independent overrides. Missing values inherit the current project."""
    if len(request) > 1000:
        raise RequestIssue("请输入 1000 字以内的音乐要求。")
    text = normalize(request, structured=True)
    if not text:
        raise RequestIssue("请输入音乐要求。")
    sections = ()
    if "→" in text:
        line = next(part for part in re.split("[，。]", text) if "→" in part)
        rows = named_sections(line)
        sections = tuple((name, n) for name, n, _, _ in rows)
        text = text.replace(line, "，")
    text = _aliases(text)
    scoped = []

    def collect(match):
        scoped.append((match[1], match[2]))
        return "，"

    text = re.sub(rf"({CURVE_SCOPE})，?(?:逐步|逐渐)?(" + "|".join(CURVES) + ")", collect, text)
    kind = genre_for(text, genre)
    text, cues, banned = _tracks(text, actions)
    contract = ec.from_request(text)
    banned.update(contract.forbidden)
    if "drums" in banned and re.search(keywords.ONLY_DRUMS, text):
        raise RequestIssue("鼓组不能同时禁用和单独演奏，请取消禁鼓或移除只要鼓的要求。")
    bars = _number(
        text, r"(?<![第前后最\d])(?<!续写)(?<!再写)(?<!接着写)(?<!延长)(-?\d+)小节(?!后|内|开始|处)", "bars"
    )
    if bars is None:
        bars = contract.totalBars
    if sections:
        total = sum(n for _, n in sections)
        if bars is not None and bars != total:
            raise RequestIssue("指定的小节数与段落表不一致。")
        bars = total
    if partial:
        # Never resize or retime an entire song from a local selection.
        bars, sections, contract = None, (), ec.Contract()
    curves = [k for k in CURVES if k in text]
    if len(curves) > 1:
        raise RequestIssue(f"全曲「{curves[0]}」与「{curves[1]}」冲突，请分开指定小节或取消一项。")
    tension = curves[0] if curves else None
    techniques = {
        item.zh for hit in keywords.scan(text)
        if not hit.negated and (item := keywords.BY_ID[hit.id]).mapping[:1] == ("techniques",)
    }
    if "倒影" in techniques and re.search(r"动机[^，。]*倒影|倒影[^，。]*动机", text):
        techniques.add("动机")
    if re.search(r"(拨弦|吉他)[^，。]{0,6}(只响一次|点缀一下|只出现一次)", text):
        techniques.add("拨弦单次")
    params = _parameters(text)
    if partial:
        params["bpm"] = None
    return Intent(
        genre=kind, bars=bars, sections=sections,
        tension=tension, tensionWindows=tuple(scoped),
        techniques=tuple(sorted(techniques)), cues=cues,
        forbidden=tuple(sorted(banned)), preserveFirstBars=contract.preserveFirstBars,
        keepLead=contract.keepLead, singleLine=contract.singleLine,
        requireLastBar=contract.requireLastBar, **params,
    )


def cloud_request(request):
    """Only replace fully covered instructions. Keep free-form creative context."""
    text = _aliases(normalize(request, structured=True))
    text, _, _ = _tracks(text)
    for _, alias, high, low in PARAMETERS:
        text = re.sub(rf"(?:{alias}){ASSIGN}[-0-9]+%?|{high}|{low}", "", text)
    for _, words in TEMPOS:
        text = re.sub(words, "", text)
    for _, words in TOGGLES:
        text = re.sub(rf"(?:{keywords.NEGATION})?(?:{words})", "", text)
    known = re.sub(
        r"请|帮我|给我|为我|我想要|我想|写一首|写一段|来一首|来一段|生成|创作|制作|编写|写|首|一段|的|一首|曲子|音乐|风格"
        rf"|{keywords.pattern(GENRES[2:])}|总共|共计|一共|总计"
        rf"|[0-9]+小节|{MUTE}(?:{ALIASES['drums']})|全曲|全程"
        rf"|(?:{TEMPO_LABELS}){ASSIGN}\d+(?:bpm|拍)?|\d+bpm|[，。]"
        r"|渐强|渐弱|三连音|整拍",
        "", text,
    )
    return request if known else "按结构化音乐意图创作。"
