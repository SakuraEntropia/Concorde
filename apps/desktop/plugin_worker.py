"""Short-lived native plugin host. Invoke via plugin_host.run only."""

import base64
import json
from pathlib import Path
import sys
import sysconfig
import wave

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / ".concorde-local" / "host")]
import audio
import orchestra
from session import ROLES
from plugin_host import PluginError, MAX_STATE, SUFFIXES

RATE = 44100


def messages(notes, bpm, pedal=()):
    events = [(t, 176, 64, value) for t, value in pedal]
    for _, t, d, p, v, _ in notes:
        events.extend([(t, 144, p, v), (t + d, 128, p, 0)])
    held = {}
    for t, cmd, p, v in sorted(events):
        if cmd == 176:
            yield bytes([cmd, p, v]), t * 60 / bpm
            continue
        held[p] = held.get(p, 0) + (1 if v else -1)
        if held[p] == int(bool(v)):
            yield bytes([cmd, p, v]), t * 60 / bpm


def native_path(slot):
    """Keep the selected bundle path in projects. Resolve only in the worker."""
    path = orchestra.resolve(slot)
    if (
        not path.is_absolute()
        or path.suffix.lower() not in SUFFIXES
        or not path.exists()
    ):
        raise PluginError(f"无法找到 {path.name}，请重新选择或旁通。")
    if sys.platform != "win32" or path.suffix.lower() != ".vst3" or not path.is_dir():
        return path

    # Use the Python host's architecture, including when running under emulation.
    arch = {"win-amd64": "x86_64-win", "win32": "x86-win", "win-arm64": "arm64-win"}.get(
        sysconfig.get_platform()
    )
    if not arch:
        raise PluginError("当前 Windows 宿主架构不支持此 VST3 插件包。")
    binary = path / "Contents" / arch / path.name
    # Never search for another binary or follow a redirected bundle entry.
    try:
        if binary.resolve(strict=True) == binary and binary.is_file():
            return binary
    except (OSError, RuntimeError):
        pass
    raise PluginError(f"{path.name} 未找到安全的 {arch} 同名插件文件，请检查安装。")


def _load_state_only(path, name):
    # Pedalboard 0.9.26 probes 1001+ values per parameter even for an empty
    # mapping. The single-job worker only needs the plug-in's opaque state.
    cls = pb.VST3Plugin
    original = cls.__set_initial_parameter_values__

    def initialize(plugin, values):
        if values is None or (type(values) is dict and not values):
            return
        return original(plugin, values)

    cls.__set_initial_parameter_values__ = initialize
    try:
        return pb.load_plugin(str(path), plugin_name=name)
    finally:
        # The original hook is inherited from Pedalboard's Python mixin.
        del cls.__set_initial_parameter_values__


def load(slot, kind):
    path = native_path(slot)
    index = orchestra.patch_number(slot)
    state_only = (
        index is None
        and sys.platform == "win32"
        and path.suffix.lower() == ".vst3"
        and getattr(pb, "__version__", None) == "0.9.26"
        and "__set_initial_parameter_values__" not in vars(pb.VST3Plugin)
        and callable(getattr(pb.VST3Plugin, "__set_initial_parameter_values__", None))
        and isinstance(getattr(pb.VST3Plugin, "raw_state", None), property)
    )
    if index is not None:
        plug = pb.load_plugin(str(path))
        plug.parameters["instrument"].raw_value = index / 128
    elif state_only:
        plug = _load_state_only(path, slot.get("name") or None)
    else:
        plug = pb.load_plugin(str(path), plugin_name=slot.get("name") or None)
    if not (plug.is_instrument if kind == "instrument" else plug.is_effect):
        raise PluginError("该入口类型与插槽不符。请切换乐器 / FX 或更换入口。")
    if slot.get("state"):
        state = base64.b64decode(slot["state"], validate=True)
        if state_only:
            # The mixin's __setattr__ also enumerates parameters by name.
            pb.VST3Plugin.raw_state.__set__(plug, state)
        else:
            plug.raw_state = state
    return plug


def stereo(data, n):
    data = np.asarray(data, dtype=np.float32)
    if data.ndim == 1:
        data = data[None, :]
    if data.shape[0] == 1:
        data = np.repeat(data, 2, axis=0)
    if data.shape[0] != 2 or not np.isfinite(data).all():
        raise PluginError("插件输出的声道或采样值异常。")
    return np.pad(data[:, :n], ((0, 0), (0, max(0, n - data.shape[1]))))


def internal(notes, bpm, i, n):
    # Reuse the default voices for tracks with no instrument insert.
    buf = np.zeros(n // 2 + 2, dtype=np.float32)
    for _, t, d, p, v, _ in notes:
        start = round(t * 60 * audio.RATE / bpm)
        end = round((t + d) * 60 * audio.RATE / bpm)
        buf[start:end] += np.frombuffer(
            audio.tone(p, end - start, i), dtype=np.int16
        ) * (v / 3276800)
    out = np.empty((2, n), dtype=np.float32)
    out[:, ::2] = buf[: (n + 1) // 2]
    out[:, 1::2] = (buf[: n // 2] + buf[1 : n // 2 + 1]) * 0.5
    return out


def mix(doc, bpm, mute, start, rack, wav, end=None):
    duration = doc["lengthQN"] * 60 / bpm
    n = round(duration * RATE)
    master = np.zeros((2, n), dtype=np.float32)
    for i, r in enumerate(ROLES):
        if mute[i] or not doc[r]:
            continue
        slots = rack.get(r, {})
        if "instrument" in slots:
            plug = load(slots["instrument"], "instrument")
            signal = stereo(
                plug(
                    list(
                        messages(audio.played(doc, r), bpm, audio.pedal_events(doc, r))
                    ),
                    duration=duration,
                    sample_rate=RATE,
                    num_channels=2,
                    buffer_size=512,
                ),
                n,
            )
            if np.max(np.abs(signal)) < 1e-7:
                raise PluginError(
                    f"{plug.name} 未发声。请检查音色、授权或表情控制，也可以旁通乐器。"
                )
            del plug
        else:
            signal = internal(audio.played(doc, r, internal=True), bpm, i, n)
        if "effect" in slots:
            fx = load(slots["effect"], "effect")
            signal = stereo(fx(signal, RATE, buffer_size=512), n)
            del fx
        if r in doc.get("mix", {}):
            from mixing import channel

            signal = channel(signal, doc["mix"][r], RATE, np, pb)
        master += signal
    master *= 0.92 / max(1, float(np.max(np.abs(master))))
    # Run from the beginning so seeking retains sustained notes and effect tails.
    result = master[
        :,
        round(start * 60 * RATE / bpm) : (
            None if end is None else round(end * 60 * RATE / bpm)
        ),
    ]
    with wave.open(wav, "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", ""))
        f.writeframes((result.T * 32767).astype("<i2").tobytes())
    return {}


def dispatch(action, **job):
    if action == "render":
        return mix(**job)
    slot = job["slot"]
    if action == "inspect" and not slot.get("name"):
        path = native_path(slot)
        fmt = pb.VST3Plugin if path.suffix.lower() == ".vst3" else pb.AudioUnitPlugin
        choices = fmt.get_plugin_names_for_file(str(path))
        if len(choices) > 1:
            return dict(choices=choices)
        if choices:
            slot["name"] = choices[0]
    plug = load(slot, job["kind"])
    if action == "editor":
        plug.show_editor()
    if orchestra.patch_number(slot) is not None:
        return dict(
            slot=orchestra.slot(
                round(plug.parameters["instrument"].raw_value * 128),
                slot.get("bypass", False),
            )
        )
    state = base64.b64encode(plug.raw_state).decode("ascii")
    if len(state) > MAX_STATE:
        raise PluginError("插件状态过大，请使用较小的预设。")
    return dict(
        slot=dict(
            path=slot["path"],
            name=slot.get("name") or plug.name,
            state=state,
            bypass=slot.get("bypass", False),
        )
    )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    try:
        import numpy as np
        import pedalboard as pb

        result = dispatch(**json.loads((root / "job.json").read_text(encoding="utf8")))
    except ImportError:
        result = dict(
            error="未安装插件宿主。请在仓库根目录运行 npm run plugins 后重试。"
        )
    except PluginError as e:
        result = dict(error=str(e))
    except Exception as e:
        result = dict(error="插件加载或处理失败 · " + str(e)[:210])
    (root / "response.json").write_text(json.dumps(result), encoding="utf8")
