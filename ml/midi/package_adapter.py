"""Copy only the PEFT adapter, its public configuration, hashes and run summary."""
import argparse
from pathlib import Path
import hashlib
import json
import shutil

from safetensors import safe_open
import torch


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def package(src,dst):
    config = read(src.parent/"config.json")
    meta = read(src/"verified.json")
    adapter = read(src/"adapter_config.json")
    weights = src/"adapter_model.safetensors"
    if digest(weights)!=meta["sha256"] or int(src.name.split("-")[1])!=meta["step"]:
        raise ValueError("Invalid checkpoint")
    if adapter["peft_type"]!="LORA" or sorted(adapter["target_modules"])!=sorted(config["modules"]):
        raise ValueError("Unexpected adapter")
    numel = 0
    torch.set_num_threads(2)
    with safe_open(weights,framework="pt",device="cpu") as f:
        for key in f.keys():
            if not key.endswith((".lora_A.weight",".lora_B.weight")):
                raise ValueError("Unexpected tensor "+key)
            x = f.get_tensor(key)
            if not torch.isfinite(x).all() or x.dtype!=torch.float32:
                raise ValueError("Invalid weights")
            numel += x.numel()
    if numel!=config["trainable"]:
        raise ValueError("Parameter count")
    dst.mkdir(exist_ok=True,parents=True)
    target = dst/weights.name
    if target.exists() and digest(target)!=meta["sha256"]:
        raise FileExistsError("Use a new directory, or archive the previous release first")
    if not target.exists():
        shutil.copyfile(weights,target)
    if digest(target)!=meta["sha256"]:
        raise IOError("copy failed")
    adapter["base_model_name_or_path"] = config["base"]
    adapter["target_modules"].sort()
    save(dst/"adapter_config.json",adapter)
    save(dst/"training.json",config)
    save(dst/"verified.json",meta)
    print(f'Verified {numel:,} parameters, SHA-256 {meta["sha256"]}')


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    package(args.checkpoint,args.out)
