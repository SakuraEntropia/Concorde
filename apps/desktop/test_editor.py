from copy import deepcopy
import unittest

from assistant_engine import compose
from session import RequestIssue, starter
from viewport import Roll


class EditorEngine(unittest.TestCase):
    def test_one_shot(self):
        calls = []

        def provider(packet):
            calls.append(deepcopy(packet))
            return {"pitches": {"L2": 80}}

        original = starter()
        edit = compose(original, "加一点张力", "lower", (0, 4), True, False, provider)
        self.assertEqual(len(calls), 1)
        self.assertEqual(original, starter())
        self.assertEqual(edit.score["lower"][0][3], 80)
        self.assertNotIn("compiler", vars(edit))
        self.assertIn("fix", calls[0]["compiler"])

    def test_internal_repair(self):
        calls = []

        def provider(packet):
            calls.append(deepcopy(packet))
            return {"pitches": {"L2": 80 if len(calls) == 1 else 60}}

        edit = compose(starter(), "加一点张力", "lower", (0, 4), True, True, provider)
        self.assertEqual(len(calls), 2)
        self.assertTrue(
            any(x["rule"] == "orchestration.range" for x in calls[1]["compiler"]["fix"])
        )
        self.assertEqual(edit.score["lower"][0][3], 60)
        self.assertNotIn("orchestration", edit.summary)

    def test_out_of_scope_and_lock(self):
        original = starter()
        original["locks"].append({"id": "L2", "field": "pitch", "value": 65})
        for key in ("L2", "U1", "L5"):
            with self.assertRaises(RequestIssue):
                compose(
                    original,
                    "加一点张力",
                    "lower",
                    (0, 4),
                    True,
                    False,
                    lambda packet: {"pitches": {key: 60}},
                )
        self.assertEqual(original["lower"][0][3], 65)

    def test_conflict_has_no_internal_text(self):
        d = starter()
        d["locks"].append({"id": "L5", "field": "pitch", "value": 64})
        with self.assertRaises(RequestIssue) as caught:
            compose(
                d,
                "最高点",
                "lower",
                (0, 16),
                True,
                True,
                lambda _: self.fail("lock bypass"),
            )
        self.assertNotRegex(str(caught.exception), r"SYS|MOT|EXC|error|compiler|rule")
        self.assertIn("锁", str(caught.exception))


class RollTests(unittest.TestCase):
    def test_visible_edges(self):
        r = Roll()
        for edge in [0, 1]:
            r.fit([36, 84])
            for _ in range(10):
                r.zoom("pitch", 1, edge)
                r.zoom("time", 1, edge)
            self.assertEqual((r.beats, r.rows), (2, 5))
            self.assertEqual((r.left, r.high), (0, 84) if edge == 0 else (14, 40))
            r.pan(-50, 100)
            self.assertEqual((r.left, r.high), (0, 84))
            r.reveal(15, 36)
            self.assertEqual((r.right, r.low), (16, 36))
            r.fit([36, 84])
            self.assertEqual((r.left, r.right, r.low, r.high), (0, 16, 36, 84))

    def test_zoom_preserves_point(self):
        r = Roll()
        for x in (0.25, 0.5, 0.75):
            old = r.left + r.beats * x
            old_pitch = r.high - r.rows * x
            r.zoom("time", 1, x)
            r.zoom("pitch", 1, x)
            self.assertLessEqual(abs(old - r.left - r.beats * x), 0.5)
            self.assertLessEqual(abs(old_pitch - r.high + r.rows * x), 0.5)
