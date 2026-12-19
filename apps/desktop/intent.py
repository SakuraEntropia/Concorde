"""Deterministic, versioned musical controls. No raw prompt or provider state."""

from dataclasses import asdict, dataclass, fields, replace
import re
import unicodedata

import edit_contract as ec
from session import RequestIssue, ROLES
from song_form import AUTO, FREE, GENRES, genre_for, named_sections

SCHEMA = "concorde.intent/1"
RANGES = {
    "bars": (4, 64), "bpm": (50, 190), "density": (0, 100),
    "light": (0, 100), "space": (0, 100), "timing": (0, 100),
}
SWITCHES = ("legato", "pedal", "syncopation", "ornament")
CURVES = ("渐强", "渐弱", "先扬后抑", "两次起伏")
# Canonical technique names are also the vocabulary used by the score writers.
TECHNIQUES = {
    "弱起": "弱起|弱拍起奏", "三连音": "三连音|三连拍|triplets?",
    "休止": "休止|停顿", "呼吸": "呼吸|换气",
    "持续低音": "持续低音|低音持续", "转调": "转调", "借用": "借用",
    "副属": "副属", "变奏": "变奏", "重复": "重复|反复",
    "扩展": "动机扩展|增值|时值扩展", "缩减": "缩减|减值",
    "分裂": "分裂", "逆行": "逆行|反转|reverse|retrograde",
    "倒影": "倒影|invert", "模仿": "模仿|卡农|复调|canon|imitate",
    "赋格": "赋格|fugue", "极简": "极简", "独奏": "独奏",
    "追逐": "追逐|逃亡|追车", "飞行": "飞行|云层|起飞",
    "起伏": "起伏", "爆发": "爆发|热闹|强烈|高涨", "回到": "回到|回归起点",
}
NUMERIC_CUES = ("enter", "exit", "muteFirst", "muteBar", "onlyFirst")
SECTION_CUES = ("onlyIn", "enterIn", "onlyLast")
ALIASES = {
    "upper": "主旋律|钢琴|主奏", "lower": "副旋律|对位|回应|第二轨",
    "keys": "和声|弦乐|和弦|键盘", "bass": "贝斯|低音|bass",
    "pluck": "拨弦|吉他", "drums": "架子鼓|鼓组|鼓点|鼓声|鼓|drums?",
}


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

    def packet(self):
        data = asdict(self)
        for key in ("techniques", "forbidden", "sections", "cues"):
            data[key] = [list(v) if isinstance(v, tuple) else v for v in data[key]]
        return dict(schema=SCHEMA, **data)

    @classmethod
    def from_packet(cls, packet):
        if not isinstance(packet, dict):
            raise RequestIssue("音乐意图需要 JSON 对象。")
        data = dict(packet)
        if data.pop("schema", None) != SCHEMA or set(data) != {f.name for f in fields(cls)}:
            raise RequestIssue("无法识别音乐意图版本或字段。")
        for key in ("techniques", "forbidden", "sections", "cues"):
            if not isinstance(data[key], list):
                raise RequestIssue("音乐意图列表格式错误。")
            if key in ("techniques", "forbidden"):
                if any(not isinstance(v, str) for v in data[key]):
                    raise RequestIssue("技法和禁用轨道请使用名称。")
                data[key] = tuple(sorted(set(data[key])))
            else:
                size = 2 if key == "sections" else 3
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
        return ec.Contract(
            self.bars, self.preserveFirstBars, self.forbidden, self.singleLine,
            self.keepLead, intro, self.requireLastBar,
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


# Each continuous control has a numeric spelling and two discrete verbal levels.
PARAMETERS = (
    (
        "density", "音符密度|密度|疏密|density",
        "密集|稠密|高密度|密度高|密一点|更密|密度偏高|音符多一点",
        "稀疏|稀少|疏朗|低密度|密度低|疏一点|稀一点|更疏|密度偏低|音符少一点|不要太密",
    ),
    (
        "light", "明暗|明亮度|亮度|light|brightness",
        "明亮|明快|亮一点|更亮|高亮度|亮度高",
        "暗淡|阴暗|暗色|昏暗|暗一点|更暗|低亮度|亮度低",
    ),
    (
        "space", "空间感|空间|留白|space",
        "空旷|空灵|空间感|宽广|多留白|留白多一点|留白多|留白",
        "紧凑|紧密|少留白|留白少|空间感弱",
    ),
    (
        "timing", "律动偏移|律动|微偏移|timing",
        "人性化|微小时值|微偏移|摇摆|律动偏移",
        "不要摇摆|不要人性化|不摇摆",
    ),
)
TEMPOS = (
    (72, "慢速|慢板|速度慢|速度偏慢|节奏缓慢|慢节奏"),
    (108, "中速|中板|速度适中"),
    (140, "快速|快板|速度快|速度偏快|快节奏"),
)
TOGGLES = (
    ("legato", "连奏|连音奏法|legato"), ("pedal", "延音踏板|踏板|pedal"),
    ("syncopation", "切分音?|syncopation"), ("ornament", "点缀|装饰音?"),
)
LABELS = "|".join(item[1] for item in PARAMETERS) + "|速度|bpm|tempo|每分钟"
ASSIGN = r"(?:设为|调到|调成|为|[:=])?"


def normalize(text):
    """Keep arrows, decimal points, signs and fractions meaningful."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"-\s*>|⇒|⟶", "→", text)
    text = re.sub(r"[，,、。;；!?！？\n]+|(?<!\d)\.|\.(?!\d)", "，", text)
    text = re.sub(r"(?<=\d)\s+(?=\d)", "，", text)
    text = re.sub(r"[\s‘’“”\"'《》【】]+", "", text).strip("，")
    text = re.sub(r"(\d+)bars?", r"\1小节", text)
    try:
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
                value = 0 if name == "timing" else 15
            elif re.search(high, text):
                value = 55 if name == "timing" else 85
            if name == "density" and "紧张" in text:
                value = max(68, value or 0)
        params[name] = value
    params["bpm"] = _number(
        text, rf"(?:bpm|速度|tempo|每分钟){ASSIGN}(-?\d+)(?!\d|小节)", "bpm"
    )
    suffix = _number(text, r"(-?\d+)(?:bpm|拍/分钟?)", "bpm")
    if suffix is not None:
        if params["bpm"] not in (None, suffix):
            raise RequestIssue("速度要求冲突。")
        params["bpm"] = suffix
    if params["bpm"] is None:
        params["bpm"] = next((bpm for bpm, words in TEMPOS if re.search(words, text)), None)
    for name, words in TOGGLES:
        if re.search(rf"(?:不要|不用|不加|不|无|去掉|取消|关闭|别)(?:使用|开|加)?(?:{words})", text):
            params[name] = False
        elif re.search(words, text):
            params[name] = True
    if re.search("整拍|平直节奏", text):
        params["syncopation"] = False
    return params


def _tracks(text):
    cues, banned = set(), set()
    bar = r"(?:从第?|在第?|第)(\d+)小节(?:开始|起)?，?"
    must = r"(?<!不)(?:必须|务必)(?:要)?"
    enter = (
        rf"(?:{must})?(?:首次|第一次)?"
        r"(?:进入|进来|加入|才进|进场|开始演奏|响起|开始打|才加入|加|进|打)"
    )
    leave = "退出|离开|停奏|停止|撤掉|退场"
    mute = "(?:没有|不要|不用|不带|无|别|不能|不|禁用|禁止|禁|去掉|去除|取消|移除|no)(?:再|用|加入|加|打|出现|有|任何)*"

    def consume_windows(text, role, patterns):
        for action, pattern in patterns:
            def consume(match):
                n = int(match[1])
                op = "muteFirst" if action == "muteBar" and n == 1 else action
                cues.add((role, op, n))
                return "，"
            text = re.sub(pattern, consume, text)
        return text

    # Bind explicit bar + instrument pairs for ALL roles before allowing a
    # preceding instrument to supply the subject of a bare "第 N 小节进入".
    for role, alias in ALIASES.items():
        who = f"(?:{alias})"
        text = consume_windows(text, role, (
            ("muteFirst", rf"前(\d+)小节，?{mute}{who}"),
            ("muteFirst", rf"{who}前(\d+)小节(?:静音|不响|不进|不出现)"),
            ("muteBar", rf"第(\d+)小节，?{mute}{who}"),
            ("onlyFirst", rf"前(\d+)小节，?(?:只留|只有|只要|只用){who}"),
            ("enter", rf"{bar}(?:让)?(?:{who}{enter}|{enter}{who})"),
            ("exit", rf"{bar}(?:让)?(?:{who}(?:{leave})|(?:{leave}){who})"),
        ))
    for role, alias in ALIASES.items():
        who = f"(?:{alias})"
        # Across a comma only a standalone subject can carry over.
        subject = rf"(?:{who}(?:必须|务必)?|(?:^|(?<=，)){who}，)"
        text = consume_windows(text, role, (
            ("enter", rf"{subject}{bar}{enter}"),
            ("exit", rf"{subject}{bar}(?:{leave})"),
        ))
        if re.search(rf"{mute}{who}|{who}(?:全程|全曲)?(?:禁用|禁止出现)", text):
            banned.add(role)
        if re.search(
            rf"{must}(?:出现|有|加入|使用|包含|进){who}|{who}{must}(?:出现|进入|加入|发声|演奏)",
            text,
        ):
            cues.add((role, "required", ""))
        if re.search(rf"(?:开头|前奏)(?:只留|只有|只要|只用){who}", text):
            cues.add((role, "onlyFirst", 1))
        if re.search(rf"(?:结尾|最后|尾声)(?:只留|只有|只要|只用){who}", text):
            cues.add((role, "onlyLast", ""))
        for match in re.finditer(rf"{who}(?:只在|仅在)([^，]{{1,20}}?)(?:出现|演奏|响起|，|$)", text):
            cues.add((role, "onlyIn", match[1]))
        for match in re.finditer(rf"(?:^|，)([^，]{{1,20}}?)(?:才进|才加入|才响){who}", text):
            cues.add((role, "enterIn", match[1]))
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
    return text, tuple(sorted(cues)), banned


def _aliases(text):
    text = re.sub(
        r"电影风格配乐|影视配乐|电影配乐|电影原声|电影感|电影音乐|电影|cinematic|soundtrack",
        "配乐", text,
    )
    text = re.sub(r"温柔|轻柔|柔和|舒缓|安静|ballad", "抒情", text)
    text = re.sub(r"电子舞曲|舞曲|edm|electronic|electro", "电子", text)
    text = re.sub(r"古典音乐|classical", "古典", text)
    text = re.sub(r"流行音乐|流行歌|pop", "流行", text)
    text = re.sub(r"摇滚乐|rock", "摇滚", text)
    text = re.sub(r"逐渐增强|越来越强|逐渐变强|渐渐增强", "渐强", text)
    text = re.sub(r"逐渐减弱|越来越弱|逐渐变弱|渐渐减弱", "渐弱", text)
    return text


def parse(request, genre=AUTO, *, partial=False):
    """Extract independent overrides. Missing values inherit the current project."""
    if len(request) > 1000:
        raise RequestIssue("请输入 1000 字以内的音乐要求。")
    text = normalize(request)
    if not text:
        raise RequestIssue("请输入音乐要求。")
    sections = ()
    if "→" in text:
        line = next(part for part in text.split("，") if "→" in part)
        rows = named_sections(line)
        sections = tuple((name, n) for name, n, _, _ in rows)
        text = text.replace(line, "，")
    text = _aliases(text)
    kind = genre_for(text, genre)
    text, cues, banned = _tracks(text)
    contract = ec.from_request(text)
    banned.update(contract.forbidden)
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
    tension = next((k for k in CURVES if k in text), None)
    technique_text = text.replace(tension, "") if tension else text
    techniques = {
        name for name, pattern in TECHNIQUES.items() if re.search(pattern, technique_text)
    }
    if "倒影" in techniques and "动机" in text:
        techniques.add("动机")
    if re.search(r"(拨弦|吉他).{0,6}(只响一次|点缀一下|只出现一次)", text):
        techniques.add("拨弦单次")
    params = _parameters(text)
    if partial:
        params["bpm"] = None
    return Intent(
        genre=kind, bars=bars, sections=sections,
        tension=tension,
        techniques=tuple(sorted(techniques)), cues=cues,
        forbidden=tuple(sorted(banned)), preserveFirstBars=contract.preserveFirstBars,
        keepLead=contract.keepLead, singleLine=contract.singleLine,
        requireLastBar=contract.requireLastBar, **params,
    )


def cloud_request(request):
    """Only replace fully covered instructions. Keep free-form creative context."""
    text = _aliases(normalize(request))
    text, _, _ = _tracks(text)
    for _, alias, high, low in PARAMETERS:
        text = re.sub(rf"(?:{alias}){ASSIGN}[-0-9]+%?|{high}|{low}", "", text)
    for _, words in TEMPOS:
        text = re.sub(words, "", text)
    for _, words in TOGGLES:
        text = re.sub(rf"(?:不要|不用|不加|不|无|去掉|取消|关闭|别)?(?:使用|开|加)?(?:{words})", "", text)
    known = re.sub(
        r"请|帮我|给我|为我|我想要|我想|写一首|写一段|来一首|来一段|生成|创作|制作|编写|写|首|一段|的|一首|曲子|音乐|风格"
        r"|配乐|古典|流行|摇滚|抒情|电子|现代|总共|共计|一共|总计"
        r"|[0-9]+小节|(?:不要|不加|禁用|无|禁|去掉|别加|no)(?:鼓组|鼓点|鼓声|鼓|drums?)|全曲|全程"
        rf"|(?:速度|bpm|tempo|每分钟){ASSIGN}\d+(?:bpm|拍)?|\d+bpm|，"
        r"|渐强|渐弱|三连音|整拍",
        "", text,
    )
    return request if known else "按结构化音乐意图创作。"
