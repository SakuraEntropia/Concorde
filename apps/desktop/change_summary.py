"""Chinese descriptions grounded only in observable score differences."""

from dataclasses import dataclass
from math import ceil

from arrangement import LABELS
from session import ROLES


def bars(bounds):
    if not bounds:
        return "无音符变化"
    first, last = int(bounds[0] // 4) + 1, ceil(bounds[1] / 4)
    return f"第 {first} 小节" if first == last else f"第 {first}–{last} 小节"


@dataclass(frozen=True)
class Summary:
    label: str
    short: str
    detail: str
    bounds: tuple | None


def describe(role, changes, original, draft):
    name = LABELS[ROLES.index(role)]
    if not changes:
        return Summary(name, "保持不变", name + "保持不变。", None)
    notes = [n for c in changes for n in c.notes]
    bounds = min(n[1] for n in notes), max(n[1] + n[2] for n in notes)
    added = sum(c.kind == "added" for c in changes)
    removed = sum(c.kind == "removed" for c in changes)
    facts = []
    if added or removed:
        net = added - removed
        if role == "drums" and net:
            facts.append(("鼓点更密" if net > 0 else "鼓点更疏") + f"（{net:+} 个）")
        elif added and removed and net:
            facts.append(f"新增 {added} 个音，删除 {removed} 个音")
        elif net:
            facts.append(f"{'增加' if net > 0 else '减少'}了 {abs(net)} 个音符")
        else:
            facts.append(f"替换了 {added} 个音符")
    pitched = [c.new[3] - c.old[3] for c in changes if "pitch" in c.fields]
    if pitched:
        # Only claim an overall transposition when every note in the named
        # bars shifted by the same interval, including partially edited bars.
        left, right = int(bounds[0] // 4) * 4, ceil(bounds[1] / 4) * 4
        count = max(
            sum(left <= n[1] < right for n in doc[role]) for doc in (original, draft)
        )
        if role == "drums":
            facts.append(f"{len(pitched)} 处鼓件变化")
        elif (
            not added
            and not removed
            and len(pitched) == count
            and len(set(pitched)) == 1
        ):
            direction = "升高" if pitched[0] > 0 else "降低"
            facts.append(f"整体{direction} {abs(pitched[0])} 个半音")
        else:
            facts.append(f"{len(pitched)} 个音改变音高")
    for field, label in [("start", "起音时间"), ("duration", "音符长短")]:
        count = sum(field in c.fields for c in changes)
        if count:
            facts.append(f"{count} 处{label}变化")
    velocities = [c.new[4] - c.old[4] for c in changes if "velocity" in c.fields]
    if velocities:
        trend = (
            "增强" if min(velocities) > 0 else "减弱" if max(velocities) < 0 else "变化"
        )
        facts.append(f"{len(velocities)} 个音力度{trend}")
    return Summary(
        name, facts[0], f"{bars(bounds)}，{name}" + "，".join(facts) + "。", bounds
    )


def summaries(diff, original, draft):
    return [describe(r, diff.by_role[r], original, draft) for r in ROLES]
