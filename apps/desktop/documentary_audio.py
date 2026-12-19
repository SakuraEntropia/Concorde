"""Original procedural soundtrack voices, shared by the desktop and CLI.

No native plug-ins, samples, model or automatic installation. The optional
NumPy import is deferred until the render worker actually needs it.
"""
import importlib
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import wave

import mixing
import performance
import session

RATE = 44100
TAU = None
np = None


def _load_numpy():
    try:
        return importlib.import_module("numpy")
    except (ImportError, OSError):
        pass
    # A source installation may already have NumPy in the local audio host.
    # Append only the repository-owned host directory, never a project path.
    host = session.ROOT / ".concorde-local" / "host"
    if (host / "numpy").is_dir() and str(host) not in sys.path:
        sys.path.append(str(host))
        try:
            return importlib.import_module("numpy")
        except (ImportError, OSError):
            pass
        finally:
            sys.path.remove(str(host))
    raise RuntimeError("配乐试听需要 NumPy。请在启动桌面端的 Python 环境中安装兼容版本。")


def ramp(t):
    s = np.clip(t, 0, 1)
    return s * s * (3 - 2 * s)


def noise(t, hz, rng):
    # Continuously interpolated random body/air noise.
    points = int(t[-1] * hz) + 2
    return np.interp(t, np.arange(points) / hz, rng.standard_normal(points)).astype("f")


def place(stereo, x, pan):
    p = np.clip(pan, -1, 1)
    stereo[0] += np.sqrt(1 - p) * x
    stereo[1] += np.sqrt(1 + p) * x


def piano(t, hz, v, dur, pan, rng):
    """Felt hammer, three slightly detuned stiff strings and a wooden resonance."""
    output = np.zeros((2, len(t)), dtype="f")
    # The hammer excites a different spectrum on each key. Keep a key's
    # character consistent when the theme returns.
    key = np.random.default_rng(round(hz * 100))
    b = .00045 * (hz / 440)**1.48
    tilt = min(1, (496 / hz)**.64)
    speed = (hz / 440)**.57
    pressure = min(1, v**.6)
    attack = .0065 - .0027 * pressure
    elapsed = t + (.000112 * v) * (1 - np.exp(-35 * t))
    modes = (.89, .66, .31, .16, .12, .045, .014, .016, .024, .019, .012)
    for k, level in enumerate(modes, 1):
        frequency = hz * k * math.sqrt((1 + b * k * k) / (1 + b))
        if frequency > 9400:
            break
        # Quick transfer to the bridge followed by the slower singing decay.
        body = np.exp(-t * speed * (.61 + .39 * k + .038 * k * k))
        direct = np.exp(-t * speed * (6.9 + 1.83 * k))
        env = (direct * .61 + body * .46) * ramp(t / attack)
        if k > 1:
            level *= tilt * pressure * key.uniform(.81, 1.19)
        phase = key.uniform(-3.14, 3.14)
        for i, cents in enumerate((-.83, .08, 1.13)):
            scale = 2**((cents + key.uniform(-.14, .14)) / 1200)
            angle = TAU * frequency * scale * elapsed + phase + key.uniform(-.36, .36)
            x = level * env * np.sin(angle)
            place(output, x / 3, pan + .16 * (i - 1))

    # Mechanical action excites a broad cloud of short, low modes.
    u = t[:round(RATE * .38)]
    wood = np.zeros_like(u)
    for f in (91, 119, 148, 181, 237, 278, 318, 409, 453, 546, 671, 825, 930, 1570, 2190):
        wood += np.cos(TAU * f * u + rng.uniform(-3.14, 3.14)) * np.exp(-u * (19 + f / 33))
    felt = noise(u, 3200, rng) * .19 + noise(u, 9600, rng) * .072
    thump = .079 * wood + .21 * noise(u, 500, rng) * np.exp(-u * 54)
    impact = (1.69 * thump + felt * np.exp(-u * 53)) * ramp(u / .0025)
    place(output[:, :len(u)], impact, pan * .44)
    # Nearby open strings let a little sound outlast the keystroke.
    for ratio in (.5, 1.5, 2.002, .25):
        ring = np.sin(TAU * ratio * hz * t) * np.exp(-1.8 * t) * ramp(t / .05)
        place(output, ring * .078, rng.uniform(-.48, .48))
    output *= np.exp(-np.maximum(t - dur, 0) * 7)
    return output * (.58 * v**1.12 * tilt**.7)


def harp(t, hz, v, dur, pan, rng):
    output = np.zeros((2, len(t)), dtype='f')
    x = np.zeros_like(t)
    for k, amp in enumerate((1, .24, .1, .052, .035, .015, .008), 1):
        w = math.sqrt(1 + .000055 * k * k) * k
        decay = (.7 + .29 * k + .195 * k * k) * (hz / 415)**.65 * 1.36
        x += amp * np.sin(hz * TAU * w * t + 1.93 * k) * np.exp(-t * decay)
    x += noise(t, 3200, rng) * .12 * np.exp(-t * 61)
    x *= ramp(t / .0035) * np.exp(-np.maximum(t - dur, 0) * 3)
    place(output, x * .337 * v**1.16, pan)
    return output


def bowed(t, hz, v, dur, pan, part, rng):
    string = part == 'keys'
    bass = part == 'bass'
    count = 6 if string else 2 if bass else 1
    output = np.zeros((2, len(t)), dtype='f')
    attack = (.34 if string else .08 if bass else .12) * rng.uniform(.84, 1.14)
    if string:
        attack *= max(.68, 1.17 - .53 * v)
    release = .62 if string else .28 if bass else .21
    env = ramp(t / attack) * ramp((dur + release - t) / release)
    env *= (.68 + .32 * np.sin(np.pi * np.minimum(1, t / (dur + .15)))**2)
    env *= 1 + .024 * noise(t, 3, rng)
    # Downbeats swell into the development, then pull away before the coda.
    if string:
        modes = [1, .62, .44, .255, .187, .118, .092, .059, .044, .036, .028, .017, .011, .009]
        level = .203
    elif bass:
        modes = [1, .53, .22, .095, .061, .034, .022, .02, .014]
        level = .366
    else:
        modes = [1, .16, .21, .045, .048, .018, .015]
        level = .311
    for i in range(count):
        spread = (2 * i + 1) / count - 1
        cents = (spread * 9 + rng.uniform(-.65, .65)) if string else spread * 2.1
        vibrato = np.sin(rng.uniform(4.3, 5.7) * TAU * t +
                         rng.uniform(0, 6.28) + .27 * noise(t, 4, rng))
        cents = cents + (7.1 if string else 3.2) * vibrato * ramp((t - .08) / .33)
        cents += (2.55 if not bass else .72) * noise(t, 4, rng)
        cents -= rng.uniform(2, 14) * np.exp(-21 * t)
        phase = TAU * hz * (t + np.cumsum(cents, dtype='f') * (.00057762265 / RATE))
        phase += rng.uniform(0, 6.28)
        # Bow changes are staggered between desks. High partials relax
        # first, keeping the lower strings connected through the change.
        pressure = np.ones_like(t)
        if string or bass:
            pressure *= ramp((t - rng.uniform(0, .047)) / rng.uniform(.04, .19))
            if dur > 1.7:
                change = dur * rng.uniform(.43, .69)
                pressure *= 1 - .44 * np.exp(-((t - change) / .103)**2)
            pressure *= .87 + .12 * np.sin(3.6 * t + rng.uniform(0, 6.28))
        x = np.zeros_like(t)
        for k, amp in enumerate(modes, 1):
            amp *= (min(1, v)**.62 * rng.uniform(.79, 1.12) if k > 1 else 1)
            component = amp * np.sin(phase * k + rng.uniform(-1, 1))
            x += component * pressure if k > 2 else component
        x *= (1 + .046 * noise(t, 5, rng)) * (.26 + .74 * pressure)
        place(output, x * (1 / math.sqrt(count)), pan + spread * (.63 if string else .08))
    air = .023 * noise(t, 4400, rng) + .021 * noise(t, 1200, rng)
    if string:
        air += .013 * noise(t, 13200, rng)
    place(output, air, pan)
    output *= env * level * v**1.05
    return output


def drum(t, p, v, pan, rng):
    output = np.zeros((2, len(t)), dtype='f')
    if p == 49:
        for k in (-.46, .32):
            x = .074 * noise(t, 12500, rng) + .14 * noise(t, 4500, rng) + .13 * noise(t, 1400, rng)
            place(output, x * np.exp(-2.4 * t) * ramp(t / .053) * v, k)
    else:
        f = 49 if p == 36 else 74
        a = TAU * (f * t + .91 * (1 - np.exp(-t * 32)))
        x = np.sin(a) + .24 * np.sin(a * 1.49) + .19 * np.sin(a * 2.04)
        x += (.31 * noise(t, 800, rng) + .12 * noise(t, 6200, rng)) * np.exp(-t * 14)
        place(output, .61 * x * np.exp(-t * 4.7) * ramp(t / .019) * v, pan)
    return output


def hall(sends, rng):
    """Decorrelated early reflections and a diffuse tail with frequency damping."""
    N = sends.shape[-1]
    length = int(2.9 * RATE)
    size = min(2**22, 1 << (N + length - 2).bit_length())
    block = size - length + 1
    t = np.arange(length, dtype='f') / RATE
    reverb = np.zeros_like(sends)
    for ch in (0, 1):
        noise_tail = noise(t, 11000, rng) * np.exp(-t * 4.15) + .73 * \
            noise(t, 2900, rng) * np.exp(-t * 2.68)
        kernel = noise_tail * ramp((t - .025) / .067)
        kernel *= .28 / np.linalg.norm(kernel)
        for at, level in ((.023, .18), (.031, .16), (.051, -.155), (.064, .11), (.084, -.106)):
            kernel[round((at + rng.uniform(-.004, .004)) * RATE)] += level
        kernel -= kernel.mean()
        response = np.fft.rfft(kernel, n=size)
        for left in range(0, N, block):
            right = left + block
            source = .67 * sends[ch, left:right] + .33 * sends[1 - ch, left:right]
            tail = np.fft.irfft(np.fft.rfft(source, n=size) * response, n=size)
            reverb[ch, left:left + size] += tail[:N - left]
    return reverb



def _voice(part, t, pitch, velocity, duration, pan, rng):
    hz = 440 * 2**((pitch - 69) / 12)
    v = velocity / 80
    if part in ("upper", "pluck"):
        voice = piano if part == "upper" else harp
        return voice(t, hz, v, duration, pan + (pitch - 67) * .008, rng)
    if part == "drums":
        return drum(t, pitch, v, pan, rng)
    return bowed(t, hz, v, duration, pan, part, rng)


def _stem(doc, part, pan, seconds, n, rng):
    stem = np.zeros((2, n), dtype="f")
    for _, at, beats, pitch, velocity, _ in performance.played(doc, part, internal=True):
        offset = round(at * seconds * RATE)
        remaining = beats * seconds
        # Bound voice scratch arrays on whole-cue pedal notes. Sustained
        # instruments change bow or breath. Struck tones naturally die away.
        sustained = part in ("keys", "lower", "bass")
        while remaining > 0 and offset < n:
            duration = min(remaining, 12 if sustained else 26)
            frames = min(round((duration + 1.42) * RATE), n - offset)
            t = np.arange(frames, dtype="f") / RATE
            stem[:, offset:offset + frames] += _voice(part, t, pitch, velocity, duration, pan, rng)
            if not sustained:
                break
            remaining -= duration
            offset += round(duration * RATE)
    return stem


def _master(mix):
    # Filter one channel at a time. Pad long cues to avoid enormous scratch
    # buffers in FFTs at tempos with prime frame counts.
    n = mix.shape[-1]
    size = n if n <= 2**22 else 1 << (n - 1).bit_length()
    freq = np.fft.rfftfreq(size, 1 / RATE)
    eq = 1 / (1 + (28 / np.maximum(freq, .01))**6) / (1 + (freq / 14500)**4)
    del freq
    for channel in mix:
        channel[:] = np.fft.irfft(np.fft.rfft(channel, n=size) * eq, n=size)[:n]
    fade_in = ramp(np.arange(round(.007 * RATE), dtype="f") / (.007 * RATE))
    fade_out = ramp(np.arange(round(.64 * RATE), dtype="f")[::-1] / (.64 * RATE))
    mix[:, :len(fade_in)] *= fade_in
    mix[:, -len(fade_out):] *= fade_out
    mix *= .61
    np.tanh(mix, out=mix)
    peak = max(np.max(mix), -np.min(mix))
    if not np.isfinite(peak) or peak == 0:
        raise ValueError("当前没有可听音符，请检查静音与独奏设置。")
    mix *= .862 / peak


def render_score(output, doc, bpm, mute, *, mp3=False):
    """Render an already validated score and its current monitoring state."""
    global np, TAU
    if not any(doc[r] and not muted for r, muted in zip(session.ROLES, mute)):
        raise ValueError("当前没有可听音符，请检查静音与独奏设置。")
    if not (50 <= bpm <= 190 and 16 <= doc["lengthQN"] <= 256):
        raise ValueError("工程速度或长度超出配乐渲染范围。")
    if np is None:
        module = _load_numpy()
        TAU = module.float32(2 * module.pi)
        np = module
    if mp3:
        import lameenc
    rng = np.random.default_rng(188)
    mix_plan = mixing.plan(doc, doc.get("mix"))
    seconds = 60 / bpm
    n = round(seconds * doc["lengthQN"] * RATE)
    mix = np.zeros((2, n), dtype="f")
    sends = np.zeros_like(mix)
    for part, muted in zip(session.ROLES, mute):
        if muted or not doc[part]:
            continue
        gain, pan, send = mix_plan[part]
        stem = _stem(doc, part, pan, seconds, n, rng)
        stem *= 10**(gain / 20)
        mix += stem
        stem *= send * (1.76 if part == "upper" else 2.03)
        sends += stem
        del stem
    mix += hall(sends, rng)
    del sends
    _master(mix)

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), "wb") as wav:
        wav.setparams((2, 2, RATE, 0, "NONE", ""))
        for start in range(0, n, RATE):
            pcm = np.round(32767 * mix[:, start:start + RATE]).astype("<i2").T
            wav.writeframesraw(pcm.tobytes())
    if mp3:
        enc = lameenc.Encoder()
        enc.set_bit_rate(192)
        enc.set_in_sample_rate(RATE)
        enc.set_channels(2)
        enc.set_quality(2)
        with output.with_suffix(".mp3").open("wb") as target, wave.open(str(output), "rb") as wav:
            while block := wav.readframes(RATE):
                target.write(enc.encode(block))
            target.write(enc.flush())


def export_wav(path, doc, bpm, mute):
    """Publish only a complete WAV, keeping an existing destination on failure."""
    path = Path(path)
    with TemporaryDirectory(dir=path.parent) as temp:
        wav = Path(temp) / "cue.wav"
        try:
            render_score(wav, doc, bpm, mute)
        except MemoryError:
            raise RuntimeError("内存不足，请关闭其他程序后再导出配乐试听。") from None
        wav.replace(path)
