"""Compare saved states and audition on a common beat clock, without editing Desk.doc."""

from collections import Counter

from arrangement import LABELS
from change_summary import bars
from preview_engine import PreviewEngine
from score_diff import ScoreDiff, merge_ranges
from session import ROLES
from viewport import Roll


class Comparison:
    def __init__(self, left, right):
        a, b = left["score"], right["score"]
        self.diff = ScoreDiff(a, b)
        self.length = min(a["lengthQN"], b["lengthQN"])
        self.common_bpm = left["bpm"]
        self.ranges = merge_ranges(
            (
                (c.start, max(n[1] + n[2] for n in c.notes))
                for group in self.diff.by_role.values()
                for c in group
                if c.start < self.length
            ),
            self.length,
        )
        self.lines = [
            f"速度 {left['bpm']} → {right['bpm']} BPM    ·    长度 {a['lengthQN'] // 4} → {b['lengthQN'] // 4} 小节"
        ]
        if a["sections"] != b["sections"]:
            self.lines.append("段落不同，按开头的拍位对齐，不能保证主歌与高潮对应。")
        if a["lengthQN"] != b["lengthQN"] or left["bpm"] != right["bpm"]:
            self.lines.append(
                f"对照按 A 的速度试听共同的前 {self.length // 4} 小节。单听可听原速全曲。"
            )
        for i, r in enumerate(ROLES):
            old = left.get("rack", {}).get(r, {})
            new = right.get("rack", {}).get(r, {})
            if old != new:

                def plugins(rack):
                    return (
                        "、".join(
                            slot["name"] + ("（旁通）" if slot["bypass"] else "")
                            for slot in rack.values()
                        )
                        or "内置"
                    )

                self.lines.append(
                    f"{LABELS[i]}音色或参数改变 · {plugins(old)} → {plugins(new)}"
                )
            if left["mute"][i] != right["mute"][i]:
                self.lines.append(
                    LABELS[i] + ("已静音" if right["mute"][i] else "取消静音")
                )
            events = self.diff.by_role[r]
            if events:
                counts = Counter(c.kind for c in events)
                ranges = merge_ranges(
                    ((n[1], n[1] + n[2]) for c in events for n in c.notes),
                    max(a["lengthQN"], b["lengthQN"]),
                )
                labels = list(dict.fromkeys(bars(pair) for pair in ranges))
                self.lines.append(
                    f"{LABELS[i]}   新增 {counts['added']}  删除 {counts['removed']}  修改 {counts['modified']}   ·   "
                    + "、".join(labels)
                )
        if not self.diff.roles:
            self.lines.append("六轨音符相同。")
        for field, name in (("mix", "混音"), ("performance", "演奏"), ("shape", "力度"),
                            ("automation", "自动化"), ("keyAreas", "调性"), ("genre", "曲风")):
            if a.get(field) != b.get(field):
                self.lines.append(name + "设置有变化。")
        if a["harmony"] != b["harmony"]:
            self.lines.append("和声计划有变化。")
        if a["locks"] != b["locks"] or left.get("trackLocks") != right.get(
            "trackLocks"
        ):
            self.lines.append("锁定内容有变化。")


class Audition(PreviewEngine):
    """Modal transport reusing the existing PCM cache, slicing and position logic."""

    def __init__(self, desk, notify):
        desk.stop()
        self.desk = desk
        self.root = desk.root
        self.notify = notify
        self.cache = desk.cache
        self.composer = desk.composer
        self.preview = True
        self.before = False
        self.render_job = None
        self.tmp = desk.tmp
        self.player = desk.player
        self.clip_pool = desk.clip_pool
        self.closed = self.running = False
        self.output_slot = desk.output_slot
        self.serial = self.head = 0
        self.stamp = self.doc = None
        self.status = "就绪"
        self.loop = True
        self.range_mode = None
        self.label = ""
        self.group = None

    def active_bpm(self):
        return self.bpm

    def request_mix(self, original):
        # Do not prewarm another version. Only this state passed the trust gate.
        return self.cache.request(self.doc, self.bpm, self.mute, self.rack)

    def audition_mutes(self):
        return self.mute

    def active(self):
        return self.doc

    def play_ranges(self):
        return self.windows

    def start(self, state, label, windows=None, bpm=None, group=None):
        if self.doc:
            self.stop()
        if group is None or group != self.group:
            self.head = 0
        self.group = group
        self.doc = state["score"]
        self.mute = state["mute"]
        self.rack = state.get("rack", {})
        self.bpm = bpm or state["bpm"]
        self.roll = Roll(length=self.doc["lengthQN"])
        self.loop = bool(windows)
        self.windows = windows or ((0, self.doc["lengthQN"]),)
        self.label = label
        self.play()

    def pause(self):
        if self.doc:
            self.stop()
            self.draw()

    def draw(self):
        self.notify(self.label + "  ·  " + self.status, self.head)

    def update_head(self):
        self.draw()

    def close(self):
        self.pause()
        self.closed = True
        self.desk.output_slot = self.output_slot
