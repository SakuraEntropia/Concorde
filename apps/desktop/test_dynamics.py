import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from statistics import mean

from arrangement import material, project, arrange, STYLES
from automation import pencil, read
from dynamics import DEFAULT, sample
from session import ROLES
from performance import played, pedal_events
from plugin_worker import messages
from test_arrangement import snapshot
import projects
import audio


def shaped(line, **params):
    d = project()
    d["shape"] = dict(
        DEFAULT,
        curve=[sample(line, k / 64) for k in range(65)] if line else [],
        **params,
    )
    return d


class Expression(unittest.TestCase):
    def test_distinct_families(self):
        lines = [material(project(), style)["upper"] for style in STYLES]
        for field in (
            len,
            lambda notes: tuple((t, d) for _, t, d, *_ in notes),
            lambda notes: max(notes, key=lambda n: n[3])[1],
            lambda notes: tuple(n[3] for n in notes[-3:]),
        ):
            self.assertEqual(len(set(map(field, lines))), 4)
        for g in STYLES:
            variants = [material(shaped([], take=k), g)["upper"] for k in range(5)]
            self.assertGreaterEqual(len({tuple(n[1] for n in m) for m in variants}), 4)
            self.assertEqual(variants[2], material(shaped([], take=2), g)["upper"])

    def test_drawn_climax_changes_score_and_texture(self):
        for g in STYLES:
            early, late = [
                material(shaped(curve), g)
                for curve in ([10, 100, 20, 10], [10, 20, 100, 10])
            ]
            for score, a, b in ((early, 20, 40), (late, 40, 20)):
                line = score["upper"]
                self.assertLess(abs(max(line, key=lambda n: n[3])[1] - a), 5)

                def window(t):
                    return [n for n in line if t <= n[1] < t + 4]

                self.assertGreater(
                    mean(n[4] for n in window(a)), mean(n[4] for n in window(b))
                )
            self.assertNotEqual(early["drums"], late["drums"])
            self.assertNotEqual(
                [n[1] for n in early["upper"]], [n[1] for n in late["upper"]]
            )

    def test_multi_input_and_valid_triplet_grid(self):
        text = "配乐 17小节，弱起，三连音，切分，休止，转调，副属和弦，借用和弦，连奏，踏板，律动偏移 33"
        src = shaped([80, 33, 90, 20])
        d = arrange(src, text, "lower", (0, 64), True, 0)[0]
        self.assertEqual(d["lengthQN"], 68)
        self.assertEqual(d["upper"][0][1], 0.5)
        self.assertEqual([n[2] for n in d["upper"][:3]], [1 / 3] * 3)
        self.assertEqual(d["performance"]["timing"], 33)
        self.assertTrue({"E:7", "D:7", "F:min"} <= set(d["harmony"]))
        self.assertTrue(d["keyAreas"])
        self.assertTrue(
            any(n[1] % 1 and n[1] + n[2] > int(n[1]) + 1 for n in d["upper"])
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.concorde"
            projects.save(p, snapshot(d))
            self.assertEqual(projects.read(p)["score"], d)
            audio.midi(p, d, 100)
            self.assertIn(bytes((176, 64, 100)), p.read_bytes())
            self.assertIn(bytes((176, 64, 0)), p.read_bytes())
        malformed = deepcopy(d)
        malformed["shape"]["curve"][4] = 101
        with self.assertRaises(ValueError):
            projects.validate(snapshot(malformed))

    def test_edit_scope_and_small_sizes(self):
        for g in STYLES:
            for bars in (4, 7, 29, 64):
                d = material(shaped([10, 90, 20]), g + str(bars) + "小节，三连音")
                self.assertEqual(d["lengthQN"], 4 * bars)
                projects.validate(snapshot(d))
        src = material(shaped([15, 80, 10]), "流行 三连音")
        before = deepcopy(src)
        changed = arrange(src, "生成电子编配", "drums", (28, 40), True, 100)[0]
        self.assertEqual(src, before)
        self.assertEqual([k for k in src if src[k] != changed[k]], ["drums"])
        self.assertEqual(
            [n for n in src["drums"] if not 28 <= n[1] < 40],
            [n for n in changed["drums"] if not 28 <= n[1] < 40],
        )

    def test_gestures(self):
        long = material(project(), "配乐 动机扩展")
        short = material(project(), "配乐 动机缩减")
        self.assertGreater(len(short["upper"]), len(long["upper"]) * 2)
        low = material(project(), "抒情 低密度 持续低音")
        high = material(project(), "抒情 高密度")
        self.assertLess(len(low["upper"]), len(high["upper"]))
        self.assertEqual(set(n[3] for n in low["bass"]), {36})
        a = material(project(), "抒情 动机分裂")
        b = material(project(), "抒情 动机倒影")
        self.assertNotEqual(a["upper"], b["upper"])

    def test_stroke_in_both_directions_and_performance(self):
        line = pencil([], (1, 100), (0, 0))
        self.assertEqual(read(line, 0.5), 50)
        line = pencil(line, (15 / 64, 44), (15 / 64, 83))
        self.assertEqual(read(line, 15 / 64), 83)
        d = material(project(), "配乐 8小节 弱起 踏板 律动偏移 连奏")
        old = deepcopy(d)
        n = played(d, "upper")
        self.assertGreater(n[0][1], d["upper"][0][1])
        self.assertTrue(any(a[1] + a[2] > b[1] + 1e-5 for a, b in zip(n, n[1:])))
        self.assertTrue(
            any(m[0] == 176 for m, t in messages(n, 120, pedal_events(d, "upper")))
        )
        self.assertEqual(old, d)
        self.assertTrue(
            all(
                0 <= a[1] < a[1] + a[2] <= d["lengthQN"] + 1e-8
                for r in ROLES
                for a in played(d, r, True)
            )
        )
