"""Local edit permissions and alternatives, independent of the model runtime."""
from copy import deepcopy
import unittest

from arrangement import project
import deepseek
from midi_selection import candidates
from session import RequestIssue, ROLES


class MidiSelectionTests(unittest.TestCase):
    def setUp(self):
        self.doc = project()
        self.doc["upper"] = [
            ["a", 0, 2, 60, 70, 0],
            ["b", 2, 1, 64, 72, 0],
            ["c", 3, 0.5, 65, 80, 0],
            ["d", 4, 1, 68, 75, 0],
        ]
        self.doc["lower"] = [["x", 1, 1, 55, 65, 0]]
        self.doc["locks"] = [dict(id="b", field="velocity", value=72)]
        self.doc["performance"] = dict(timing=20, pedal=False, legato=True)
        self.original = deepcopy(self.doc)

    def pick(self, q, span=(0, 4), block=None, role="upper", suggest=False):
        edits = candidates(self.doc, q, role, span, block, True, suggest)
        self.assertGreater(len(edits), 0)
        for i, edit in enumerate(edits):
            self.assertEqual(edit.role, role)
            self.assertTrue(edit.summary)
            self.assertNotEqual(edit.score, self.doc)
            self.assertNotIn(edit.score, [x.score for x in edits[:i]])
            edit.contract.verify(self.doc, edit.score)
            deepseek.validate(edit.score)
            for key in self.doc.keys() - {role}:
                self.assertEqual(self.doc[key], edit.score[key])
        return edits

    def test_absolute_scope_and_locks(self):
        (edit,) = self.pick("上移 2 半音", span=(1, 4))
        expected = deepcopy(self.doc)
        expected["upper"][2][3] += 2
        self.assertEqual(edit.score, expected)
        for key in ("locks", "lower", "harmony"):
            tampered = deepcopy(edit.score)
            tampered[key].clear()
            with self.assertRaises(ValueError):
                edit.contract.verify(self.doc, tampered)
        edit.score["upper"][0][4] += 1
        with self.assertRaises(ValueError):
            edit.contract.verify(self.doc, edit.score)
        self.assertEqual(self.doc, self.original)

    def test_block_and_empty_selection(self):
        for ids in (set(), {"missing"}, {"b"}, {"a", "d"}, {"x"}):
            with self.subTest(ids=ids), self.assertRaises(RequestIssue):
                self.pick("换个音", block=ids)
        for edit in self.pick("轻一点", block={"c"}):
            self.assertEqual(edit.score["upper"][:2], self.doc["upper"][:2])
            self.assertLess(edit.score["upper"][2][4], 80)
        for role in ROLES:
            edits = self.pick("补入乐句", span=(6, 8), block=set(), role=role)
            self.assertGreater(len(edits), 1)
            for edit in edits:
                added = [n for n in edit.score[role] if n not in self.doc[role]]
                self.assertTrue(
                    added and all(6 <= n[1] < n[1] + n[2] <= 8 for n in added)
                )
        self.assertEqual(self.doc, self.original)

    def test_exact_operations(self):
        for q, index, column, value in (
            ("只把最后一个音晚半拍", 2, 1, 3.5),
            ("末音降八度", 2, 3, 53),
            ("第一个音下移两个半音", 0, 3, 58),
            ("最后一个音提高力度到90", 2, 4, 90),
            ("第一小节末音升高2半音", 2, 3, 67),
        ):
            with self.subTest(q=q):
                (edit,) = self.pick(q)
                expected = deepcopy(self.doc)
                expected["upper"][index][column] = value
                self.assertEqual(edit.score, expected)
        for q in ("上移40半音", "第二个音下移一个八度", "力度设为0", "第5小节末音晚半拍"):
            with self.assertRaises(RequestIssue):
                self.pick(q)
        with self.assertRaises(RequestIssue):
            self.pick("末音晚半拍", span=(0, 3.5))
        self.assertEqual(self.doc, self.original)

    def test_suggestions_and_density(self):
        choices = self.pick("给些建议", suggest=True)
        self.assertGreaterEqual(len(choices), 3)
        for col in (2, 3, 4):
            self.assertTrue(
                any(
                    e.score["upper"][0][col] != self.doc["upper"][0][col]
                    for e in choices
                )
            )
        for q, compare in (("密一点", self.assertGreater), ("稀疏一点", self.assertLess)):
            for e in self.pick(q):
                compare(len(e.score["upper"]), 4)
                self.assertIn(self.doc["upper"][1], e.score["upper"])
        (mute,) = self.pick("静音")
        self.assertEqual(mute.score["upper"], self.doc["upper"][1::2])
        self.assertEqual(self.doc, self.original)

    def test_crescendos_respect_locks_and_coincident_notes(self):
        for q, rising in [("渐强", True), ("Crescendo", True), ("渐弱", False),
                          ("decrescendo", False), ("diminuendo", False),
                          ("逐渐增强", True), ("逐渐变强", True), ("越来越弱", False)]:
            for edit in self.pick(q + "，保留节奏和音高"):
                a, b, c, d = edit.score["upper"]
                self.assertEqual([b, d], self.doc["upper"][1::2])
                self.assertEqual(c[4] > a[4], rising)
                self.assertNotEqual(c[4], a[4])
                self.assertEqual([a[:4], c[:4]], [n[:4] for n in self.doc["upper"][::2]])
        for q in ("渐强后渐弱", "渐强，保留力度", "不要渐强", "不希望渐强", "别渐弱",
                  "渐慢", "accelerando", "琶音", "不改变音高和节奏及力度，渐弱"):
            with self.assertRaises(RequestIssue):
                self.pick(q)
        self.doc["keys"] = [["l", 0, 1, 60, 1, 0], ["h", 0, 1, 67, 2, 0]]
        with self.assertRaises(RequestIssue):
            self.pick("渐弱", role="keys")
        self.doc["keys"].append(["r", 2, 1, 64, 1, 0])
        for edit in self.pick("渐弱", role="keys"):
            l, h, r = edit.score["keys"]
            self.assertEqual(l[4], h[4])
            self.assertGreater(l[4], r[4])
            self.assertGreaterEqual(r[4], 1)

    def test_pitch_direction_and_preservation(self):
        for q, expected in [("下行", [68, 65, 60]), ("ascending line", [60, 65, 68])]:
            self.doc["upper"][0][3], self.doc["upper"][2][3] = 65, 60
            edit, = self.pick(q + "，不要改变节奏和力度", span=(0, 5))
            self.assertEqual([n[3] for n in edit.score["upper"] if n[0] != "b"], expected)
            self.assertEqual(edit.score["upper"][1], self.doc["upper"][1])
        with self.assertRaises(RequestIssue):
            self.pick("先上行再下行")

    def test_equal_start_order_and_overlap(self):
        self.doc["keys"] = [["lo", 1, 1, 60, 81, 0], ["hi", 1, 1, 67, 69, 0]]
        (e,) = self.pick("上移两个半音", block={"lo"}, role="keys")
        self.assertEqual(e.score["keys"][1], self.doc["keys"][1])
        with self.assertRaises(RequestIssue):
            self.pick("上移7半音", block={"lo"}, role="keys")
        with self.assertRaises(RequestIssue):
            self.pick("最后一个音晚半拍", role="keys")
        for edit in self.pick("给个变奏", role="keys"):
            self.assertNotEqual(edit.score["keys"][0][3], edit.score["keys"][1][3])

    def test_protected_attributes(self):
        for e in self.pick("给些建议，保持节奏和力度"):
            for a, b in zip(self.doc["upper"], e.score["upper"]):
                self.assertEqual(a[:3] + a[4:], b[:3] + b[4:])
        for e in self.pick("柔和一点，不要动音高"):
            for a, b in zip(self.doc["upper"], e.score["upper"]):
                self.assertEqual(a[:4], b[:4])
        with self.assertRaises(RequestIssue):
            self.pick("保留音高，升高2半音")
