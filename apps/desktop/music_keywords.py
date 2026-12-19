"""Musical vocabulary shared by intent parsing, contracts and offline score writers."""

from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

from session import ROLES

DIRECT = "可直接执行"
REFERENCE = "供创作参考"
UNSUPPORTED = "暂未支持"

CATEGORIES = dict(
    mood="情绪", scene="场景", style="风格", form="曲式", melody="旋律",
    harmony="和声", rhythm="节奏", motif="动机", instrument="配器",
    dynamics="力度", texture="织体", space="空间", constraint="限制",
)

RANGES = {
    "bars": (4, 64), "bpm": (50, 190), "density": (0, 100),
    "light": (0, 100), "space": (0, 100), "timing": (0, 100),
}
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
PRESETS = {
    "渐强": [15, 25, 58, 80, 96],
    "渐弱": [96, 80, 58, 25, 15],
    "先扬后抑": [26, 61, 98, 62, 16],
    "两次起伏": [18, 84, 28, 98, 34],
}


AUTO = "自动识别"
FREE = "不限定类型"
SWITCHES = ("legato", "pedal", "syncopation", "ornament")
NUMERIC_CUES = ("enter", "exit", "muteFirst", "muteBar", "onlyFirst")
SECTION_CUES = ("onlyIn", "enterIn", "onlyLast")
TEMPO_LABELS = "速度|bpm|tempo|每分钟"
MUTE = (
    r"(?:没有|不要|不用|不带|无|别|不能|不|禁用|禁止|禁|去掉|去除|取消|移除|no)"
    r"(?:再|使用|用|让|进入|加入|加|打|出现|有|任何)*"
)
KEEP_LEAD = (
    r"(?<![不别勿])(?<!不要)(?<!无需)(?<!不用)(?<!不必)(?:保留|锁定)(?:原来的|原有的?)?"
    r"(?:主旋律|旋律(?=$|[，。；,;！？!?]|并|再|加|生成|编配|不变|原样|只改|重写|修改))"
    r"|主旋律(?:完全)?不变"
)
SINGLE_LINE = r"只(?:给|要|留|写|用)一条(?:主)?旋律|全曲单声部"
ONLY_DRUMS = r"只(?:要|用|留|许)鼓(?:组|点)?(?:[，。；,]|$)"
FILL = "写满|填满"
STRAIGHT = "整拍|平直节奏"
LEVELS = {name: (55, 0) if name == "timing" else (85, 15)
          for name, *_ in PARAMETERS}


@dataclass(frozen=True)
class Keyword:
    id: str
    zh: str
    en: str
    aliases: tuple[str, ...]
    explanation: str
    parameters: tuple  # (intent field or cue argument, inclusive range or choices)
    mapping: tuple     # (intent field, token, role or fixed value), empty for advice
    related: tuple[str, ...]
    conflicts: tuple[str, ...]
    support: str
    audition: str      # "score" = audition generated project, never a sound sample

    @property
    def category(self):
        return self.id.split(".")[0]

    @property
    def names(self):
        return (self.zh, self.en, *self.aliases)


def words(group):
    return tuple(dict.fromkeys(w for w in group.split("|") if w))


def domains(field):
    params = ()
    if field in RANGES:
        params = ((field, RANGES[field]),)
    elif field == "cues":
        params = (("bar", (1, 64)), ("action", (*NUMERIC_CUES, *SECTION_CUES, "required")))
    elif field == "sections":
        params = (("sectionBars", (1, 64)),)
    elif field == "preserveFirstBars":
        params = ((field, (0, 64)),)
    elif field == "tension":
        params = ((field, tuple(PRESETS)),)
    elif field in (*SWITCHES, "keepLead", "singleLine", "requireLastBar"):
        params = ((field, (False, True)),)
    return params


def entry(key, zh, en, aliases, explanation, related, field="", value=None, *,
          conflicts="", unsupported=False):
    mapping = (field, zh if value is None else value) if field else ()
    params = domains(field)
    support = DIRECT if field else UNSUPPORTED if unsupported else REFERENCE
    audition = "score" if field and key.split(".")[0] != "constraint" else "none"
    other = tuple(w for w in words(aliases) if w.casefold() not in (zh, en.casefold()))
    return Keyword(key, zh, en, other, explanation, params, mapping,
                   tuple(related.split()), tuple(conflicts.split()), support, audition)


def technique(key, zh, en, aliases, explanation, related, **kwargs):
    return entry(key, zh, en, aliases, explanation, related, "techniques", **kwargs)


def control(key, zh, en, field, explanation, related):
    if field == "bpm":
        aliases = "|".join([TEMPO_LABELS, *(group for _, group in TEMPOS)])
    else:
        labels, high, low = next(row[1:] for row in PARAMETERS if row[0] == field)
        aliases = "|".join((labels, high, low))
    return entry(key, zh, en, aliases, explanation, related, field, "number")


def track(key, zh, en, aliases, role, explanation, related):
    return entry(key, zh, en, aliases, explanation, related, "cues", role)


KEYWORDS = (
    entry("mood.lonely", "孤独", "Loneliness", "孤单|孤寂|寂寞|lonely",
          "单线条与长停顿能突出一个声部的孤立感。", "texture.solo space.breath"),
    entry("mood.impact", "震撼", "Awe", "震撼感|撼人",
          "弱铺垫后的强拍齐奏能扩大听感反差。", "dynamics.burst texture.unison"),
    entry("mood.tense", "紧张", "Tension", "紧张感|tense",
          "在未指定数值时把密度提高到至少 68，缩短起音间隔。", "texture.density", "density", 68),
    entry("mood.sad", "悲伤", "Sadness", "悲凉|伤感|sad",
          "下行句尾和延迟解决可延长叹息感。", "melody.fall"),
    entry("mood.joy", "喜悦", "Joy", "欢快|欢乐|joyful",
          "上行短句与轻巧的弱起可营造欢快感。", "rhythm.pickup"),
    entry("mood.uneasy", "不安", "Unease", "忐忑|焦虑",
          "让低音停留而上方和声变化，可积累不稳定感。", "harmony.pedal"),
    entry("mood.hope", "希望", "Hope", "充满希望|希望感",
          "在重复中抬高句尾，可暗示新的方向。", "melody.rise"),
    entry("mood.nostalgia", "怀旧", "Nostalgia", "怀念|nostalgic",
          "在新和声上重现旧动机，保留熟悉的轮廓。", "motif.repeat"),
    entry("mood.mystery", "神秘", "Mystery", "神秘感|mysterious",
          "悬置终止与稀疏音色能延缓调性确认。", "harmony.cadence"),
    entry("mood.calm", "平静", "Calm", "宁静|平和",
          "稳定的脉搏和小幅级进可减少突变。", "melody.step"),

    entry("scene.rain", "雨夜", "Rainy night", "雨中的夜晚|雨夜里",
          "细碎高音可模拟雨滴，低音长线可衬托夜色。", "instrument.piano mood.lonely"),
    entry("scene.reflection", "水中倒影", "Reflection", "倒影|水面倒影|湖中倒影",
          "上下声部的呼应可暗示水面映像，不要求反向音程。", "motif.inversion"),
    technique("scene.chase", "追逐", "Chase", "逃亡|追车",
              "配乐模板用逼近、高潮和脱险组织张力。", "style.score"),
    technique("scene.flight", "飞行", "Flight", "云层|起飞",
              "配乐模板从升空推至穿云，再逐步消散。", "style.score"),
    entry("scene.dawn", "黎明", "Dawn", "破晓|日出",
          "从低音区逐步加亮音色可表现天光。", "dynamics.light"),
    entry("scene.sea", "海浪", "Waves", "浪潮|波涛",
          "周期性的张力峰谷可模拟潮汐。", "dynamics.waves"),
    entry("scene.forest", "森林", "Forest", "林间|树林",
          "分散的短句和声部应答可表现林间层次。", "texture.imitation"),
    entry("scene.city", "都市", "City", "城市|街头",
          "交错重音和短循环可提示街道的脉动。", "rhythm.syncopation"),

    entry("style.classical", "古典", "Classical", "古典音乐",
          "以主题对比、展开和再现组织段落。", "form.development", "genre"),
    entry("style.modern", "现代", "Modern", "先锋|实验",
          "以音核、错位和层次变化组织材料。", "style.minimal", "genre"),
    entry("style.score", "配乐", "Cinematic", "电影风格配乐|影视配乐|电影配乐|纪录片配乐|纪录片|documentary|film score|电影原声|电影感|电影音乐|电影|soundtrack|score|场景",
          "按场景安排铺垫、转折和余韵。", "scene.chase scene.flight", "genre"),
    entry("style.rock", "摇滚", "Rock", "摇滚乐|金属",
          "以吉他音型和鼓贝斯支撑主副歌对比。", "instrument.guitar", "genre"),
    entry("style.pop", "流行", "Pop", "流行音乐|流行歌|轻快",
          "用反复的副歌突出记忆点。", "form.chorus", "genre"),
    entry("style.electronic", "电子", "Electronic", "电子舞曲|舞曲|edm|electro",
          "以重复脉冲、低音与逐层加叠推动段落。", "instrument.bass", "genre"),
    entry("style.ballad", "抒情", "Ballad", "温柔|轻柔|柔和|舒缓|安静",
          "抒情模板突出旋律长线，乐器另行指定。", "melody.legato", "genre"),
    technique("style.minimal", "极简", "Minimalism", "极简音乐",
              "现代模板以重复音型和相位差构成层次。", "motif.repeat"),

    entry("form.length", "小节", "Bars", "bar|小节数",
          "总长按四拍一小节计，位置指令里的小节号另计。", "rhythm.tempo", "bars", "number"),
    technique("form.fugue", "赋格", "Fugue", "赋格曲",
              "古典模板安排主题、答题和插部，不保证严格赋格写作。", "texture.imitation"),
    technique("form.return", "回到", "Return", "回归起点|回到起点",
              "自由曲式在尾部重提开头材料。", "motif.repeat"),
    entry("form.verse", "主歌", "Verse", "主歌段",
          "箭头段落表中的叙述段，为副歌留出上升空间。", "form.chorus", "sections"),
    entry("form.chorus", "副歌", "Chorus", "合唱",
          "箭头段落表中的高能量记忆点。", "form.verse", "sections"),
    entry("form.development", "展开", "Development", "发展",
          "箭头段落表中对已有材料进行发展。", "motif.variation", "sections"),

    track("melody.lead", "主旋律", "Lead", "主奏", "upper",
          "主线承担前景主题，与钢琴共用主轨。", "constraint.keep_lead"),
    entry("melody.legato", "连奏", "Legato", "连音奏法",
          "减小相邻音之间的发声间隙。", "instrument.pedal", "legato", True),
    entry("melody.ornament", "装饰音", "Ornament", "点缀|装饰",
          "在骨干音周围加短音，突出落点。", "melody.step", "ornament", True),
    entry("melody.step", "级进", "Stepwise motion", "顺阶",
          "相邻音沿音阶移动，使旋律平滑。", "melody.leap"),
    entry("melody.leap", "跳进", "Leap", "大跳",
          "越过相邻级数的音程可突出重音。", "melody.step"),
    entry("melody.rise", "上行", "Ascending line", "向上进行|上行旋律",
          "连续抬高音区可增强趋向感。", "melody.fall"),
    entry("melody.fall", "下行", "Descending line", "向下进行|下行旋律",
          "逐步回落可为乐句收束。", "melody.rise"),

    technique("harmony.pedal", "持续低音", "Pedal point", "低音持续",
              "低音保持同音，上方和弦仍可变化。", "instrument.bass"),
    technique("harmony.modulation", "转调", "Modulation", "调性转换",
              "在段落间引入新的调性中心。", "harmony.secondary"),
    technique("harmony.borrow", "借用", "Modal interchange", "借用和弦",
              "借用同主音其他调式的和弦改变色彩。", "harmony.minor"),
    technique("harmony.secondary", "副属", "Secondary dominant", "副属和弦",
              "用临时属功能指向当前调内的另一和弦。", "harmony.cadence"),
    track("harmony.chords", "和弦", "Chords", "和声", "keys",
          "和弦由多个音共同构成，进出指令作用于和声轨。", "instrument.keys"),
    entry("harmony.cadence", "终止式", "Cadence", "和声终止",
          "用和声落点标明乐句边界。", "space.breath"),
    entry("harmony.major", "大调", "Major key", "大调式",
          "主和弦含大三度，形成大调色彩。", "harmony.minor"),
    entry("harmony.minor", "小调", "Minor key", "小调式",
          "主和弦含小三度，形成小调色彩。", "harmony.major"),

    control("rhythm.tempo", "速度", "Tempo", "bpm", "每分钟的四分音符拍数决定播放时长。", "form.length"),
    control("rhythm.timing", "律动偏移", "Timing", "timing", "轻微偏移演奏时间，保留记谱网格。", "rhythm.syncopation"),
    entry("rhythm.syncopation", "切分", "Syncopation", "切分音|" + STRAIGHT,
          "从弱位延续至强位，整拍用来关闭切分。", "rhythm.pickup", "syncopation", True),
    technique("rhythm.pickup", "弱起", "Anacrusis", "弱拍起奏",
              "从弱位引入首句，指向后续强拍。", "rhythm.syncopation"),
    technique("rhythm.triplet", "三连音", "Triplet", "三连拍|triplets",
              "把同一时段均分为三份，形成三分律动。", "rhythm.tempo"),
    technique("rhythm.rest", "休止", "Rest", "停顿",
              "在节奏中留出无起音的时段。", "space.breath"),
    entry("rhythm.dotted", "附点节奏", "Dotted rhythm", "附点",
          "附点将原时值延长一半，常形成长短对比。", "rhythm.triplet"),

    technique("motif.variation", "变奏", "Variation", "主题变奏|节奏变奏",
              "保留可辨轮廓并改变局部音型。", "motif.repeat"),
    technique("motif.repeat", "重复", "Repetition", "反复",
              "再次陈述同一材料，强化识别。", "motif.variation"),
    technique("motif.augmentation", "扩展", "Augmentation", "动机扩展|增值|时值扩展|时值扩张",
              "拉长动机时值，使起音变疏。", "motif.repeat", conflicts="motif.diminution"),
    technique("motif.diminution", "缩减", "Diminution", "减值|时值缩减",
              "缩短动机时值，提高起音频率。", "motif.repeat", conflicts="motif.augmentation"),
    technique("motif.fragment", "分裂", "Fragmentation", "动机分裂|动机截取",
              "取动机的一部分继续发展。", "motif.variation"),
    technique("motif.retrograde", "逆行", "Retrograde", "反转|reverse",
              "反转种子音高的先后顺序。", "motif.inversion"),
    technique("motif.inversion", "倒影", "Inversion", "invert|音程倒影|动机倒影",
              "反转音程方向，明确指定动机时围绕首音翻转种子。", "motif.retrograde"),
    entry("motif.transpose", "移调", "Transposition", "transpose",
          "每个音升降相同的半音数，保留旋律的音程和节奏。", "motif.variation"),

    track("instrument.piano", "钢琴", "Piano", "钢琴声", "upper",
          "按主轨安排钢琴进出，不指定风格或切换音色。", "melody.lead"),
    track("instrument.strings", "弦乐", "Strings", "弦乐组|弦乐队", "keys",
          "以和声轨承载弦乐层的进出，不加载采样。", "harmony.chords"),
    track("instrument.second", "副旋律", "Countermelody", "对位|回应|第二轨", "lower",
          "第二轨与主线应答或构成独立声部。", "texture.imitation"),
    track("instrument.bass", "贝斯", "Bass", "低音", "bass",
          "低声部支撑和声根基与节拍。", "harmony.pedal"),
    track("instrument.guitar", "吉他", "Guitar", "拨弦", "pluck",
          "拨弦轨用清晰的起音勾勒节奏。", "texture.arpeggio"),
    track("instrument.drums", "鼓组", "Drums", "架子鼓|鼓点|鼓声|鼓|drum", "drums",
          "鼓轨以打击起音提示拍点和重音。", "rhythm.tempo"),
    track("instrument.keys", "键盘", "Keys", "键盘乐器", "keys",
          "键盘和弦铺设中声部，进出作用于和声轨。", "harmony.chords"),
    entry("instrument.pedal", "延音踏板", "Pedal", "踏板",
          "延长释放后的余音，连接相邻和声。", "melody.legato", "pedal", True),

    entry("dynamics.crescendo", "渐强", "Crescendo", "逐渐增强|越来越强|逐渐变强|渐渐增强",
          "使用递增张力预设，影响配器与力度。", "dynamics.burst", "tension", conflicts="dynamics.decrescendo"),
    entry("dynamics.decrescendo", "渐弱", "Decrescendo", "逐渐减弱|越来越弱|逐渐变弱|渐渐减弱",
          "使用递减张力预设，使乐句逐步收束。", "space.breath", "tension", conflicts="dynamics.crescendo"),
    entry("dynamics.arch", "先扬后抑", "Arch", "拱形张力",
          "张力先升至中部峰值再回落。", "dynamics.waves", "tension"),
    entry("dynamics.waves", "两次起伏", "Double peak", "双峰张力",
          "张力曲线有两个峰，第二峰更高。", "dynamics.arch", "tension"),
    technique("dynamics.swell", "起伏", "Swell", "起起伏伏",
              "自由曲式中增加对比段落。", "dynamics.waves"),
    technique("dynamics.burst", "爆发", "Burst", "热闹|强烈|高涨",
              "自由曲式中加入能量高峰。", "dynamics.swell"),
    entry("dynamics.fade_in", "渐入", "Fade in", "淡入|逐渐淡入",
          "从无声逐步提升音量，现有张力预设无法指定增益包络。", "dynamics.crescendo", unsupported=True),
    control("dynamics.light", "明暗", "Brightness", "light", "通过音区与和声色彩调节明亮度。", "harmony.borrow"),

    control("texture.density", "密度", "Density", "density", "控制单位时间内的起音疏密。", "space.spacing"),
    technique("texture.imitation", "模仿", "Imitation", "卡农|复调|canon|imitate",
              "另一声部回应已有材料，旧称卡农不保证严格追随。", "instrument.second"),
    technique("texture.solo", "独奏", "Solo", "独奏段",
              "摇滚模板以独奏替代桥段，不自动禁用所有伴奏。", "constraint.single"),
    entry("texture.arpeggio", "琶音", "Arpeggio", "分解和弦",
          "依次弹出和弦音，使和声具有流动感。", "instrument.guitar"),
    entry("texture.unison", "齐奏", "Unison", "同度齐奏",
          "多个声部同步奏出同一旋律，加强轮廓。", "melody.lead"),

    control("space.spacing", "留白", "Space", "space", "增加乐句间隙，调节音符之间的空间。", "space.breath"),
    technique("space.breath", "呼吸", "Breath", "换气",
              "句尾缩短发声，为下一句预留间隙。", "rhythm.rest"),
    entry("space.reverb", "混响", "Reverb", "混响量",
          "反射声尾部提示空间大小，意图协议暂无线性混响参数。", "space.pan", unsupported=True),
    entry("space.pan", "声像", "Pan", "声像位置",
          "左右声道的相对强度影响横向定位，意图协议暂不设声像。", "space.reverb", unsupported=True),

    entry("constraint.keep_lead", "保留主旋律", "Keep lead", "锁定主旋律|保留旋律|主旋律不变|主旋律完全不变|保留原有主旋律|保留原来的主旋律|保留原有的主旋律",
          "整曲改编时保护原主轨的所有事件。", "melody.lead", "keepLead", True),
    entry("constraint.no_drums", "禁鼓", "No drums", "无鼓|无鼓组|不要鼓|别加鼓点|禁用鼓|禁用鼓组|全程无鼓|全曲无鼓|全程无鼓组",
          "全曲禁用鼓轨，有小节范围时仅静音该窗口。", "instrument.drums", "forbidden", "drums",
          conflicts="constraint.only_drums"),
    entry("constraint.prefix", "保留开头", "Preserve prefix", "保留前|锁定前|保持前",
          "按小节保护开头的音符和和声，需指定数量。", "form.length", "preserveFirstBars", "number"),
    entry("constraint.single", "全曲单声部", "Monophony", "只要一条旋律|只写一条旋律",
          "只允许一条不重叠的旋律，禁用鼓轨。", "melody.lead", "singleLine", True,
          conflicts="constraint.only_drums"),
    entry("constraint.fill", "写满", "Fill final bar", FILL,
          "末小节需有声音，明确要求留白时豁免。", "form.length", "requireLastBar", True),
    entry("constraint.only_drums", "只要鼓", "Drums only", "只留鼓|只用鼓|只许鼓",
          "整曲只准鼓轨发声。", "instrument.drums", "forbidden", "except_drums",
          conflicts="constraint.no_drums constraint.single"),
)


def pattern(names):
    return "|".join(re.escape(w) for w in sorted(set(names), key=lambda w: (-len(w), w)))


def spelling(word):
    return unicodedata.normalize("NFKC", word).casefold().strip()


BY_ID = {k.id: k for k in KEYWORDS}
BY_NAME = {}
for keyword in KEYWORDS:
    for name in keyword.names:
        BY_NAME.setdefault(spelling(name), []).append(keyword)


def lookup(query="", *, category=None):
    """Exact ID or spelling lookup. Return all senses, optionally by category."""
    key = spelling(query)
    rows = BY_NAME.get(key, ()) if key else KEYWORDS
    if key in BY_ID:
        rows = (BY_ID[key],)
    return tuple(k for k in rows if category in (None, k.category, CATEGORIES[k.category]))


def bindings(field):
    return tuple(k for k in KEYWORDS if k.mapping and k.mapping[0] == field)


# Compatibility views for intent/1. The version-1 replay grammar stays frozen.
GENRES = (AUTO, FREE, *(k.zh for k in bindings("genre")))
CURVES = tuple(PRESETS)
TECHNIQUES = {k.zh: pattern(map(spelling, k.names)) for k in bindings("techniques")}
ALIASES = {
    role: pattern(spelling(w) for k in bindings("cues") if k.mapping[1] == role for w in k.names)
    for role in ROLES
}
TOGGLES = tuple(
    (field, pattern(map(spelling, bindings(field)[0].names))) for field in SWITCHES
)

# Keep style priority independent of the order shown in the editor.
STYLE_HINTS = (
    (FREE, ("自由形式", "无类型", "不限定", "自由曲式")),
    ("古典", ("奏鸣", "赋格", "变奏")),
    ("摇滚", ()), ("现代", ("极简",)), ("配乐", ()),
    ("电子", ()), ("流行", ()), ("抒情", ()),
)

# A literal overlap requires an explicit policy. With no scene context the
# historical parser treats 倒影 as inversion, while lookup returns both senses.
SENSES = {"倒影": {"motif.inversion", "scene.reflection"}}
NEGATION = (
    r"(?:不要|不用|不加|不必|无需|没有|不|无|别|勿|去掉|取消|关闭|禁用|禁止|禁|避免|(?<![a-z])no|without)"
    r"(?:再|使用|用|加入|加|开|出现|任何|太)*"
)
# In 钢琴和弦乐, 和 joins two instruments. 钢琴和弦 still ends with a chord.
LEXEMES = re.compile(
    r"(?!和弦乐)(?:" + pattern(w for w in BY_NAME if not w.isascii()) + ")"
    + "|(?<![a-z])(?:" + pattern(w for w in BY_NAME if w.isascii()) + ")(?![a-z])"
)


@dataclass(frozen=True)
class Hit:
    id: str
    text: str
    start: int
    end: int
    negated: bool


def scan(text):
    """Leftmost longest non-overlapping hits, offsets in NFKC casefolded text."""
    text = spelling(text)
    previous = None
    for match in LEXEMES.finditer(text):
        word = match[0]
        before = text[:match.start()]
        after = text[match.end():]
        if word == "倒影":
            scene = re.search(r"(?:水面|水中|湖面|湖中|镜中|河面|雨夜)(?:上|里)?的?$", before)
            key = "scene.reflection" if scene else "motif.inversion"
        else:
            key = BY_NAME[word][0].id
        if word == "扩展" and after.startswith(("到", "至")):
            continue
        if word == "保留旋律" and not re.match(KEEP_LEAD, word + after):
            continue
        if word in ("小节", "bar", "bars") and re.search(r"[第前后]\s*[0-9一二两三四五六七八九十]+\s*$", before):
            continue
        negative = bool(re.search(NEGATION + r"\s*$", before))
        if (previous and previous.negated
                and before[previous.end:].strip() in ("和", "与", "或", "以及")):
            negative = True
        previous = Hit(key, word, match.start(), match.end(), negative)
        yield previous


def statistics(rows=KEYWORDS):
    return {
        "total": len(rows),
        "categories": dict(Counter(CATEGORIES[k.category] for k in rows)),
        "support": dict(Counter(k.support for k in rows)),
    }


def valid_mapping(k):
    if not k.mapping:
        return k.support != DIRECT
    if k.support != DIRECT or len(k.mapping) != 2:
        return False
    field, value = k.mapping
    if field in RANGES:
        low, high = RANGES[field]
        return low <= high and (value == "number" or type(value) is int and low <= value <= high)
    if field in (*SWITCHES, "keepLead", "singleLine", "requireLastBar"):
        return type(value) is bool
    if field == "preserveFirstBars":
        return value == "number"
    if field == "cues":
        return value in ROLES
    if field == "forbidden":
        return value in ("drums", "except_drums")
    targets = {"genre": GENRES[1:], "techniques": TECHNIQUES, "tension": PRESETS,
               "sections": ("主歌", "副歌", "展开")}
    return value == k.zh and value in targets.get(field, ())


def validate(rows=KEYWORDS):
    """Lint a proposed catalog before indexing it. Report every bad record."""
    errors = []
    counts = Counter(k.id for k in rows)
    names = {}
    for k in rows:
        if counts[k.id] != 1:
            errors.append(f"{k.id}: duplicate ID")
        if (k.category not in CATEGORIES or not re.fullmatch(r"[a-z]+\.[a-z_]+", k.id)
                or not all((k.zh, k.en, k.explanation)) or k.support not in (DIRECT, REFERENCE, UNSUPPORTED)):
            errors.append(f"{k.id}: invalid metadata")
        for word in k.names:
            names.setdefault(spelling(word), set()).add(k.id)
        for ref in (*k.related, *k.conflicts):
            if ref not in counts or ref == k.id:
                errors.append(f"{k.id}: invalid reference {ref}")
        if not valid_mapping(k):
            errors.append(f"{k.id}: invalid execution mapping")
        if k.parameters != domains(k.mapping[0] if k.mapping else ""):
            errors.append(f"{k.id}: invalid parameters")
        expected = "score" if k.support == DIRECT and k.category != "constraint" else "none"
        if k.audition != expected:
            errors.append(f"{k.id}: invalid audition")
    for word, ids in names.items():
        if not word or (len(ids) > 1 and ids != SENSES.get(word)):
            errors.append(f"ambiguous alias {word}: {sorted(ids)}")
    return errors


if __name__ == "__main__":
    import json

    print(json.dumps(statistics(), ensure_ascii=False, indent=2))
    print("已声明多义词", ", ".join(SENSES))
    problems = validate()
    if problems:
        raise SystemExit("\n".join(problems))
