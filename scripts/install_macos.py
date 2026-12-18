"""Build a local app with the current Python framework, and replace only our own bundle."""

import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import sysconfig
import tempfile

ROOT = Path(__file__).resolve().parents[1]
APP_ID = "org.sakuraentropia.concorde"
APP = Path("/Applications/Concorde.app")
BINARY = Path("Contents/MacOS/Concorde")


def check(*cmd):
    subprocess.run(cmd, check=True)


def verify(app):
    check("/usr/bin/codesign", "--verify", "--strict", app)
    check(app / BINARY, "--self-test")


def build(app):
    node = shutil.which("node")
    if not node:
        raise SystemExit("Install Node.js 24 first")
    lib = (
        Path(sysconfig.get_config_var("LIBDIR"))
        / f"libpython{sysconfig.get_python_version()}.dylib"
    )
    if not lib.is_file():
        raise SystemExit("Use a macOS Python framework with Tk and libpython")
    contents = app / "Contents"
    resources = contents / "Resources"
    runtime = resources / "Concorde"
    dest = runtime / "apps/desktop"
    (dest / "assets").mkdir(parents=True)
    (app / BINARY).parent.mkdir()
    version = json.loads((ROOT / "package.json").read_text())["version"]
    info = dict(
        CFBundleName="Concorde",
        CFBundleDisplayName="Concorde",
        CFBundleIdentifier=APP_ID,
        CFBundlePackageType="APPL",
        CFBundleExecutable="Concorde",
        CFBundleIconFile="Concorde.icns",
        CFBundleShortVersionString=version,
        CFBundleVersion=version,
        NSHighResolutionCapable=True,
        ConcordePython=sys.executable,
        ConcordeNodeDir=str(Path(node).absolute().parent),
    )
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    source = ROOT / "apps/desktop"
    for p in source.glob("*.py"):
        if not p.name.startswith("test_") and not p.name.startswith("gui_"):
            shutil.copyfile(p, dest / p.name)
    shutil.copyfile(source / "score_loop.mjs", dest / "score_loop.mjs")
    for name in ("Concorde.icns", "concorde.png"):
        shutil.copyfile(source / "assets" / name, dest / "assets" / name)
    shutil.copyfile(source / "assets/Concorde.icns", resources / "Concorde.icns")
    shutil.copyfile(ROOT / "scripts/start.py", resources / "start.py")
    compiler = runtime / "compiler"
    (compiler / "examples").mkdir(parents=True)
    for p in (ROOT / "compiler").rglob("*.mjs"):
        if p.name.endswith(".test.mjs"):
            continue
        f = compiler / p.relative_to(ROOT / "compiler")
        f.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, f)
    shutil.copyfile(
        ROOT / "compiler/examples/peak.json", compiler / "examples/peak.json"
    )
    orchestra = ROOT / "plugins/Orchestra"
    bank = orchestra / "bin/darwin/Concorde Orchestra.vst3"
    if not (bank / "Contents/Resources/TimGM6mb.sf2").is_file():
        raise SystemExit("Build Concorde Orchestra before installing")
    check("/usr/bin/codesign", "--verify", "--strict", bank)
    shutil.copytree(bank, runtime / "plugins/Orchestra/bin/darwin" / bank.name)
    for name in (
        "TimGM6mb.NOTICE",
        "LICENSE-AGPL.md",
        "GPL-2.0.txt",
        "tsf.h",
        "Orchestra.cpp",
        "CMakeLists.txt",
    ):
        shutil.copyfile(orchestra / name, runtime / "plugins/Orchestra" / name)
    host = ROOT / ".concorde-local/host"
    if host.is_dir():
        shutil.copytree(
            host,
            runtime / ".concorde-local/host",
            ignore=shutil.ignore_patterns("bin", "__pycache__", "*.pyc", ".DS_Store"),
        )
    check(
        "/usr/bin/clang",
        "-I",
        sysconfig.get_path("include"),
        ROOT / "scripts/launcher.m",
        "-framework",
        "Foundation",
        lib,
        "-o",
        app / BINARY,
    )
    check("/usr/bin/codesign", "--force", "--sign", "-", app)
    verify(app)


def install(target):
    if target.is_symlink():
        raise SystemExit("Refusing to replace a symbolic link")
    if target.exists():
        info = plistlib.loads((target / "Contents/Info.plist").read_bytes())
        if info.get("CFBundleIdentifier") != APP_ID:
            raise SystemExit("The existing application has a different identifier")
        if (
            subprocess.run(
                ["/usr/bin/pgrep", "-f", f"^{target / BINARY}($| )"],
                capture_output=True,
            ).returncode
            == 0
        ):
            raise SystemExit("Save your work and quit Concorde before updating.")
    with tempfile.TemporaryDirectory(prefix=".concorde-", dir=target.parent) as folder:
        staged = Path(folder) / "Concorde.app"
        backup = Path(folder) / "previous.app"
        build(staged)
        if target.exists():
            target.rename(backup)
        try:
            staged.rename(target)
            verify(target)
        except BaseException:
            if target.exists():
                target.rename(staged)
            if backup.exists():
                backup.rename(target)
            raise
    print("Installed", target)


if __name__ == "__main__":
    if sys.platform != "darwin":
        raise SystemExit("macOS only")
    install(APP)
