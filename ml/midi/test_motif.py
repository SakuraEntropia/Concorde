import json
import unittest
from collections import Counter

if __package__:
    from .motif import replay, rows
else:
    from motif import replay, rows


class MotifTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = list(rows())

    def test_coverage_and_seed(self):
        self.assertEqual(self.data, list(rows(seed=42)))
        self.assertNotEqual(self.data[0]["prompt"], next(rows(43))["prompt"])
        self.assertEqual(2520, len(self.data))
        self.assertEqual(len(self.data), len({r["id"] for r in self.data}))
        self.assertEqual(len(self.data), len({r["prompt"] for r in self.data}))
        self.assertEqual({6}, set(Counter(r["family"] for r in self.data).values()))
        for split, expected in (("train", 378), ("validation", 42)):
            tasks = Counter(r["task"] for r in self.data if r["split"] == split)
            self.assertEqual(len(tasks), 6)
            self.assertEqual({expected}, set(tasks.values()))

    def test_family_isolation_and_fixtures(self):
        owner = {}
        splits = {}
        for row in self.data:
            family = row["family"]
            self.assertEqual(row["split"], splits.setdefault(family, row["split"]))
            q = json.loads(row["prompt"])
            material = [q["src"]]
            if "draft" in q:
                material.append(list(q["draft"].values()))
            for notes in material:
                for line in (notes, notes[::-1]):
                    for sign in (-1, 1):
                        shape = tuple(sign*(x-line[0]) for x in line)
                        self.assertEqual(family, owner.setdefault(shape, family))
                        delta = tuple(y-x for x, y in zip(shape, shape[1:]))
                        for held in ((2, -2, 4), (3, -1), (3, -2)):
                            for i in range(len(notes)-len(held)):
                                self.assertNotEqual(held, delta[i:i+len(held)])

    def test_replay_all(self):
        for row in self.data:
            q = json.loads(row["prompt"])
            events = replay(row["prompt"], row["answer"])
            if row["task"] == "motif_conflict":
                self.assertEqual((), events)
                continue
            self.assertEqual(5, len(events))
            t = q["delayQN"]
            for i, (key, start, duration, pitch) in enumerate(events):
                self.assertEqual((t, q["durQN"][i]), (start, duration))
                t += duration
                if q["rule"] == "invert":
                    self.assertEqual(pitch + q["src"][i], q["first"] + q["src"][0])
                else:
                    self.assertEqual(pitch - q["src"][i], q["first"] - q["src"][0])
                if "draft" in q and (q["locked"] or q["check"] != key):
                    self.assertEqual(q["draft"][key], pitch)

    def test_independent_example(self):
        q = dict(rule="invert", src=[66, 67, 71, 69, 70], durQN=[1, .5, .5, 1, 2],
                 delayQN=2, first=56)
        a = dict(op="invert", startQN=2, pitch=[56, 55, 51, 53, 52])
        events = replay(json.dumps(q), json.dumps(a))
        self.assertEqual(("B3", 3.5, .5, 51), events[2])
        for changed in [dict(startQN=1), dict(op="imitate"), dict(pitch=[56, 55, 51, 53, 53]),
                        dict(pitch=[56., 55, 51, 53, 52]), dict(extra="write")]:
            with self.assertRaises(ValueError):
                replay(json.dumps(q), json.dumps(dict(a, **changed)))

    def test_reject_stale_or_unauthorized_patch(self):
        repair, conflict, keep = self.data[3:6]
        patch = json.loads(repair["answer"])
        for change in ({"from": 12}, {"to": 0}, {"id": "B1"}, {"field": "velocity"},
                       {"op": "delete"}, {"unlock": True}, {"to": patch["from"]}):
            with self.assertRaises(ValueError):
                replay(repair["prompt"], json.dumps(dict(patch, **change)))
        for row in (conflict, keep):
            with self.assertRaises(ValueError):
                replay(row["prompt"], repair["answer"])
            with self.assertRaises(ValueError):
                replay(repair["prompt"], row["answer"])
        with self.assertRaises(ValueError):
            replay(repair["prompt"], '{"op":"delete",' + repair["answer"][1:])


if __name__ == "__main__":
    unittest.main()
