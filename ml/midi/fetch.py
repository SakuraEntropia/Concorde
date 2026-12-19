"""Fetch the pinned Concorde MIDI training inputs. Run at repository root.

    python ml/midi/fetch.py
    python ml/midi/fetch.py --verify
    python ml/midi/fetch.py --verify --only model

Python 3.11+ and Git with sparse checkout. urllib and Git use their ordinary
HTTPS_PROXY/NO_PROXY settings. --verify never downloads or modifies files.
ComMU by POZAlabs is CC BY-NC-SA 4.0, for noncommercial use only.
Music by Tanner Helland, CC BY 4.0, https://github.com/tannerhelland/free-music
"""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.request import urlopen


V1 = Path("datasets/symbolic-music-dataset-v1")
EXTRA = Path("../extra")
MODEL = Path(".concorde-local/Qwen2.5-1.5B-Instruct")
BASE_URL = "https://www.modelscope.cn/models/Qwen/Qwen2.5-1.5B-Instruct/resolve/master/"
COMMU_URL = "https://pozalabs.github.io/ComMU/assets/ComMU.tar"
TANNER_URL = "https://github.com/tannerhelland/free-music.git"
TANNER_REV = "f6bfe16f49feab2181075ab86b13b24740592aa6"
TANNER_DIGEST = "f80f807acba0897541d863f7746d3d3e931f3bc811f8578b610c26de6ed0fb73"

# SHA-256 of the four shipped archives, matching the dataset README.
ARCHIVES = {
    "01-core.zip": (8200058, "84ad9e23a0b24097a3c0cdf6b1ef3ac1c1c1c5def304ca0da10f452c0ebd8f38"),
    "02-train.zip": (12411220, "ccb87dba75776dc1ac77c9c37f2f841dabf96b0a8aa55be05cbc5bce6844be33"),
    "03-songs.zip": (14288633, "59dd11676638dff723092122ac5deaf2068a0786a33f10e9caafbc388bd74e8a"),
    "04-pop909.zip": (21728673, "df105b7488d67da64075bcb158f69471bd359e15c9e17fe4392463400083b890"),
}

# ModelScope per-file SHA-256 pins for Qwen2.5-1.5B-Instruct.
# Reject changes on master, including tokenizer or metadata changes.
QWEN = {
    "configuration.json": (2, "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"),
    "generation_config.json": (242, "e558847a8b4402616f1273797b015104dc266fe4b520056fca88823ba8f8ebe6"),
    "config.json": (660, "98d2ff8cc47488d08a2b0b3acf4eb99ef210779b42bd48605f6b8e36acdbf670"),
    "README.md": (4917, "2e1bcd8bd964728a820be709fa0f7b9dd54817a94fd2254c535df70c5e67fada"),
    "tokenizer_config.json": (7305, "5b5d4f65d0acd3b2d56a35b56d374a36cbc1c8fa5cf3b3febbbfabf22f359583"),
    "LICENSE": (11343, "832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e"),
    "merges.txt": (1671839, "599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3"),
    "vocab.json": (2776833, "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910"),
    "tokenizer.json": (7031645, "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539"),
    "model.safetensors": (3087467144, "dd924a11b4c220f385b51ffa522daea7c9f3d850e31b162bb5661df483c6d3ee"),
}


def check_file(path, size, expected):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"missing or unsafe file: {path}")
    if path.stat().st_size != size:
        raise ValueError(f"size mismatch: {path} (expected {size} bytes)")
    with path.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch: {path} (got {actual})")


def ensure_file(path, size, expected, url=None, verify=False):
    if verify or not url or path.exists() or path.is_symlink():
        check_file(path, size, expected)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {path} ({size:,} bytes)", flush=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as stage:
            tmp = Path(stage) / path.name
            with urlopen(url, timeout=120) as src, tmp.open("xb") as dest:
                while chunk := src.read(4 * 1024 * 1024):
                    if dest.tell() + len(chunk) > size:
                        raise ValueError(f"oversize download: {path}")
                    dest.write(chunk)
            check_file(tmp, size, expected)
            # Never replace an existing download, including after a race.
            if os.name == "nt":
                tmp.rename(path)
            else:
                os.link(tmp, path)
    print(f"OK  {path}")


def check_tanner(root):
    # The content digest also works on exported copies without .git metadata.
    if root.is_symlink() or (root / "midi").is_symlink():
        raise ValueError(f"unexpected link: {root}")
    if (root / ".git").exists():
        rev = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"], text=True
        ).strip()
        if rev != TANNER_REV:
            raise ValueError(f"unexpected Tanner commit: {rev}")
    files = [root / "LICENSE.md", root / "README.md", *(root / "midi").rglob("*.mid")]
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing or unsafe file: {path}")
        blob = path.read_bytes()
        if path.suffix == ".md":  # Git for Windows may check text out as CRLF.
            blob = blob.replace(b"\r\n", b"\n")
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + hashlib.sha256(blob).digest())
    if digest.hexdigest() != TANNER_DIGEST:
        raise ValueError(f"Tanner MIDI or attribution files differ from {TANNER_REV}: {root}")


def ensure_tanner(verify):
    root = EXTRA / "tanner"
    if verify or root.exists() or root.is_symlink():
        check_tanner(root)
    else:
        EXTRA.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=EXTRA) as stage:
            tmp = Path(stage) / "tanner"
            # Fetch the exact commit, omitting audio blobs. Cone mode includes
            # README.md and LICENSE.md at the root alongside the MIDI directory.
            subprocess.run(["git", "init", "--quiet", str(tmp)], check=True)
            for args in (["remote", "add", "origin", TANNER_URL],
                         ["sparse-checkout", "set", "--cone", "midi"],
                         ["fetch", "--depth=1", "--filter=blob:none", "--no-tags", "origin", TANNER_REV],
                         ["checkout", "--detach", "FETCH_HEAD"]):
                subprocess.run(["git", "-C", str(tmp), *args], check=True)
            check_tanner(tmp)
            if root.exists() or root.is_symlink():
                raise FileExistsError(root)
            tmp.rename(root)
    print(f"OK  {root} (47 MIDI files, README and license)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verify", action="store_true", help="offline verification only")
    parser.add_argument("--only", choices=("v1", "commu", "tanner", "model", "game"), help="limit to one source")
    args = parser.parse_args()
    if not Path("ml/midi/fetch.py").is_file():
        parser.error("run from the Concorde repository root")
    if args.only in (None, "v1"):
        for name, spec in ARCHIVES.items():
            ensure_file(V1 / name, *spec)
    if args.only in (None, "commu"):
        print("ComMU: CC BY-NC-SA 4.0, noncommercial use only.")
        ensure_file(EXTRA / "ComMU.tar", 18597888,
                    "9e6d5675402e401cb6c0413e232f55f04e1bf3d6ef53a218b3f8acb99c210f56",
                    COMMU_URL, args.verify)
    if args.only in (None, "tanner"):
        ensure_tanner(args.verify)
    if args.only in (None, "game"):
        from game import ROOT, REV, verify
        if not args.verify and not ROOT.exists():
            EXTRA.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=EXTRA) as stage:
                tmp = Path(stage)/"freedoom"
                subprocess.run(["git","clone","--depth","1","--branch","v0.13.0",
                                "--sparse","--filter=blob:none","https://github.com/freedoom/freedoom.git",
                                str(tmp)],check=True)
                subprocess.run(["git","-C",str(tmp),"sparse-checkout","set","musics"],check=True)
                verify(tmp)
                tmp.rename(ROOT)
        verify()
        print("OK  Freedoom "+REV)
    if args.only in (None, "model"):
        for name, spec in QWEN.items():
            ensure_file(MODEL / name, *spec, BASE_URL + name, args.verify)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Cannot prepare inputs: {exc}") from exc
