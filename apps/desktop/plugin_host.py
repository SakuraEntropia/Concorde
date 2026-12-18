"""Desktop side of the isolated VST3 / Audio Unit bridge. No native imports here."""

from pathlib import Path
import base64
import json
import os
import subprocess
import sys
import tempfile

from session import ROLES
import orchestra

WORKER = Path(__file__).with_name("plugin_worker.py")
KINDS = ("instrument", "effect")
SUFFIXES = (".vst3", ".component") if sys.platform == "darwin" else (".vst3",)
MAX_STATE = 12 * 1024 * 1024


class PluginError(RuntimeError):
    pass


def roots():
    if sys.platform == "darwin":
        for folder in (Path("/Library"), Path.home() / "Library"):
            for fmt in ("VST3", "Components"):
                yield folder / "Audio" / "Plug-Ins" / fmt
    elif sys.platform == "win32":
        yield (
            Path(os.environ.get("CommonProgramFiles", r"C:\Program Files\Common Files"))
            / "VST3"
        )
        yield (
            Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "Programs"
            / "Common"
            / "VST3"
        )
    else:
        yield Path.home() / ".vst3"
        yield Path("/usr/lib/vst3")


def catalog(folders=None):
    found = set()
    for root in roots() if folders is None else folders:
        if root.suffix.lower() in SUFFIXES and root.exists():
            found.add(root)
            continue
        for folder, dirs, files in os.walk(root):
            for item in dirs + files:
                if item.lower().endswith(SUFFIXES):
                    found.add(Path(folder) / item)
            dirs[:] = [
                d
                for d in dirs
                if not d.startswith(".") and not d.lower().endswith(SUFFIXES)
            ]
    return sorted(found, key=lambda p: (p.stem.casefold(), p.suffix, str(p)))


def validate_rack(rack):
    if not isinstance(rack, dict) or not set(rack) <= set(ROLES):
        raise ValueError("Invalid tracks")
    for slots in rack.values():
        if not isinstance(slots, dict) or not set(slots) <= set(KINDS):
            raise ValueError("Invalid slots")
        for slot in slots.values():
            if not isinstance(slot, dict) or set(slot) != {
                "path",
                "name",
                "state",
                "bypass",
            }:
                raise ValueError("Invalid plugin")
            for k, maxlen in (("path", 4096), ("name", 512), ("state", MAX_STATE)):
                if (
                    not isinstance(slot[k], str)
                    or len(slot[k]) > maxlen
                    or "\0" in slot[k]
                ):
                    raise ValueError("Bad plugin metadata")
            if (
                type(slot["bypass"]) is not bool
                or not slot["name"]
                or not slot["path"].lower().endswith((".vst3", ".component"))
            ):
                raise ValueError("Invalid plugin reference")
            if orchestra.patch_number(slot) is not None and (
                slot["state"] or slots.get("instrument") is not slot
            ):
                raise ValueError("Invalid built-in slot")
            base64.b64decode(slot["state"], validate=True)
    return rack


def active(rack, mute):
    return {
        r: {k: v for k, v in slots.items() if not v["bypass"]}
        for r, slots in rack.items()
        if not mute[ROLES.index(r)] and any(not v["bypass"] for v in slots.values())
    }


def run(action, **kwargs):
    """A plugin may abort or log to stdout. Keep the response in a private directory."""
    with tempfile.TemporaryDirectory(prefix="concorde-host-") as tmp:
        root = Path(tmp)
        (root / "job.json").write_text(
            json.dumps(dict(action=action, **kwargs)), encoding="utf8"
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(WORKER), tmp],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=None if action == "editor" else 180,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise PluginError("插件响应超时，请检查授权或旁通该插槽。") from None
        except OSError:
            raise PluginError("无法启动插件宿主。") from None
        response = root / "response.json"
        if not response.exists() or proc.returncode:
            raise PluginError("插件进程异常退出，请检查插件版本或旁通该插槽。")
        result = json.loads(response.read_text(encoding="utf8"))
        if "error" in result:
            raise PluginError(result["error"])
        return result


def render(path, doc, bpm, mute, start=0, rack=None, end=None):
    import audio

    slots = active(rack or {}, mute)
    host_root = WORKER.parents[2] / ".concorde-local" / "host"
    if not slots and not (doc.get("mix") and (host_root / "pedalboard").is_dir()):
        return audio.render(path, doc, bpm, mute, start, end)
    validate_rack(slots)
    dest = Path(path)
    # Only replace the destination after a successful host render.
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        wav = Path(tmp) / "mix.wav"
        run(
            "render",
            doc=doc,
            bpm=bpm,
            mute=mute,
            start=start,
            end=end,
            rack=slots,
            wav=str(wav.absolute()),
        )
        os.replace(wav, dest)
