"""Beat-aligned, non-destructive region edits, for both live takes and old scores."""

from copy import deepcopy
from uuid import uuid4

from arrangement import CHORDS
from compatibility_checker import data_error
from session import ROLES, RequestIssue
from variation_generator import Intent


def common_length(a, b):
    return min(a["lengthQN"], b["lengthQN"])


def merge(
    target, source, span, roles, *, protected=(), note_ids=None, bpm=108, modern=True
):
    a, b = span
    if not 0 <= a < b <= common_length(target, source) or any(
        t * 4 != int(t * 4) for t in span
    ):
        raise RequestIssue("请选择两个版本共有的时间范围。")
    tracks = tuple(r for r in ROLES if r in roles and r not in protected)
    if not tracks:
        raise RequestIssue("请选择至少一条没有锁定的轨道。")
    intent = Intent("局部组合", span, tracks, tracks[0], modern, bpm)
    result = deepcopy(target)
    locked = {lock["id"] for lock in target["locks"]}
    used = {n[0] for r in ROLES for n in target[r]}
    skipped = 0

    def inside(n):
        return a <= n[1] and n[1] + n[2] <= b

    for role in tracks:
        incoming = [
            n
            for n in source[role]
            if inside(n) and (note_ids is None or n[0] in note_ids)
        ]
        # A crossing source event cannot safely replace a shorter target note.
        crossing = [
            n for n in source[role] if n[1] < b and a < n[1] + n[2] and not inside(n)
        ]
        if note_ids is None and crossing:
            skipped += len(crossing)
            if not incoming:
                continue
        requested = {n[0] for n in incoming}
        original = target[role]
        fixed = [
            n
            for n in original
            if not inside(n)
            or n[0] in locked
            or (note_ids is not None and n[0] not in requested)
            or (
                note_ids is None
                and any(
                    n[1] < c[1] + c[2]
                    and c[1] < n[1] + n[2]
                    and (role not in ("keys", "drums") or n[3] == c[3])
                    for c in crossing
                )
            )
        ]
        replaced = {n[0]: n for n in original if n not in fixed}
        if note_ids is not None and not requested:
            continue
        # A selected existing note may move. Never erase it when its new
        # position collides with a protected or unselected note.
        accepted = []
        for event in incoming:
            ident, t, d, p, _, _ = event
            if ident in locked or any(
                t < n[1] + n[2]
                and n[1] < t + d
                and (role not in ("keys", "drums") or n[3] == p)
                for n in fixed
            ):
                skipped += 1
                if note_ids is not None and ident in replaced:
                    raise RequestIssue("选中的音与保留音重叠，请缩小选择或换一个音。")
                continue
            note = event.copy()
            if ident in used and ident not in replaced:
                note[0] = uuid4().hex
            used.add(note[0])
            accepted.append(note)
        if incoming and not accepted and replaced:
            raise RequestIssue("所选音全部与保留音冲突，已保留原片段。")
        result[role] = sorted(deepcopy(fixed) + accepted, key=lambda n: n[1])
        if role == "keys" and note_ids is None:
            for i, chord in enumerate(source["harmony"]):
                if a <= i * 4 and i * 4 + 4 <= b:
                    result["harmony"][i] = chord
    error = data_error(target, result, intent)
    if error:
        raise RequestIssue(error)
    if result == target:
        raise RequestIssue("没有可以采纳的变化。已保留锁定音和跨界长音。")
    return result, intent, skipped


def seam_warning(score, span):
    """Flag notes sustained over a splice when the local chord changes beneath them."""
    for t in span:
        if not 0 < t < score["lengthQN"]:
            continue
        bar = int(t // 4)
        tones = {p % 12 for p in CHORDS[score["harmony"][bar]][1]}
        for role in ("keys", "bass", "pluck"):
            if any(
                start < t < start + duration and pitch % 12 not in tones
                for _, start, duration, pitch, *_ in score[role]
            ):
                return f"第 {bar + 1} 小节的衔接有延音落在和弦外，建议试听。"
    return ""
