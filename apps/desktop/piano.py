"""Direct score editing. One gesture is one undo record."""

from copy import deepcopy
from uuid import uuid4
from pathlib import Path
import wave
import audio
import orchestra
import plugin_host
from session import ROLES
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


class Piano:
    def piano_pitch(self, y):
        return clamp(self.hi - int((y - self.top) / self.rh), self.lo, self.hi)

    def piano_beat(self, x):
        return self.roll.left + (x - self.left) / self.cell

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
            t = clamp(int(at * 4) / 4, 0, self.doc["lengthQN"] - 0.25)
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
        L = self.doc["lengthQN"]
        if kind == "move":
            item[1] = clamp(n[1] + round((e.x - x) * 4 / self.cell) / 4, 0, L - n[2])
            item[3] = clamp(n[3] + round((y - e.y) / self.rh), 36, 84)
        elif kind == "stretch":
            item[2] = clamp(n[2] + round((e.x - x) * 4 / self.cell) / 4, 0.25, L - n[1])
        elif abs(e.x - x) > 3:
            item[2] = clamp(
                round((self.piano_beat(e.x) - n[1]) * 4) / 4, 0.25, L - n[1]
            )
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
        if self.locked(item[0]) and item[3] != n[3]:
            self.status = "音高已锁定"
            self.draw()
            return
        d = deepcopy(self.doc)
        r = ROLES[self.role]
        notes = [x for x in d[r] if x[0] != item[0]]
        if any(
            x[3] == item[3] and x[1] < item[1] + item[2] and item[1] < x[1] + x[2]
            for x in notes
        ):
            self.status = "同音重叠，请缩短或移动"
            self.sel = None
            self.draw()
            return
        d[r] = sorted(notes + [item], key=lambda x: x[1])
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
            d, f"第 {item[1]+1:g} 拍  ·  长 {item[2]:g} 拍  ·  Shift 拖选后改写"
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
            self.sel = next(
                (n[0] for n in self.doc[role] if n[1] <= t < n[1] + n[2] and n[3] == p),
                None,
            )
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
