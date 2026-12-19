"""Translate confirmed motif choices into explicit, editable program steps."""

import music_keywords as kw
from session import RequestIssue


# Explicit program choices leave reference words in the ordinary arranger intact.
KEYWORDS = {
    "motif.repeat": "repeat",
    "motif.transpose": "transpose",
    "motif.inversion": "invert",
    "motif.retrograde": "retrograde",
    "motif.augmentation": "augment",
    "motif.diminution": "diminish",
    "texture.imitation": "imitate",
    "motif.fragment": "fragment",
    "motif.variation": "rhythm_variation",
    **{word.id: "velocity_curve" for word in kw.bindings("tension")},
}


def concept(keyword):
    """Resolve one chosen keyword, never scan arbitrary or negated prose."""
    if isinstance(keyword, str) and keyword.strip():
        for word in kw.lookup(keyword):
            if word.id in KEYWORDS:
                return word.id
    raise RequestIssue(f"音乐程序暂不支持「{str(keyword)[:48]}」，请选择单个动机或力度关键词。")


def keyword_step(keyword, step_id, fragment, **params):
    """Build one step. The machine validates its domain and references on apply."""
    key = concept(keyword)
    op = KEYWORDS[key]
    if op == "velocity_curve":
        params.setdefault("points", list(kw.PRESETS[kw.BY_ID[key].zh]))
    if "op" in params or "id" in params:
        raise RequestIssue("不能用参数替换操作名称或标识。")
    return dict(op=op, id=step_id, fragment=fragment, **params)


def choices(intent):
    words = list(intent.techniques)
    if "倒影" in words and "动机" in words:
        words.remove("动机")
    if intent.tension:
        words.append(intent.tension)
    return [concept(word) for word in words]


def develop(intent, selected, size, axis):
    """One answer per choice, always referencing the same unmodified phrase."""
    if not selected:
        return []
    # Reserve whole two-bar slots. A shortened answer leaves a rest in its slot.
    answers = [key for key in selected if KEYWORDS[key] not in ("repeat", "imitate")]
    slots = sum(2 if KEYWORDS[key] == "augment" else 1 for key in answers)
    copies = intent.bars // 2 - 1 - slots
    if copies < int("motif.repeat" in selected):
        raise RequestIssue("容纳这些动机变化需要更多小节，请增加偶数小节或减少变化。")
    ops = []
    if copies:
        ops.append(keyword_step("重复", "a_echo", "a", count=copies))
    if "texture.imitation" in selected:
        if intent.singleLine or "lower" in intent.forbidden:
            raise RequestIssue("模仿需要第二轨，请取消单声部或第二轨禁用要求。")
        ops.append(keyword_step("模仿", "answer", "a", track="lower", delay=12, semitones=-7))
    defaults = {
        "invert": dict(axis=axis), "augment": dict(factor=2), "diminish": dict(factor=2),
        "fragment": dict(offset=0, count=4), "rhythm_variation": dict(pattern="seeded"),
    }
    at = (1 + copies) * size
    for key in answers:
        op = KEYWORDS[key]
        ops.append(keyword_step(key, "a_" + op, "a", at=at, **defaults.get(op, {})))
        at += size * (2 if op == "augment" else 1)
    return ops
