"""Explicit setup only. The desktop never installs packages or downloads a base."""
import argparse
from pathlib import Path
import os
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / ".concorde-local/midi-env"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--version", choices=("v2", "v3"), default="v3")
    p.add_argument("--cpu", action="store_true", help="Install CPU-only PyTorch")
    p.add_argument("--verify", action="store_true", help="Check existing files without downloading")
    args = p.parse_args()
    if sys.version_info[:2] != (3, 11):
        p.error("Use CPython 3.11")
    os.chdir(ROOT)
    model = ROOT / "ml/models" / ("concorde-midi-" + args.version)
    adapter = model / "adapter_model.safetensors"
    if args.version == "v3" and not args.verify and (not adapter.is_file() or adapter.stat().st_size < 1024):
        subprocess.run(["git", "lfs", "pull", "--include=" + adapter.relative_to(ROOT).as_posix()], check=True)
    py = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not args.verify:
        if not py.is_file():
            venv.create(ENV, with_pip=True)
        index = []
        if sys.platform in ("win32", "linux"):
            build = "cpu" if args.cpu else "cu124"
            index = ["--index-url", "https://download.pytorch.org/whl/" + build]
        subprocess.run([py, "-m", "pip", "install", "torch==2.5.1", *index], check=True)
        subprocess.run([py, "-m", "pip", "install", "-r", "ml/midi/requirements.txt"], check=True)
    cmd = ["ml/midi/fetch_7b.py"] if args.version == "v3" else ["ml/midi/fetch.py", "--only", "model"]
    subprocess.run([sys.executable, *cmd, *(["--verify"] if args.verify else [])], check=True)
    import hashlib
    import json
    with adapter.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != json.loads(
                (model / "verified.json").read_text(encoding="utf8"))["sha256"]:
            raise ValueError("Invalid local adapter")
    print("Verified", model.name)


if __name__ == "__main__":
    main()
