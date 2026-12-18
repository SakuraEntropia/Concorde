"""Render and check each preset exposed in the desktop menu."""

from pathlib import Path
import sys, json, wave, hashlib

if len(sys.argv) != 2:
    raise SystemExit("Usage: python3 plugins/Orchestra/verify.py OUTPUT_DIRECTORY")
root = Path(__file__).resolve().parents[2]
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(root / "apps/desktop"), str(root / ".concorde-local/host")]
import orchestra as o, plugin_worker as w
import numpy as np, pedalboard as pb

w.np = np
w.pb = pb

pluck = []
report = {}
for group, patches in o.GROUPS.items():
    for i, label in patches.items():
        p = w.load(o.slot(i), "instrument")
        pitch = {
            43: 43,
            42: 55,
            58: 42,
            70: 52,
            47: 45,
            72: 81,
            9: 76,
            128: 38,
            32: 47,
            38: 48,
        }.get(i, 64)
        events = [(bytes([144, pitch, 104]), 0.0), (bytes([128, pitch, 0]), 0.4)]
        a = p(events, duration=0.75, sample_rate=44100, num_channels=2, buffer_size=512)
        peak = float(np.max(np.abs(a)))
        report[i] = dict(
            group=group,
            name=label,
            plugin_value=str(p.instrument),
            peak=round(peak, 5),
            key=pitch,
            hash=hashlib.sha256(a.tobytes()).hexdigest()[:14],
        )
        print(i, label, str(p.instrument), round(peak, 4), flush=True)
        if not np.isfinite(a).all() or peak < 1e-6:
            raise ValueError(f"Invalid output {label}")
        if group in list(o.GROUPS)[:5]:
            b = a.copy() * min(2, 0.67 / peak)
            b[:, -2000:] *= np.linspace(1, 0, 2000)
            pluck.append(b)
        del p
with wave.open(str(out / "orchestra-check.wav"), "wb") as f:
    f.setparams((2, 2, 44100, 0, "NONE", ""))
    f.writeframes((np.concatenate(pluck, axis=1).T * 32767).astype("<i2").tobytes())
(out / "orchestra.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(len(report), "patches", len(set(x["hash"] for x in report.values())), "different")
assert all(
    x["peak"] > 0.00001 and x["plugin_value"].split()[0] == str(i)
    for i, x in report.items()
)
