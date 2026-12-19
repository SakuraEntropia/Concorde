"""Generate form before orchestration. Beat spans are half-open and in quarter notes."""

import re
from session import RequestIssue
from music_keywords import AUTO, FREE, GENRES, STYLE_HINTS, lookup


def genre_for(text, choice, *, legacy=False):
    if choice not in GENRES:
        raise RequestIssue("请重新选择音乐类型。")
    if choice != AUTO:
        return choice
    if legacy:
        # run/1 recordings predate the distinction between piano and ballad.
        return _legacy_genre(text)
    text = text.casefold()
    for kind, hints in STYLE_HINTS:
        names = lookup(kind)[0].names if kind != FREE else (FREE,)
        if any(w.casefold() in text for w in (*names, *hints)):
            return kind
    return FREE


def _legacy_genre(text):
    for kind, words in [
        (FREE, ("自由形式", "无类型", "不限定", "自由曲式")),
        ("古典", ("古典", "奏鸣", "赋格", "变奏", "classical")),
        ("摇滚", ("摇滚", "rock", "金属")),
        ("现代", ("现代", "极简", "先锋", "实验", "modern")),
        ("配乐", ("配乐", "电影", "场景", "cinematic", "score")),
        ("电子", ("电子", "舞曲", "edm", "electro")),
        ("流行", ("流行", "轻快", "pop")),
        ("抒情", ("安静", "钢琴", "温柔", "抒情", "ballad")),
    ]:
        if any(w in text.lower() for w in words):
            return kind
    return FREE


def blueprint(genre, text, seed):
    if genre == "古典":
        if "变奏" in text:
            return [
                ("主题", 4, "theme", 45),
                ("装饰变奏", 4, "variation", 60),
                ("倒影变奏", 4, "invert", 72),
                ("终曲变奏", 4, "peak", 92),
                ("尾声", 2, "close", 36),
            ]
        if "赋格" in text:
            return [
                ("主题进入", 3, "theme", 38),
                ("答题", 3, "answer", 57),
                ("插部", 4, "develop", 67),
                ("密接", 4, "peak", 92),
                ("主题回归", 3, "return", 64),
                ("终止", 1, "close", 35),
            ]
        return [
            ("主部", 4, "theme", 52),
            ("副部", 4, "answer", 44),
            ("展开", 6, "develop", 82),
            ("再现", 4, "return", 76),
            ("尾声", 2, "close", 38),
        ]
    if genre == "现代":
        if "极简" in text:
            return [
                ("脉冲", 3, "cell", 30),
                ("逐层加入", 5, "layer", 58),
                ("相位差", 5, "shift", 80),
                ("逐层撤去", 3, "dissolve", 20),
            ]
        return [
            ("音核", 3, "cell", 26),
            ("错位", 5, "shift", 62),
            ("聚合", 4, "layer", 86),
            ("断裂", 2, "break", 15),
            ("消散", 4, "dissolve", 32),
        ]
    if genre == "摇滚":
        form = [
            ("前奏", 2, "riff", 66),
            ("主歌", 4, "verse", 50),
            ("副歌", 4, "hook", 94),
            ("主歌", 4, "verse", 64),
        ]
        form.append(
            ("桥段", 2, "break", 39) if "独奏" not in text else ("独奏", 4, "solo", 83)
        )
        return form + [("副歌", 4, "hook", 100), ("尾奏", 2, "outro", 67)]
    if genre == "配乐":
        if any(x in text for x in ("追逐", "逃亡", "追车")):
            return [
                ("潜伏", 3, "space", 25),
                ("逼近", 3, "build", 55),
                ("追逐", 6, "peak", 99),
                ("脱险", 2, "break", 25),
                ("余波", 2, "close", 20),
            ]
        if any(x in text for x in ("飞行", "云层", "起飞")):
            return [
                ("地平线", 3, "space", 24),
                ("升空", 5, "build", 58),
                ("穿云", 5, "peak", 95),
                ("远去", 3, "dissolve", 30),
            ]
        return [
            ("入场", 4, "theme", 36),
            ("铺垫", 4, "build", 60),
            ("转折", 4, "peak", 94),
            ("余韵", 4, "return", 35),
        ]
    if genre == "电子":
        return [
            ("引入", 2, "space", 25),
            ("累积", 4, "build", 68),
            ("释放", 4, "peak", 96),
            ("间歇", 2, "break", 31),
            ("再起", 4, "hook", 90),
        ]
    if genre == "流行":
        return [
            ("主歌", 4, "verse", 43),
            ("预副歌", 2, "build", 61),
            ("副歌", 4, "hook", 91),
            ("桥段", 2, "break", 38),
            ("副歌", 4, "hook", 98),
        ]
    if genre == "抒情":
        return [
            ("轻声", 4, "theme", 28),
            ("回应", 4, "answer", 45),
            ("绽放", 4, "peak", 75),
            ("回望", 4, "return", 28),
        ]
    # No genre grammar. Use the seed's contour and the requested energy trajectory.
    turns = sum((b - a) * (c - b) < 0 for a, b, c in zip(seed, seed[1:], seed[2:]))
    gap = max(seed, default=60) - min(seed, default=60)
    rows = [("浮现", max(2, min(5, len(seed) // 2)), "theme", 34)]
    if turns or "起伏" in text:
        rows.append(("折返", 2 + turns % 4, "invert", 55))
    rows.append(("延伸", 3 + gap % 4, "variation", 68))
    if any(w in text for w in ("爆发", "热闹", "强烈", "高涨")):
        rows.append(("迸发", 3, "peak", 92))
    rows.append(
        ("回到起点", 4, "return", 45) if "回到" in text else ("渐隐", 3, "dissolve", 20)
    )
    return rows


def named_sections(text):
    # Explicit cue sheets are accepted in every genre, including irregular lengths.
    line = next(
        (line for line in text.splitlines() if "→" in line or "->" in line), None
    )
    if not line:
        return None
    names = re.split(r"→|->", re.split(r"[:：]", line)[-1])
    rows = []
    for token in names:
        m = re.fullmatch(
            r"\s*(.{1,20}?)\s*(?:[（(]?([0-9]{1,2})\s*小节[）)]?)?\s*", token
        )
        if not m:
            raise RequestIssue("请用箭头分隔段落，每段名称最多 20 字。")
        name = m[1].strip()
        bars = int(m[2] or 4)
        rows.append((name, bars))
    return section_roles(rows)


def section_roles(names):
    rows = []
    for i, (name, bars) in enumerate(names):
        function = "theme" if i == 0 else "close" if i == len(names) - 1 else "build"
        energy = 36 if function != "build" else 60
        for words, role, dynamic in [
            (("副歌", "合唱"), "hook", 94),
            (("主歌",), "verse", 48),
            (("追逐", "爆发", "高潮", "冲刺", "穿云"), "peak", 97),
            (("回归", "再现", "重现"), "return", 67),
            (("独奏",), "solo", 83),
            (("展开", "发展"), "develop", 78),
            (("安静", "沉默", "停顿", "留白"), "break", 16),
            (("消散", "渐弱", "淡出", "渐隐"), "dissolve", 21),
        ]:
            if any(w in name for w in words):
                function, energy = role, dynamic
                break
        rows.append((name, bars, function, energy))
    return rows


def generate(text, choice, seed, *, intent=None):
    if intent is None:
        genre = genre_for(text, choice, legacy=True)
        explicit = named_sections(text)
        total = re.search(
            r"(?<![第0-9])(\d+)\s*小节(?!进入|退出|加入|才进|进来|停奏)", text
        )
        count = int(total[1]) if total else None
    else:
        genre = intent.genre
        explicit = section_roles(intent.sections)
        count = intent.bars
    rows = explicit or blueprint(genre, text, seed)
    if not explicit and count is not None:
        if not 4 <= count <= 64:
            raise RequestIssue("请指定 4 到 64 小节。")
        for optional in ("space", "riff", "break", "outro", "build", "close"):
            if len(rows) <= count:
                break
            idx = next((i for i, row in enumerate(rows) if row[2] == optional), None)
            if idx is not None:
                rows.pop(idx)
        while len(rows) > count:
            rows.pop(-2)
        # Allocate integer bars proportionally, guaranteeing one per section.
        weights = [r[1] for r in rows]
        sizes = [1] * len(rows)
        for _ in range(count - len(rows)):
            i = max(range(len(rows)), key=lambda j: weights[j] / sizes[j])
            sizes[i] += 1
        rows = [(row[0], size, *row[2:]) for row, size in zip(rows, sizes)]
    if (
        not 4 <= sum(row[1] for row in rows) <= 64
        or len(rows) > 12
        or any(r[1] < 1 or not r[0] for r in rows)
    ):
        raise RequestIssue("请安排 4 到 64 小节，最多 12 段，每段至少一小节。")
    sections = []
    at = 0
    for i, (name, bars, role, energy) in enumerate(rows):
        theme = {
            "return": "theme",
            "invert": "theme",
            "variation": "theme",
            "outro": "riff",
        }.get(role, role)
        if explicit:
            theme = sections[0]["theme"] if role == "return" and sections else name
        sections.append(
            dict(
                name=name,
                startQN=at,
                endQN=at + bars * 4,
                role=role,
                energy=energy,
                theme=theme,
            )
        )
        at += bars * 4
    return dict(genre=genre, sections=sections, lengthQN=at)


def legacy(length):
    return dict(
        genre=FREE,
        sections=[
            dict(
                name="原曲",
                startQN=0,
                endQN=length,
                role="theme",
                energy=50,
                theme="theme",
            )
        ],
    )


def ideas_for(genre):
    prompts = {
        "古典": [
            ("主题归来", "以古典奏鸣曲的方式发展主题"),
            ("变奏", "主题变奏，逐渐增加装饰"),
            ("模仿追逐", "用赋格的方式让两个声部模仿"),
            ("短篇", "写一首12小节的古典小品"),
        ],
        "摇滚": [
            ("乐队合奏", "摇滚，主歌克制，副歌有力"),
            ("吉他独奏", "摇滚，中间留给吉他独奏"),
            ("直接开唱", "主歌 → 副歌 → 独奏 → 副歌"),
            ("短前奏", "前奏2小节 → 主歌4小节 → 副歌4小节"),
        ],
        "现代": [
            ("极简", "极简音乐，让节奏逐渐错开"),
            ("声音碎片", "从声音碎片开始，再慢慢聚合"),
            ("留白", "回声 → 留白 → 逐层叠加 → 渐隐"),
            ("短循环", "12小节极简音乐"),
        ],
        "配乐": [
            ("旁白下的长音", "纪录片配乐，16小节，前8小节无鼓，用长音给旁白留空间"),
            ("转场前停顿", "电影配乐，保留前2小节，第9小节转场前收住旋律，留下半拍停顿"),
            ("主题再现", "电影配乐，16小节，保留前2小节，最后4小节让主题在低音区回归"),
            ("夜间追逐", "电影配乐，追逐，16小节，渐强，保持低音脉动"),
        ],
        FREE: [
            ("自由生长", "由开头的旋律自由生长"),
            ("先静后动", "从安静开始慢慢爆发"),
            ("回到起点", "起伏过后回到起点"),
            ("自定段落", "晨雾3小节 → 远行5小节 → 渐隐2小节"),
        ],
        AUTO: [
            ("纪录片旁白", "纪录片配乐，16小节，速度80，前8小节无鼓，旁白下用长音"),
            ("人物回忆", "电影配乐，钢琴开头，保留前2小节，低声部回应主题"),
            ("追逐转场", "电影配乐，16小节，追逐，渐强，第9小节进入高潮"),
            ("片尾远景", "电影配乐，8小节，前4小节无鼓，逐渐减弱，收在长音上"),
        ],
    }
    return prompts.get(
        genre,
        [
            ("短篇", f"8小节{genre}"),
            ("完整一首", f"24小节{genre}"),
            ("渐强", "轻声 → 展开 → 爆发 → 渐隐"),
            ("回到开头", "主题 → 发展 → 再现"),
        ],
    )
