"""Integer grid viewport. The arrangement overview always spans the full song."""

from dataclasses import dataclass

TIME = (16, 12, 8, 6, 4, 2)
PITCH = (49, 36, 28, 21, 16, 12, 8, 5)


def clamp(value, low, high):
    return max(low, min(high, value))


@dataclass
class Roll:
    left: int = 0
    beats: int = 16
    high: int = 74
    rows: int = 21
    length: int = 16

    @property
    def right(self):
        return self.left + self.beats

    @property
    def low(self):
        return self.high - self.rows + 1

    def fit(self, pitches):
        self.left, self.beats = 0, 16
        low, high = min(pitches, default=60), max(pitches, default=60)
        self.rows = min(49, max(21, high - low + 5))
        self.high = clamp((low + high + self.rows) // 2, 35 + self.rows, 84)

    def pan(self, dx=0, dy=0):
        self.left = clamp(self.left + dx, 0, self.length - self.beats)
        self.high = clamp(self.high + dy, 35 + self.rows, 84)

    def zoom(self, axis, step, at=0.5):
        at = clamp(at, 0, 1)
        if axis == "time":
            width = self.beats
            index = TIME.index(width)
            self.beats = TIME[clamp(index + step, 0, len(TIME) - 1)]
            self.pan(dx=round(at * (width - self.beats)))
        else:
            rows = self.rows
            choices = sorted(set((*PITCH, rows)), reverse=True)
            index = choices.index(rows)
            self.rows = choices[clamp(index + step, 0, len(choices) - 1)]
            self.pan(dy=round(at * (self.rows - rows)))

    def reveal(self, beat, pitch):
        if not self.left <= beat < self.right:
            self.pan(dx=int(beat) - self.left - self.beats // 2)
        if not self.low <= pitch <= self.high:
            self.pan(dy=pitch - self.high + self.rows // 2)
