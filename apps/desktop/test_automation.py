from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import audio
import automation as auto
import projects
from arrangement import demo, material, arrange
from dynamics import DEFAULT
from performance import played
from test_arrangement import snapshot


def curve(*values):
    return dict(
        enabled=True, points=[[i / (len(values) - 1), v] for i, v in enumerate(values)]
    )


class AutomationTests(unittest.TestCase):
    def test_round_trip_and_legacy(self):
        d = demo()
        d["shape"] = dict(DEFAULT, curve=list(range(65)))
        legacy = auto.lane(d, "tension")
        self.assertEqual(auto.read(legacy["points"], 0.5), 32)
        updated = auto.save_lane(d, "tension", legacy)
        self.assertFalse(updated["shape"]["curve"])
        self.assertEqual(len(d["shape"]["curve"]), 65)
        updated = auto.save_lane(updated, "motif", curve(2, 57, 100))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.concorde"
            projects.save(p, snapshot(updated))
            self.assertEqual(projects.read(p)["score"], updated)
        for points in (
            [[0, 0], [0, 11], [1, 33]],
            [[0, 50], [1, 101]],
            [[0, False], [1, 0]],
            [[0.1, 8], [1, 0]],
            [[0, 1], [float("nan"), 2], [1, 2]],
        ):
            updated["automation"]["motif"]["points"] = points
            with self.assertRaises(ValueError):
                projects.validate(snapshot(updated))

    def test_locks_bypass_and_export(self):
        d = demo()
        d["automation"] = dict(tension=curve(0, 0), motif=curve(100, 100))
        original = deepcopy(d)
        note = d["upper"][0]
        actual = played(d, "upper")[0]
        self.assertEqual(actual[3:5], [min(84, note[3] + 12), max(1, note[4] - 28)])
        self.assertEqual(played(d, "lower")[0][3], d["lower"][0][3])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.mid"
            audio.midi(p, d, 100)
            self.assertIn(bytes([144, *actual[3:5]]), p.read_bytes())
        self.assertEqual(d, original)
        d["locks"] = [dict(id=note[0], field="pitch", value=note[3])]
        self.assertEqual(played(d, "upper")[0][3:5], [note[3], actual[4]])
        d["locks"].append(dict(id=note[0], field="velocity", value=note[4]))
        self.assertEqual(played(d, "upper")[0][3:5], note[3:5])
        for lane in d["automation"].values():
            lane["enabled"] = False
        dry = deepcopy(d)
        del dry["automation"]
        self.assertEqual(played(d, "upper"), played(dry, "upper"))

    def test_regeneration_and_resize(self):
        d = auto.save_lane(demo(), "motif", curve(50, 75, 50))
        early = auto.save_lane(d, "tension", curve(10, 100, 20, 10))
        late = auto.save_lane(d, "tension", curve(10, 20, 100, 10))
        a, b = [material(doc, "配乐") for doc in (early, late)]
        self.assertLess(
            max(a["upper"], key=lambda n: n[3])[1],
            max(b["upper"], key=lambda n: n[3])[1],
        )
        self.assertNotEqual(a["drums"], b["drums"])
        resized = arrange(early, "配乐 17小节", "upper", (0, 16), True, 0)[0]
        self.assertEqual(resized["lengthQN"], 68)
        self.assertEqual(resized["automation"], early["automation"])
        partial = arrange(resized, "电子", "drums", (0, 16), True, 100)[0]
        self.assertEqual(partial["automation"], early["automation"])
        self.assertEqual(partial["upper"], resized["upper"])
