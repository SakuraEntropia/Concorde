"""Entry point inside the local Mac bundle. Plugin workers need the real Python executable."""

from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parent / "Concorde"
desktop = root / "apps" / "desktop"
sys.path.insert(0, str(desktop))
_, sys.executable, mode = sys.argv
sys.argv = [str(desktop / "main.py")]

if mode == "--self-test":
    from main import demo
    from session import review
    import subprocess

    verdict = review(demo(), True)["verdict"]
    if verdict not in ("pass", "advisory"):
        raise SystemExit(verdict)
    host = root / ".concorde-local" / "host"
    if host.is_dir():
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                "import sys; sys.path.insert(0,sys.argv[1]); import numpy,pedalboard; print('Plugin host OK')",
                str(host),
            ],
            check=True,
        )
    print("Compiler OK", verdict)
elif mode == "--ui-test":
    from main import Desk, tk, onboarding

    window = tk.Tk()
    desk = Desk(window)
    window.update()
    guide = onboarding.show(desk)
    window.update()
    if not guide.winfo_viewable() or not desk.auto_open:
        raise SystemExit("Missing guide or timeline")
    print(window.title(), guide.title())
    window.destroy()
else:
    if mode == "--connect":
        sys.argv.append(mode)
    runpy.run_path(sys.argv[0], run_name="__main__")
