"""GM numbers are zero-based. 128 selects bank 128, program 48 (orchestra kit)."""

from pathlib import Path
import sys

GROUPS = {
    "弦乐": {
        40: "小提琴",
        41: "中提琴",
        42: "大提琴",
        43: "低音提琴",
        44: "弦乐颤弓",
        45: "弦乐拨奏",
        48: "弦乐合奏",
        49: "慢起弦乐",
    },
    "木管": {
        72: "短笛",
        73: "长笛",
        68: "双簧管",
        69: "英国管",
        71: "单簧管",
        70: "巴松管",
        74: "竖笛",
        75: "排箫",
    },
    "铜管": {
        60: "圆号",
        56: "小号",
        59: "弱音小号",
        57: "长号",
        58: "大号",
        61: "铜管合奏",
    },
    "管弦打击": {
        47: "定音鼓",
        9: "钟琴",
        13: "木琴",
        12: "马林巴",
        11: "颤音琴",
        14: "管钟",
        128: "管弦打击组",
    },
    "竖琴与键盘": {46: "竖琴", 0: "三角钢琴", 8: "钢片琴", 6: "羽管键琴", 19: "管风琴"},
    "人声与合奏": {52: "合唱 Ah", 53: "人声 Oh", 54: "合成人声", 55: "乐队齐奏重音"},
    "萨克斯": {
        64: "高音萨克斯",
        65: "中音萨克斯",
        66: "次中音萨克斯",
        67: "上低音萨克斯",
    },
    "电子": {
        80: "方波主音",
        81: "锯齿主音",
        38: "合成贝斯",
        50: "合成弦乐",
        89: "暖垫",
        91: "合唱垫",
        94: "光环垫",
    },
    "拨弦与民族": {
        24: "尼龙吉他",
        25: "钢弦吉他",
        32: "原声贝斯",
        77: "尺八",
        104: "西塔琴",
        105: "班卓琴",
        106: "三味线",
        107: "日本筝",
        108: "卡林巴",
        109: "风笛",
        110: "民族提琴",
        111: "唢呐类 · Shanai",
    },
}
NAMES = {i: n for group in GROUPS.values() for i, n in group.items()}
PREFIX = "builtin:orchestra/"
PATH = (
    Path(__file__).resolve().parents[2]
    / "plugins"
    / "Orchestra"
    / "bin"
    / sys.platform
    / "Concorde Orchestra.vst3"
)


def patch_number(slot):
    path = slot.get("path", "")
    if not path.startswith(PREFIX):
        return None
    s = path[len(PREFIX) :].removesuffix(".vst3")
    if (
        not s.isdecimal()
        or len(s) > 3
        or not 0 <= int(s) <= 128
        or path != f"{PREFIX}{int(s)}.vst3"
    ):
        raise ValueError("Unknown orchestra program")
    return int(s)


def slot(i, bypass=False):
    if type(i) != int or not 0 <= i <= 128:
        raise ValueError("Invalid instrument")
    return dict(
        path=f"{PREFIX}{i}.vst3",
        name=NAMES.get(i, f"GM {i+1}"),
        bypass=bypass,
        state="",
    )


def resolve(s):
    return PATH if patch_number(s) is not None else Path(s["path"])


def selected(rack, r):
    s = rack.get(r, {}).get("instrument", {})
    return None if s.get("bypass") else patch_number(s)


def available():
    import importlib.util

    host = PATH.parents[4] / ".concorde-local" / "host"
    return PATH.is_dir() and (
        (host / "pedalboard").is_dir()
        or importlib.util.find_spec("pedalboard") is not None
    )


def arrange(rack, score, patches):
    from copy import deepcopy

    result = deepcopy(rack)
    for role, i in patches.items():
        if score[role] and "instrument" not in rack.get(role, {}):
            result.setdefault(role, {})["instrument"] = slot(i)
    return result
