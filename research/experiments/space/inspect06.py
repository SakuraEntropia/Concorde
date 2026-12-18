"""Read the event data of the eight default materials. No model or audio backend."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "apps" / "desktop"))
from arrangement import material, project
from orchestration import facts
from part_writing import features
from song_form import GENRES

print("genre bars sections held_across_beat six_tracks_beats ornaments")
for genre in GENRES[1:]:
    doc = material(project(), genre, genre=genre)
    view = features(doc)
    counts = facts(doc)["voicesPerBeat"]
    print(
        genre,
        doc["lengthQN"] // 4,
        len(doc["sections"]),
        sum(len(v["syncopations"]) for v in view.values()),
        counts.count(6),
        len(view["pluck"]["ornaments"]),
    )
