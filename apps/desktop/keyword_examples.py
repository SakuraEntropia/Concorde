"""Original four-beat listening examples, independent of score-generation rules."""

from dataclasses import dataclass

from session import ROLES

# A clip is immutable so the exact voices and events can also key the WAV cache.
Note = tuple[float, float, int, int]  # onset and length in quarter notes, pitch, velocity
Clip = tuple[tuple[str, tuple[Note, ...]], ...]
BEATS = 4


@dataclass(frozen=True)
class Example:
    hint: str
    original: Clip
    effect: Clip


def score(clip: Clip):
    """Build fresh six-track events in the desktop renderer's native format."""
    doc = {"lengthQN": BEATS, **{role: [] for role in ROLES}}
    for role, notes in clip:
        doc[role] = [[f"{role}-{i}", *note, 0] for i, note in enumerate(notes)]
    return doc


def line(pitches, step=0.5, start=0, velocity=78):
    return tuple((start + i * step, step, p, velocity) for i, p in enumerate(pitches))


def solo(notes):
    return (("upper", notes),)


def contour(hint, original, effect):
    return Example(hint, solo(line(original)), solo(line(effect)))


_theme = (64, 67, 65, 69, 67, 62, 64, 60)
_level = (65,) * 8
_call = (72, 76, 74, 79, 76, 74)
_lead = ("upper", line(_call))
_pulse = ("lower", line((48, 48, 48, 48), step=1, velocity=60))
_rhythm = (64, 67, 69, 67)
_chords = ((60, 64, 67, 72), (57, 60, 64, 69))
_high = ("upper", tuple((i, 1, p, 60) for i, pair in enumerate(
    ((64, 67), (65, 69), (62, 67), (64, 67))) for p in pair))

EXAMPLES = {
    "melody.rise": contour("听同音反复怎样变成逐级上行。", _level,
                           (60, 62, 64, 65, 67, 69, 71, 72)),
    "melody.fall": contour("听每个音怎样比前一个更低。", _level,
                           (72, 71, 69, 67, 65, 64, 62, 60)),
    "motif.repeat": contour("听后四个音是否原样重复前四个音。", _theme, _theme[:4] * 2),
    "texture.imitation": Example(
        "听低声部晚一拍进入，模仿高声部的旋律。",
        (_lead, ("lower", line((60,) * 6, start=1))),
        (_lead, ("lower", line([p - 12 for p in _call], start=1)))),
    "motif.inversion": contour("首音不动，听每次上跳变成等距离的下跳。", _theme,
                               [2 * _theme[0] - p for p in _theme]),
    "motif.retrograde": contour("从最后一个音开始，倒着听原来的旋律。", _theme, _theme[::-1]),
    "motif.transpose": contour("整句升高五个半音，旋律轮廓保持不变。", _theme,
                               [p + 5 for p in _theme]),
    "rhythm.triplet": Example(
        "跟着低音数拍，听每拍两音变成均匀的三音。",
        (_pulse, ("upper", line([p for p in _rhythm for _ in range(2)]))),
        (_pulse, ("upper", line([p for p in _rhythm for _ in range(3)], step=1/3)))),
    "rhythm.syncopation": Example(
        "听第二、四个高音提前半拍，延续到下一拍。",
        (_pulse, ("upper", line(_rhythm, step=1))),
        (_pulse, ("upper", ((0, 0.5, 64, 78), (0.5, 1.5, 67, 78),
                            (2, 0.5, 69, 78), (2.5, 1.5, 67, 78))))),
    "texture.arpeggio": Example(
        "听同一组和弦音从一起落下变成依次弹出。",
        solo(tuple((2*i, 2, p, 68) for i, chord in enumerate(_chords) for p in chord)),
        solo(tuple((2*i + j/2, 2 - j/2, p, 68)
                   for i, chord in enumerate(_chords) for j, p in enumerate(chord)))),
    "dynamics.crescendo": Example(
        "音高和节奏不变，听力度从轻到重。",
        solo(line(_level)), solo(tuple((i/2, 0.5, 65, 28 + 12*i) for i in range(8)))),
    "harmony.pedal": Example(
        "上方和声变化时，听底下持续不动的低音。",
        (_high, ("keys", line((48, 41, 43, 48), step=1, velocity=100))),
        (_high, ("keys", ((0, 4, 48, 100),)))),
}
