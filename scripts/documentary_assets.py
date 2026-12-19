"""Regenerate the score map, cue list and two MIDI files for the documentary."""
from html import escape
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "apps" / "desktop"
sys.path.insert(0, str(DESKTOP))

import audio
import cue_sheet
import projects
from session import ROLES, review


def chart(score, bpm):
    yield '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 490" role="img" aria-labelledby="title desc">'
    yield '<title id="title">潮线 · Tide Line</title><desc id="desc">48 秒六轨配乐。12 秒让出旁白，24 秒主题回归，36 秒开始收束。</desc>'
    yield '<rect width="1200" height="490" fill="#111d24" rx="14"/>'
    yield '<g font-family="Segoe UI, Microsoft YaHei, sans-serif" fill="#f6efe1">'
    yield '<text x="42" y="52" font-size="18" fill="#8dccca" letter-spacing="4">CONCORDE   /   FILM SCORING</text>'
    yield '<text x="42" y="109" font-size="46" font-weight="600">潮线  <tspan font-family="Georgia, serif" font-weight="400" font-style="italic">Tide Line</tspan></text>'
    yield f'<text x="1158" y="101" text-anchor="end" font-size="21" fill="#a7bec0">DOCUMENTARY   /   {bpm} BPM   /   4/4   /   00:48</text>'
    unit = 1000 / score["lengthQN"]
    for i, cue in enumerate(cue_sheet.sections(score)):
        x = 160 + cue.start*unit
        color = ("#223943", "#1c2e37", "#304044", "#23343d")[i]
        yield f'<rect x="{x}" y="148" width="{(cue.end-cue.start)*unit-1}" height="307" fill="{color}"/>'
        yield f'<text x="{x+16}" y="179" font-size="18" fill="#f4d495">{cue_sheet.timestamp(cue.start,bpm)[:5]}   {escape(cue.name)}</text>'
    for i, (role, title, color) in enumerate(zip(ROLES, ("主旋律", "回应", "和声", "低音", "拨弦", "打击"),
                                                  ("#f5cc85","#83d1d1","#a2b2d2","#99c391","#e6a692","#f19d8a"))):
        y = 202 + 42*i
        yield f'<text x="42" y="{y+22}" font-size="16" fill="{color}">0{i+1}　{title}</text>'
        notes = score[role]
        low = min(n[3] for n in notes)
        spread = max(1, max(n[3] for n in notes)-low)
        for _, t, dur, pitch, velocity, _ in notes:
            top = y + 26 - (pitch-low)*24/spread
            yield (f'<rect x="{160+t*unit:.1f}" y="{top:.1f}" width="{max(2,dur*unit-1):.1f}" '
                   f'height="3.5" rx="1.5" fill="{color}" opacity="{min(1,.45+velocity/155):.2f}"/>')
    yield '</g></svg>'


def main():
    project = projects.read(DESKTOP / "assets/Tide-Line.concorde")
    score, bpm = project["score"], project["bpm"]
    if review(score, True)["verdict"] != "pass":
        raise ValueError("Compiler rejected the cue")
    out = ROOT / "docs/examples"
    out.mkdir(parents=True, exist_ok=True)
    audio.midi(out / "Tide-Line.mid", score, bpm)
    audio.midi(out / "Tide-Line-Motif.mid",
               dict(lengthQN=8, upper=[n for n in score["upper"] if n[1]+n[2] <= 8]), bpm)
    cue_sheet.export(out / "Tide-Line.csv", score, bpm)
    (out / "Tide-Line.svg").write_text("\n".join(chart(score, bpm)), encoding="utf8")


if __name__ == "__main__":
    main()
