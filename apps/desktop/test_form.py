import unittest
import tempfile
from pathlib import Path
from copy import deepcopy

from arrangement import material, project
from orchestration import facts, regions
from phrase_plan import inspect, signature
from part_writing import features
from song_form import FREE, GENRES, ideas_for
from session import RequestIssue, score_packet, ROLES
from test_arrangement import snapshot
import projects
import audio


class FormTests(unittest.TestCase):
    def test_style_is_heard_in_the_score(self):
        d = material(project(), "古典奏鸣")
        sections = d["sections"]
        self.assertEqual(d["lengthQN"], 80)
        self.assertIn("D:7", d["harmony"][4:8])
        self.assertEqual(d["harmony"][7], "G:maj")
        self.assertEqual(d["harmony"][17], "C:maj")
        self.assertEqual(sections[0]["theme"], sections[3]["theme"])
        checks = inspect(d)
        self.assertTrue(all(q["cadenceMet"] is not False for q in checks))
        self.assertTrue(
            next(q["headRetained"] for q in checks if q["action"] == "tonic_return")
        )
        self.assertGreater(
            len(material(project(), "摇滚")["drums"]), len(d["drums"]) * 4
        )
        modern = material(project(), "现代极简")
        self.assertTrue(any(q["action"] == "phase" for q in inspect(modern)))
        self.assertNotEqual(modern["lengthQN"], material(project(), "现代")["lengthQN"])

    def test_recall_is_checked_from_events(self):
        d = material(project(), "摇滚独奏")
        hooks = [s for s in d["sections"] if s["role"] == "hook"]
        a, b = [s["startQN"] for s in hooks]
        self.assertEqual(
            signature(d["upper"], a, a + 16), signature(d["upper"], b, b + 16)
        )
        next(n for n in d["upper"] if n[1] == b)[3] += 1
        self.assertFalse(
            next(q["headRetained"] for q in inspect(d) if q["startQN"] == b)
        )
        self.assertIn("phraseRelations", score_packet(d, True)["theory"])

    def test_user_cues_markers_and_bounds(self):
        d = material(project(), "雾港3小节 → 追逐5小节 → 黎明2小节", genre=FREE)
        self.assertEqual(d["genre"], FREE)
        self.assertEqual([s["startQN"] for s in d["sections"]], [0, 12, 32])
        self.assertEqual(d["lengthQN"], 40)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cues.concorde"
            projects.save(path, snapshot(d))
            self.assertEqual(projects.read(path)["score"], d)
            path = path.with_suffix(".mid")
            audio.midi(path, d, 100)
            self.assertIn("黎明".encode(), path.read_bytes())
        invalid = deepcopy(d)
        invalid["sections"][0]["endQN"] = 16
        with self.assertRaises(ValueError):
            projects.validate(snapshot(invalid))
        with self.assertRaises(RequestIssue):
            material(project(), "开场60小节→副歌8小节")

    def test_entrances_rests_and_instructions(self):
        d = material(project(), "摇滚，鼓只在副歌出现，结尾只留钢琴")
        hooks = [s for s in d["sections"] if s["role"] == "hook"]
        self.assertTrue(d["drums"])
        self.assertTrue(
            all(
                any(s["startQN"] <= n[1] < s["endQN"] for s in hooks)
                for n in d["drums"]
            )
        )
        self.assertTrue(
            all(n[1] + n[2] <= d["lengthQN"] - 4 for r in ROLES[1:] for n in d[r])
        )
        d = material(project(), "电影配乐，鼓第5小节进入，鼓第11小节退出")
        self.assertEqual(d["drums"][0][1], 16)
        self.assertLessEqual(d["drums"][-1][1] + d["drums"][-1][2], 40)
        self.assertTrue(any(len(regions(d[r])) > 1 for r in ROLES))
        self.assertGreater(
            max(facts(d)["voicesPerBeat"]), min(facts(d)["voicesPerBeat"])
        )
        self.assertEqual(material(project(), "现代音乐，不要鼓")["drums"], [])

    def test_all_suggestions_are_valid_projects(self):
        for g in GENRES:
            for _, text in ideas_for(g):
                with self.subTest(g=g, text=text):
                    d = material(project(), text, genre=g)
                    projects.validate(snapshot(d))
                    self.assertTrue(all(d[r] for r in ROLES))
                    self.assertGreater(len(set(facts(d)["entrances"].values())), 1)

    def test_syncopation_is_sustained_and_the_riff_recurs(self):
        rock = material(project(), "摇滚")
        f = features(rock)
        for r in ("lower", "bass", "pluck"):
            self.assertEqual(f[r]["largeLeaps"], 0)
        self.assertGreater(len(f["upper"]["syncopations"]), 1)
        for t in f["upper"]["syncopations"]:
            self.assertTrue(
                any(n[1] == t and t + n[2] > int(t) + 1 for n in rock["upper"])
            )
        self.assertFalse(
            features(material(project(), "摇滚，不要切分"))["bass"]["syncopations"]
        )
        self.assertEqual(len(f["pluck"]["ornaments"]), 1)

    def test_one_off_accent_is_not_filled_out(self):
        d = material(project(), "摇滚，吉他只出现一次")
        self.assertEqual(len(d["pluck"]), 1)
        self.assertTrue(d["pluck"][0][0].startswith("ornament-"))
        self.assertEqual(d["pluck"][0][2], 0.5)
        self.assertFalse(
            features(material(project(), "配乐，不要点缀"))["pluck"]["ornaments"]
        )
