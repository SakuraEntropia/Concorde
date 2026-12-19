"""Keep PyTorch in one cancellable local worker, away from Tk and audio."""
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import threading
import time

from session import ROOT, RequestIssue
import midi_adapters


MODEL = "Concorde MIDI v2"
ENGINE = "concorde-midi/2"
WEIGHTS = "d5f96a31b3b5645f12d4b7329fbdf22b40eab47b2532a75dc47117caa26f145a"
MODELS = {"v2": MODEL, "v3": "Concorde MIDI v3 · 7B"}
WORKER = ROOT / "ml/midi/desktop_worker.py"
LOCAL = ROOT / ".concorde-local"
BASES = {"v2": LOCAL / "Qwen2.5-1.5B-Instruct/model.safetensors",
         "v3": LOCAL / "Qwen2.5-7B-Instruct/model.safetensors.index.json"}


def folder(version):
    return ROOT / "ml/models" / ("concorde-midi-" + version)


def checksum(model):
    if model == MODEL:
        return WEIGHTS
    if model == MODELS["v3"]:
        return "a9550419df793dd2cbbc75bc38fc639fdb56c1a17b0b4323630cbc4a4d4a177e"
    match = midi_adapters.MODEL.fullmatch(model) if isinstance(model, str) else None
    if match:
        return match[2]
    raise RequestIssue("本地模型版本无法识别。")


def is_v3(model):
    return model == MODELS["v3"] or (isinstance(model, str) and bool(midi_adapters.MODEL.fullmatch(model)))


def installed(version):
    base = BASES[version]
    required = [base, base.parent / "tokenizer.json", base.parent / "config.json"]
    if version == "v3":
        required.extend(base.parent / f"model-{i:05d}-of-00004.safetensors" for i in range(1, 5))
    return all(p.is_file() for p in required)


def interpreter():
    configured = os.environ.get("CONCORDE_MIDI_PYTHON")
    if configured:
        return configured
    venv = LOCAL / "midi-env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if venv.is_file():
        return str(venv)
    if os.name == "nt" and Path(sys.executable).name.lower() == "pythonw.exe":
        return str(Path(sys.executable).with_name("python.exe"))
    return sys.executable


class Client:
    model = MODEL
    local_midi = True

    def __init__(self, version=None, *, adapter_name=None):
        large = (folder("v3") / "adapter_model.safetensors").is_file() and installed("v3")
        self.version = version or ("v3" if large or not BASES["v2"].is_file() else "v2")
        self.model = MODELS[self.version]
        self.adapter = folder(self.version) / "adapter_model.safetensors"
        self.adapter_name = adapter_name
        if adapter_name is not None:
            if self.version != "v3":
                raise RequestIssue("自训练卡点模型需要 v3 基座。")
            try:
                self.model = midi_adapters.identity(adapter_name)
            except (OSError, ValueError) as exc:
                raise RequestIssue("本地 LoRA 未注册或登记文件已损坏。") from exc
            self.adapter = midi_adapters.REGISTRY / adapter_name / midi_adapters.WEIGHT
        self._process = None
        self._serial = threading.Lock()
        self._state = threading.Lock()

    def ready(self):
        return (self.adapter.is_file() and self.adapter.stat().st_size > 1024
                and WORKER.is_file() and installed(self.version))

    def setup_hint(self):
        if self.adapter_name and not self.adapter.is_file():
            return "本地 LoRA 文件缺失，请核对登记目录。"
        if self.version == "v3" and any(BASES["v3"].parent.glob("*.safetensors.part")):
            return "7B 基座仍在下载，请等待四个分片校验完成后重试。"
        if not self.adapter.is_file() or not WORKER.is_file():
            return "请在包含 ml/midi 和本地模型权重的完整 Concorde 仓库中启动。"
        if self.adapter.stat().st_size <= 1024 or not installed(self.version):
            return f"请在仓库根目录运行 python ml/midi/setup_desktop.py --version {self.version}"
        return "本机推理 · 首次使用时加载权重，支持 CPU 或 CUDA。"

    def _start(self):
        with self._state:
            if self._process is None or self._process.poll() is not None:
                if not self.ready():
                    raise RequestIssue(self.setup_hint())
                env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                           PYTHONUTF8="1", TOKENIZERS_PARALLELISM="false")
                # Do not forward service credentials or load Python modules from a project.
                for key in tuple(env):
                    if key.upper().endswith(("_API_KEY", "_TOKEN")):
                        env.pop(key)
                python = interpreter()
                env.setdefault("HF_HOME", str(LOCAL / "hf-cache"))
                env.pop("PYTHONPATH", None)
                if python == sys.executable and (LOCAL / "deps").is_dir():
                    env["PYTHONPATH"] = str(LOCAL / "deps")
                cmd = [python, "-u", str(WORKER), "--version", self.version,
                       "--expected-sha256", checksum(self.model)]
                if self.adapter_name:
                    cmd.extend(["--adapter", self.model])
                self._process = subprocess.Popen(
                    cmd, cwd=ROOT, env=env,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=None if os.getenv("CONCORDE_MIDI_DEBUG") else subprocess.DEVNULL,
                    encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            return self._process

    def close(self):
        with self._state:
            proc, self._process = self._process, None
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()

    def call(self, payload, *, cancel, progress=None):
        with self._serial:
            if cancel.is_set():
                raise RequestIssue("已取消生成。")
            try:
                if progress is not None and (self._process is None or self._process.poll() is not None):
                    progress.put(f"正在校验并加载本地 {self.version} 权重，随后开始首批推理…")
                proc = self._start()
                result = Queue()

                def exchange():
                    try:
                        proc.stdin.write(json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n")
                        proc.stdin.flush()
                        result.put(proc.stdout.readline())
                    except (ValueError, OSError):
                        result.put("")

                # No half-read response may be consumed by the next request.
                threading.Thread(target=exchange, daemon=True).start()
                started = time.monotonic()
                while True:
                    if cancel.is_set():
                        raise RequestIssue("已取消生成。")
                    if time.monotonic() - started > 900:
                        raise RequestIssue("本地推理超时。请缩短选区或使用更少的小节。")
                    try:
                        line = result.get(timeout=0.1)
                        break
                    except Empty:
                        pass
                if not line:
                    raise RequestIssue("本地模型未启动。请运行 python ml/midi/setup_desktop.py 检查依赖和权重。")
                reply = json.loads(line)
                if not isinstance(reply, dict):
                    raise ValueError("worker protocol")
                if "error" in reply:
                    raise RequestIssue(str(reply["error"])[:160])
                return reply
            except RequestIssue:
                self.close()
                raise
            except (OSError, ValueError) as exc:
                self.close()
                raise RequestIssue("无法运行本地模型，请检查 Python 环境和权重。") from exc
