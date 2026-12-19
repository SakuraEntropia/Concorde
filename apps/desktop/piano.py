"""Direct score editing. One gesture is one undo record."""

from copy import deepcopy
from uuid import uuid4
from pathlib import Path
import sys
import wave
import audio
import orchestra
import plugin_host
from session import ROLES
from performance import PPQ
from viewport import clamp
from deepseek import validate

# Original two-bar seed. No generation or accompaniment hidden in this fixture.
MOTIF = [
    (0, 0.75, 62, 75),
    (0.75, 0.25, 69, 63),
    (1, 1.5, 67, 70),
    (3, 0.5, 65, 62),
    (3.5, 0.5, 64, 55),
    (4, 0.75, 62, 67),
    (4.75, 0.25, 69, 60),
    (5, 1, 72, 78),
    (6.5, 0.5, 71, 57),
    (7, 0.75, 69, 66),
]


def _fine(event):
    # Tk maps Option to Mod2 on macOS and uses a separate Alt bit on Windows.
    mask = 0x10 if sys.platform == "darwin" else 0x20008
    return bool(getattr(event, "state", 0) & mask)


class Piano:
    def piano_pitch(self, y):
        return clamp(self.hi - int((y - self.top) / self.rh), self.lo, self.hi)

    def piano_beat(self, x):
        return self.roll.left + (x - self.left) / self.cell

    def note_at(self, at, pitch):
        # A one-tick note is often narrower than a pixel. Match the visible mark
        # when no note covers the pointer at its exact musical position.
        near = None
        distance = 2.5
        for n in self.doc[ROLES[self.role]]:
            if n[3] != pitch:
                continue
            if n[1] <= at < n[1] + n[2]:
                return n
            dx = abs((at - n[1]) * self.cell - 1)
            if (
                n[2] * self.cell < 3
                and dx < distance
                and self.roll.left <= n[1] < self.roll.right
            ):
                near, distance = n, dx
        return near

    def sound_note(self, pitch):
        if self.running:
            return
        if not hasattr(self, "audition"):
            self.audition = audio.Output()
        self.audition.stop()
        self.key_token = object()
        token = self.key_token
        number = orchestra.selected(self.rack, ROLES[self.role])
        if number is not None:
            path = Path(self.tmp.name) / f"key-{number}-{pitch}.wav"
            if path.is_file() and not getattr(self, "key_job", None):
                self.audition.start(path, False)
                return
            if getattr(self, "key_job", None):
                self.key_job.cancel()
            role = ROLES[self.role]
            doc = {"lengthQN": 1, **{r: [] for r in ROLES}}
            doc[role] = [["key", 0, 0.65, pitch, 84, 0]]
            rack = {role: {"instrument": orchestra.slot(number)}}
            job = self.key_job = self.render_pool.submit(
                plugin_host.render, path, doc, 100, [False] * 6, 0, rack
            )

            def ready():
                if self.closed or self.key_token is not token:
                    return
                if not job.done():
                    self.root.after(25, ready)
                    return
                self.key_job = None
                if (
                    not job.exception()
                    and not self.running
                    and number == orchestra.selected(self.rack, role)
                ):
                    self.audition.start(path, False)

            ready()
            return
        path = Path(self.tmp.name) / "key.wav"
        with wave.open(str(path), "wb") as w:
            w.setparams((1, 2, audio.RATE, 0, "NONE", ""))
            w.writeframes(
                audio.tone(pitch, int(audio.RATE * 0.24), self.role).tobytes()
            )
        self.audition.start(path, False)

    def stretch_edge(self, n, at):
        return (n[1] + n[2] - at) * self.cell < min(7, n[2] * self.cell * 0.32)

    def press_note(self, e, n):
        if e.state & 1:
            self.drag = ("block", self.beat_at(e.x))
            self.sel = None
            self.draw()
            return
        at = self.piano_beat(e.x)
        if n:
            kind = "stretch" if self.stretch_edge(n, at) else "move"
            note = n.copy()
        else:
            grid = PPQ if _fine(e) else 4
            t = clamp(int(at * grid) / grid, 0, self.doc["lengthQN"] - 1 / grid)
            note = [
                "n" + uuid4().hex,
                t,
                min(0.5, self.doc["lengthQN"] - t),
                self.piano_pitch(e.y),
                78,
                0,
            ]
            kind = "draw"
        self.sel = note[0]
        self.drag = (kind, note, e.x, e.y)
        self.draw()
        self.sound_note(note[3])
        self.ghost_note(e)

    def proposal_note(self, e):
        kind, n, x, y = self.drag
        item = n.copy()
        end = self.doc["lengthQN"] * PPQ
        at, duration = round(n[1] * PPQ), round(n[2] * PPQ)
        step = 1 if _fine(e) else PPQ // 4
        delta = round((e.x - x) * PPQ / (self.cell * step)) * step
        if kind == "move":
            item[1] = clamp(at + delta, 0, end - duration) / PPQ
            item[3] = clamp(n[3] + round((y - e.y) / self.rh), 36, 84)
        elif kind == "stretch":
            item[2] = clamp(duration + delta, 1, end - at) / PPQ
        elif abs(e.x - x) > (0 if _fine(e) else 3):
            ticks = round((self.piano_beat(e.x) * PPQ - at) / step) * step
            item[2] = clamp(ticks, step, end - at) / PPQ
        return item

    def ghost_note(self, e):
        n = self.proposal_note(e)
        self.c.delete("ghost")
        x = self.left + (n[1] - self.roll.left) * self.cell
        y = self.top + (self.hi - n[3]) * self.rh
        self.c.create_rectangle(
            x,
            y,
            min(self.split, x + n[2] * self.cell),
            y + self.rh,
            fill="#84e7ca",
            outline="white",
            tags="ghost",
        )

    def place_note(self, e):
        item = self.proposal_note(e)
        kind, n, *_ = self.drag
        self.drag = None
        self.c.delete("ghost")
        if item == n and kind != "draw":
            return
        self.apply_note(n, item)

    def nudge_note(self, delta, stretch=False):
        if not self.sel or self.preview or self.busy or self.inline or self.drag:
            return
        n = next((n for n in self.doc[ROLES[self.role]] if n[0] == self.sel), None)
        if not n:
            return
        item = n.copy()
        field = 2 if stretch else 1
        item[field] = (round(n[field] * PPQ) + delta) / PPQ
        end = round((item[1] + item[2]) * PPQ)
        if item[1] >= 0 and item[2] > 0 and end <= self.doc["lengthQN"] * PPQ:
            self.apply_note(n, item)
        return "break"

    def apply_note(self, n, item):
        if self.locked(item[0]) and item[3] != n[3]:
            self.status = "音高已锁定"
            self.draw()
            return
        d = deepcopy(self.doc)
        r = ROLES[self.role]
        start = round(item[1] * PPQ)
        duration = round(item[2] * PPQ)
        if any(
            x[0] != item[0]
            and x[3] == item[3]
            and round(x[1] * PPQ) < start + duration
            and start < round((x[1] + x[2]) * PPQ)
            for x in d[r]
        ):
            self.status = "同音重叠，请缩短或移动"
            self.sel = None
            self.draw()
            return
        # Replace in place so a duration nudge preserves simultaneous note order.
        for i, current in enumerate(d[r]):
            if current[0] == item[0]:
                d[r][i] = item
                break
        else:
            d[r].append(item)
        d[r].sort(key=lambda x: x[1])
        try:
            validate(d)
        except ValueError:
            self.status = "当前声部无法容纳重叠的音，请改用和弦轨或缩短时值。"
            self.sel = None
            self.draw()
            return
        if item[3] != n[3]:
            self.sound_note(item[3])
        self.commit(
            d, f"起点 {start} ticks · 时长 {duration} ticks · ← → 微调，Shift 调时长"
        )

    def erase_event(self, event=None):
        if self.preview or self.busy or self.inline:
            return
        if event is not None and self.inside_lane(event):
            return self.delete_point(event)
        role = ROLES[self.role]
        if event is not None:
            if not (
                self.left <= event.x < self.split and self.top <= event.y < self.bottom
            ):
                return
            t = self.piano_beat(event.x)
            p = self.piano_pitch(event.y)
            hit = self.note_at(t, p)
            self.sel = hit[0] if hit else None
        if not self.sel:
            return
        if any(l["id"] == self.sel for l in self.doc["locks"]):
            self.status = "音符已锁定"
            self.draw()
            return "break"
        d = deepcopy(self.doc)
        d[role] = [n for n in d[role] if n[0] != self.sel]
        self.sel = None
        self.commit(d, "已删除音符")
        return "break"

    def expand_roll(self):
        if getattr(self, "compact_state", None):
            self.splitter, self.auto_open = self.compact_state
            self.compact_state = None
        else:
            self.compact_state = (self.splitter, self.auto_open)
            self.splitter = 64
            self.auto_open = False
        self.draw()

    def load_motif(self):
        if self.busy or self.preview or any(self.doc[r] for r in ROLES):
            return
        d = deepcopy(self.doc)
        d["upper"] = [[f"seed{i}", *row, 0] for i, row in enumerate(MOTIF)]
        self.role = 0
        self.commit(d, "两小节动机 · 空格试听，点按添加，拖动右端改变时值")
        self.fit(False)
        self.roll.zoom("time", 2, 0)
        self.entry.delete("1.0", "end")
        self.entry.insert(
            "1.0",
            "写成 8 小节室内配乐。保留前两小节的动机，开头独奏，靠停顿和力度拉开距离。第 5 小节开始竖琴把跳进拆成短句，不加副旋律，结尾别收死，全程无鼓。",
        )
        self.draw()
