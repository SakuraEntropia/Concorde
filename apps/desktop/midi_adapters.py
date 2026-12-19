"""Explicit, local registration of packaged Qwen 7B MIDI LoRA adapters."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / ".concorde-local/midi-adapters"
OFFICIAL = ROOT / "ml/models/concorde-midi-v3"
WEIGHT = "adapter_model.safetensors"
FILES = (WEIGHT, "adapter_config.json", "training.json", "verified.json")
NAME = r"[a-z][a-z0-9_-]{0,31}"
MODEL = re.compile(rf"concorde-midi-v3/({NAME})@([0-9a-f]{{64}})")


def digest(file):
    h = sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read(file):
    if file.stat().st_size > 1024 * 1024:
        raise ValueError("模型配置文件过大。")
    value = json.loads(file.read_bytes())
    if not isinstance(value, dict):
        raise ValueError("模型配置格式错误。")
    return value


def validate(folder, expected):
    """Check the manifest, training contract and dense LoRA A/B pairs before loading PEFT."""
    cfg = read(folder / "adapter_config.json")
    meta = read(folder / "training.json")
    official = read(OFFICIAL / "training.json")
    if (any(meta.get(k) != official[k] for k in ("base", "model_sha256", "tokenizer", "ppq"))
            or cfg.get("base_model_name_or_path") != official["base"]
            or cfg.get("peft_type") != "LORA" or cfg.get("task_type") != "CAUSAL_LM"
            or type(cfg.get("r")) is not int or not 1 <= cfg["r"] <= 256
            or type(meta.get("rank")) is not int or cfg["r"] != meta["rank"]
            or type(cfg.get("lora_alpha")) not in (int, float) or cfg["lora_alpha"] != meta.get("alpha")
            or type(meta.get("alpha")) not in (int, float) or not 0 < meta["alpha"] <= 4096
            or not isinstance(cfg.get("target_modules"), list) or not cfg["target_modules"]
            or not all(k in official["modules"] for k in cfg["target_modules"])
            or not isinstance(meta.get("modules"), list)
            or not all(k in official["modules"] for k in meta["modules"])
            or sorted(cfg["target_modules"]) != sorted(set(meta["modules"]))
            or cfg.get("bias", "none") != "none"
            or any(cfg.get(k) for k in ("auto_mapping", "modules_to_save", "use_dora", "rank_pattern",
                                         "alpha_pattern", "layer_replication", "megatron_config"))):
        raise ValueError("模型基座、Tokenizer、480 PPQ 或 LoRA 配置不匹配。")
    file = folder / WEIGHT
    if (not re.fullmatch("[0-9a-f]{64}", expected)
            or read(folder / "verified.json").get("sha256") != expected or digest(file) != expected):
        raise ValueError("LoRA 权重 SHA-256 校验失败。")
    with file.open("rb") as stream:
        size = int.from_bytes(stream.read(8), "little")
        if not 0 < size <= 8 * 1024 * 1024:
            raise ValueError("LoRA 权重不完整或仍是 Git LFS 指针。")
        header = json.loads(stream.read(size))
    if not isinstance(header, dict):
        raise ValueError("Safetensors 文件头错误。")
    header.pop("__metadata__", None)
    shapes = {}
    for layer in range(28):
        for module in cfg["target_modules"]:
            group = "self_attn" if module in ("q_proj", "k_proj", "v_proj", "o_proj") else "mlp"
            key = f"base_model.model.model.layers.{layer}.{group}.{module}.lora_"
            shapes[key+"A.weight"] = [cfg["r"], 18944 if module == "down_proj" else 3584]
            shapes[key+"B.weight"] = [dict(k_proj=512, v_proj=512, up_proj=18944,
                                           gate_proj=18944).get(module, 3584), cfg["r"]]
    if set(header) != set(shapes):
        raise ValueError("LoRA 投影层缺失或多余。")
    if any(not isinstance(v, dict) or not isinstance(v.get("data_offsets"), list)
           or len(v["data_offsets"]) != 2 or not all(type(i) is int for i in v["data_offsets"])
           or not isinstance(v.get("dtype"), str) or not isinstance(v.get("shape"), list)
           or not all(type(i) is int for i in v["shape"]) for v in header.values()):
        raise ValueError("LoRA 张量信息不完整。")
    offset = 0
    for key in sorted(header, key=lambda k: header[k]["data_offsets"][0]):
        tensor = header[key]
        rows, cols = shapes[key]
        width = {"F32": 4, "F16": 2, "BF16": 2}.get(tensor["dtype"])
        end = offset + rows * cols * (width or 0)
        if not width or tensor["shape"] != [rows, cols] or tensor["data_offsets"] != [offset, end]:
            raise ValueError("LoRA 张量形状或偏移错误。")
        offset = end
    if file.stat().st_size != size + 8 + offset:
        raise ValueError("LoRA 文件长度不匹配。")


def register(name, source, expected):
    if not re.fullmatch(NAME, name) or name in ("v2", "v3"):
        raise ValueError("名称应以英文小写字母开头，使用小写字母、数字、下划线或短横线，最长 32 位。")
    REGISTRY.mkdir(parents=True, exist_ok=True)
    dest = REGISTRY / name
    if dest.exists():
        raise ValueError("此名称已注册，请为新版本选择独立名称。")
    with TemporaryDirectory(dir=REGISTRY, prefix=".install-") as tmp:
        folder = Path(tmp) / name
        folder.mkdir()
        for file in FILES:
            shutil.copyfile(source / file, folder / file)
        validate(folder, expected)
        pins = {file: digest(folder / file) for file in FILES}
        (folder / "pins.json").write_text(json.dumps(pins), encoding="utf-8")
        folder.rename(dest)
    return identity(name)


def identity(name):
    if not re.fullmatch(NAME, name) or name in ("v2", "v3"):
        raise ValueError("本地权重名称无效。")
    value = read(REGISTRY / name / "pins.json").get(WEIGHT)
    model = f"concorde-midi-v3/{name}@{value}"
    if not MODEL.fullmatch(model):
        raise ValueError("本地权重登记信息无效。")
    return model


def names():
    return sorted(p.name for p in REGISTRY.glob("*") if re.fullmatch(NAME, p.name)
                  and p.name not in ("v2", "v3")
                  and (p / "pins.json").is_file())


def resolve(model):
    match = MODEL.fullmatch(model)
    if not match or identity(match[1]) != model:
        raise ValueError("本地权重标识已变更。")
    folder = REGISTRY / match[1]
    pins = read(folder / "pins.json")
    if any(digest(folder / k) != pins.get(k) for k in FILES if k != WEIGHT):
        raise ValueError("LoRA 注册配置已改变。")
    validate(folder, match[2])
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        print(register(args.name, args.folder, args.sha256.lower()))
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        parser.error(str(exc))
