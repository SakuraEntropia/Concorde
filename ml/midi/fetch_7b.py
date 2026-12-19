"""Download verified Qwen2.5-7B-Instruct shards for the local MIDI worker."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / ".concorde-local/Qwen2.5-7B-Instruct"
FILES = json.loads(Path(__file__).with_name("qwen7b.json").read_text(encoding="utf8"))
URL = "https://www.modelscope.cn/models/Qwen/Qwen2.5-7B-Instruct/resolve/master/"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(name, verify):
    path = BASE / name
    size, checksum = FILES[name]
    if not verify and not path.exists():
        tmp = path.with_suffix(path.suffix + ".part")
        if tmp.is_symlink():
            raise ValueError("Unexpected symlink")
        if not tmp.exists() or tmp.stat().st_size != size:
            subprocess.run([shutil.which("curl") or "curl", "-fsSL", "--retry", "4",
                            "--connect-timeout", "20", "--speed-limit", "512", "--speed-time", "90",
                            "--proto", "=https", "-C", "-", "-o", str(tmp), URL + name], check=True)
        if tmp.stat().st_size != size or sha(tmp) != checksum:
            raise ValueError("Invalid download: " + str(tmp))
        tmp.rename(path)
    elif path.is_symlink() or path.stat().st_size != size or sha(path) != checksum:
        raise ValueError("Invalid file: " + str(path))
    print("Verified", name, flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if not args.verify:
        BASE.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        tasks = [pool.submit(fetch, name, args.verify)
                 for name in sorted(FILES, key=lambda k: -FILES[k][0])]
        for task in concurrent.futures.as_completed(tasks):
            task.result()


if __name__ == "__main__":
    main()
