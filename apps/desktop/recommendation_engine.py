"""Transparent comparisons between viable sibling arrangements, with no quality score."""

from collections import Counter
from statistics import mean

from session import ROLES


def measures(base, version):
    a, b = version.intent.span

    def notes(score, r):
        return [n for n in score[r] if a <= n[1] < b]

    def bag(score, melody):
        if melody:
            return Counter((n[1], n[2], n[3]) for n in notes(score, "upper"))
        return Counter((r, n[1]) for r in ROLES for n in notes(score, r))

    old, new = bag(base, True), bag(version.score, True)
    rhythm, now = bag(base, False), bag(version.score, False)
    early, late = [], []
    for r in ROLES:
        for n in notes(version.score, r):
            (early if n[1] < (a + b) / 2 else late).append(n[4])
    accents = [n[4] for r in ("bass", "drums") for n in notes(version.score, r)]
    return dict(
        velocity=round(mean(early + late)) if early or late else None,
        pulse=round(mean(accents)) if accents else None,
        melody=sum((old & new).values()),
        total=sum(old.values()),
        attack=sum((rhythm - now).values()) + sum((now - rhythm).values()),
        density=sum(now.values()),
        start=round(mean(early)) if early else None,
        growth=round(mean(late) - mean(early)) if early and late else None,
        issues=len(version.validation.advice),
    )


def recommendations(manager):
    items = {
        k: measures(manager.base.score, v)
        for k, v in manager.versions.items()
        if k != "A" and v.validation.ok
    }
    text = manager.base.intent.text
    answers = {}

    def extreme(k, metric, fn):
        values = [m[metric] for m in items.values() if m[metric] is not None]
        return len(set(values)) > 1 and items[k][metric] == fn(values)

    for key, m in items.items():
        reasons = []
        if m["total"] and m["melody"] == m["total"]:
            reasons.append(
                ("保留原旋律", f"原有 {m['total']} 个旋律音的起点、时长和音高都保留。")
            )
        elif m["total"] and extreme(key, "melody", max):
            reasons.append(
                (
                    "原旋律保留最多",
                    f"{m['total']} 个原旋律音中有 {m['melody']} 个起点、时长和音高一致。",
                )
            )
        if extreme(key, "pulse", max):
            reasons.append(
                (
                    "鼓与低音力度最强",
                    f"鼓和贝斯的平均音符力度为 {m['pulse']}，未计入音色增益。",
                )
            )
        if extreme(key, "attack", max):
            reasons.append(
                ("起音变化最多", f"逐轨比较，新增和消失的起音合计 {m['attack']} 个。")
            )
        if m["growth"] and m["growth"] > 0 and extreme(key, "growth", max):
            reasons.append(
                (
                    "后半段力度提升最多",
                    f"后半段平均力度比前半段高 {m['growth']}，按音符力度计算。",
                )
            )
        if extreme(key, "density", max):
            reasons.append(("音符最密", f"同一选区有 {m['density']} 个音符。"))
        if extreme(key, "density", min):
            reasons.append(("音符最少", f"同一选区有 {m['density']} 个音符。"))
        if extreme(key, "start", min):
            reasons.append(
                (
                    "前半段力度最轻",
                    f"前半段平均音符力度为 {m['start']}，实际响度也受音色影响。",
                )
            )
        if extreme(key, "issues", min):
            reasons.append(
                (
                    "协调提示最少",
                    f"规则检查有 {m['issues']} 处可选建议，允许保留不协和音。",
                )
            )
        priorities = []
        for words, focus in (
            (("保留", "旋律"), "旋律"),
            (("温柔", "安静", "轻柔"), "最轻"),
            (("递进", "高潮", "渐强"), "提升"),
            (("震撼", "有力"), "最强"),
            (("密集",), "最密"),
            (("节奏", "鼓点"), "起音"),
        ):
            if any(w in text for w in words):
                priorities.insert(0, focus)

        def order(reason, priorities=priorities):
            return next(
                (i for i, word in enumerate(priorities) if word in reason[0]),
                len(priorities),
            )

        velocity = m["velocity"] if m["velocity"] is not None else "无起音"
        melody = f"{m['melody']}/{m['total']}" if m["total"] else "原段无旋律"
        facts = [(
            "同一选区",
            f"原旋律保留 {melody} · {m['density']} 音 · 平均力度 {velocity} · 规则提示 {m['issues']} 条",
        )]
        if m["issues"]:
            advice = manager.versions[key].validation.advice[0]
            facts.append((f"第 {int(advice.beat // 4) + 1} 小节", advice.text))
        answers[key] = facts + sorted(reasons, key=order)
    return answers
