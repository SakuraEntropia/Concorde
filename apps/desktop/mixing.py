"""Score-level mix intentions. Only rendered sound is changed, never MIDI notes."""

from math import cos, pi, sin, log10
from session import ROLES

# Relative dB, stereo position (-1..1), room send. Fallbacks for missing lanes.
BASE = dict(
    zip(
        ROLES,
        (
            [-1, 0, 0.10],
            [-4, 0.25, 0.14],
            [-5, -0.17, 0.12],
            [-3, 0, 0.02],
            [-4, -0.27, 0.11],
            [-4, 0, 0.05],
        ),
    )
)


def checked(mix):
    if not isinstance(mix, dict) or not set(mix) <= set(ROLES):
        raise ValueError("mix must use track IDs")
    for v in mix.values():
        if not (
            isinstance(v, list)
            and len(v) == 3
            and all(type(x) in (int, float) for x in v)
            and -24 <= v[0] <= 6
            and -1 <= v[1] <= 1
            and 0 <= v[2] <= 0.5
        ):
            raise ValueError("mix is [gain dB -24..6, pan -1..1, room 0..0.5]")
    return mix


def plan(doc, suggested=None):
    settings = checked(suggested if suggested is not None else {})
    active = [r for r in ROLES if doc[r]]
    result = {}
    for r in active:
        gain, pan, room = BASE[r]
        if doc["genre"] in ("古典", "配乐"):
            room += 0.07
        if doc["genre"] in ("电子", "摇滚") and r in ("bass", "drums"):
            gain, room = -1, 0.02
        if len(active) == 1:
            gain, pan = 0, 0
        result[r] = list(settings.get(r, (gain, pan, room)))
    return result


def balance(row, trim=0):
    db, pan, _ = row
    # Equal power balance with unity gain in the centre.
    gain = 10 ** ((db + trim) / 20) * 2**0.5
    theta = (1 + pan) * pi / 4
    return gain * cos(theta), gain * sin(theta)


def channel(signal, row, rate, np, pb):
    """Measure active 50 ms frames once per stem so rests and swells survive."""
    size = rate // 20
    blocks = signal[:, : signal.shape[1] // size * size].reshape(2, -1, size)
    rms = np.sqrt(np.mean(np.square(blocks, dtype=np.float64), axis=(0, 2)))
    active = rms[rms > max(1e-5, float(rms.max(initial=0)) * 0.04)]
    trim = 0
    if active.size:
        level = 20 * log10(float(np.percentile(active, 75)))
        trim = max(-9, min(6, -20 - level))
    left, right = balance(row, trim)
    signal = signal * np.asarray([[left], [right]], dtype=np.float32)
    if row[2]:
        room = pb.Reverb(
            room_size=0.55,
            damping=0.65,
            wet_level=row[2] * 0.5,
            dry_level=0.5,
            width=0.85,
        )
        signal = room(signal, rate)
    return signal
