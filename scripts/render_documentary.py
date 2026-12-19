"""Render a six-lane project to stereo PCM using only procedural instruments.

Run from the repository with Python and NumPy. The optional --mp3 flag also
requires lameenc. No network, sample files, plugins or model are used.
"""
import argparse
import sys
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1] / "apps" / "desktop"
sys.path.insert(0, str(DESKTOP))
import documentary_audio
import projects


def render(path, output, mp3=False):
    data = projects.read(path)
    documentary_audio.render_score(
        output, data["score"], data["bpm"], data["mute"], mp3=mp3
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, nargs="?",
                        default=DESKTOP / "assets" / "Tide-Line.concorde")
    parser.add_argument("--output", type=Path, default=Path("Tide-Line-Acoustic.wav"))
    parser.add_argument(
        "--mp3",
        action="store_true",
        help="Also write a 192 kbps MP3 using lameenc")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".wav":
        parser.error("--output must end in .wav")
    render(args.project, args.output, args.mp3)
